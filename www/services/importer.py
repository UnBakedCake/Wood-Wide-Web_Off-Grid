"""Import .pptx, .pdf and .docx lecture files into decks (IMP-01..14)."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ..storage import ChunkIn, Repository
from ..workers import FriendlyError

SUPPORTED = {".pptx": "pptx", ".pdf": "pdf", ".docx": "docx"}
MIN_WORDS = 500
MAX_WORDS = 1000


@dataclass
class ImportResult:
    deck_id: int
    title: str
    status: str  # created | updated
    chunk_count: int
    word_count: int


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _clean(text: str) -> str:
    import unicodedata
    # NFKC turns maths italic letters (𝑎 𝑏 𝑞0) into plain ones, so search, TTS and the model read them
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x0b", "\n").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def word_count(text: str) -> int:
    return len(text.split())


# ----------------------------------------------------------------- extractors
def extract_pptx(path: Path) -> list[ChunkIn]:
    """Slide text and speaker notes, one chunk per slide, keeping the number (IMP-04)."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def shape_text(shape) -> list[str]:
        out: list[str] = []
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            for s in shape.shapes:
                out += shape_text(s)
            return out
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            for p in shape.text_frame.paragraphs:
                t = "".join(r.text for r in p.runs).strip()
                if t:
                    out.append(t)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    out.append(" | ".join(cells))
        return out

    prs = Presentation(str(path))
    chunks: list[ChunkIn] = []
    for i, slide in enumerate(prs.slides, start=1):
        lines: list[str] = []
        for shape in slide.shapes:
            lines += shape_text(shape)
        notes = ""
        if slide.has_notes_slide:
            notes = _clean(slide.notes_slide.notes_text_frame.text or "")
        text = _clean("\n".join(lines))
        if text or notes:
            chunks.append(ChunkIn(f"Slide {i}", text, notes))
    return chunks


def extract_pdf(path: Path) -> list[ChunkIn]:
    """Text per page (IMP-05)."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise FriendlyError("This PDF is password-protected, so its text can't be read.") from exc
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            t = _clean(page.extract_text() or "")
            if t:
                pages.append(ChunkIn(f"Page {i}", t))
    except FriendlyError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise FriendlyError("This PDF couldn't be opened. It may be damaged.") from exc
    if sum(word_count(c.text) for c in pages) < 15:
        # IMP-13
        raise FriendlyError(
            "This PDF looks like a scanned image, so there is no text to study. "
            "Try exporting the slides as a PDF from PowerPoint or Keynote, or import the .pptx instead."
        )
    return pages


def extract_docx(path: Path) -> list[ChunkIn]:
    """Text grouped per heading (IMP-05)."""
    import docx

    d = docx.Document(str(path))
    chunks: list[ChunkIn] = []
    heading = "Introduction"
    buf: list[str] = []

    def flush():
        text = _clean("\n".join(buf))
        if text:
            chunks.append(ChunkIn(f"Section: {heading}", text))

    for p in d.paragraphs:
        style = (p.style.name if p.style is not None else "") or ""
        t = p.text.strip()
        if not t:
            continue
        if style.startswith("Heading") or style == "Title":
            flush()
            buf = []
            heading = t[:80]
        else:
            buf.append(t)
    flush()
    for ti, table in enumerate(d.tables, start=1):
        rows = [" | ".join(c.text.strip() for c in r.cells if c.text.strip()) for r in table.rows]
        text = _clean("\n".join(r for r in rows if r))
        if text:
            chunks.append(ChunkIn(f"Table {ti}", text))
    return chunks


EXTRACTORS = {"pptx": extract_pptx, "pdf": extract_pdf, "docx": extract_docx}


def split_long(chunks: list[ChunkIn], max_words: int = MAX_WORDS) -> list[ChunkIn]:
    """No stored chunk is longer than max_words, so every chunk fits the model (IMP-07)."""
    out: list[ChunkIn] = []
    for ch in chunks:
        words = ch.text.split()
        if len(words) <= max_words:
            out.append(ch)
            continue
        parts = (len(words) + max_words - 1) // max_words
        size = (len(words) + parts - 1) // parts
        for p in range(parts):
            piece = " ".join(words[p * size:(p + 1) * size])
            out.append(ChunkIn(f"{ch.slide_or_page} (part {p + 1})", piece, ch.notes if p == 0 else ""))
    return out


MATH_RE = re.compile(r"[=∈∉δΣ∑∗*∪∩→⊆⊂≠≤≥λε]")


def clean_for_model(chunks: list[dict]) -> list[dict]:
    """A copy of the deck's text that small models cope with. Slide exports are full of things that
    make a 3B model loop: a footer on every page, diagram labels ('a a', 'q0 q1', 'a, b') and
    animation build-up slides that repeat the same content. The stored deck is left untouched."""
    import unicodedata
    from .textkit import is_near_duplicate

    def norm(t: str) -> str:
        return unicodedata.normalize("NFKC", t or "")

    # 1) lines that repeat on many pages (footers, course codes, page numbers)
    keyed: dict[str, int] = {}
    for ch in chunks:
        for key in {re.sub(r"\d+", "#", l.strip().lower()) for l in norm(ch["text"]).split("\n") if l.strip()}:
            keyed[key] = keyed.get(key, 0) + 1
    many = max(4, int(len(chunks) * 0.3))
    boiler = {k for k, n in keyed.items() if n >= many and len(k) < 60}

    def keep_line(line: str) -> bool:
        l = line.strip()
        if not l or re.sub(r"\d+", "#", l.lower()) in boiler or re.fullmatch(r"[\d\s.,/|-]+", l):
            return False
        toks = re.split(r"[\s,;]+", l)
        if all(len(t) <= 3 for t in toks if t) and not MATH_RE.search(l):
            return False  # 2) diagram labels: 'a a', 'q0 q1', 'a, b', 'ab a'
        return True

    out: list[dict] = []
    for ch in chunks:
        text = "\n".join(l for l in norm(ch["text"]).split("\n") if keep_line(l))
        notes = norm(ch.get("notes", ""))
        if len((text + " " + notes).split()) < 4:
            continue  # nothing left but a title or a diagram
        prev = out[-1] if out else None
        if prev and is_near_duplicate(text, prev["text"], 0.85):
            continue  # 3) animation build-up: the same slide again
        out.append({**ch, "text": text, "notes": notes})
    return out or [dict(c, text=norm(c["text"])) for c in chunks]


def model_windows(chunks: list[dict], min_words: int = MIN_WORDS, max_words: int = MAX_WORDS) -> list[dict]:
    """Group stored chunks into windows of ~500-1,000 words for the model (IMP-07).
    Each window remembers which slides/pages it covers. Text is cleaned first (clean_for_model)."""
    chunks = clean_for_model(chunks)
    windows: list[dict] = []
    cur_refs: list[str] = []
    cur_parts: list[str] = []
    cur_words = 0
    for ch in chunks:
        body = ch["text"]
        if ch.get("notes"):
            body += f"\nSpeaker notes: {ch['notes']}"
        n = word_count(body)
        if cur_parts and cur_words + n > max_words and cur_words >= min_words // 2:
            windows.append({"refs": cur_refs, "text": "\n\n".join(cur_parts), "words": cur_words})
            cur_refs, cur_parts, cur_words = [], [], 0
        cur_refs.append(ch["slide_or_page"])
        cur_parts.append(f"[{ch['slide_or_page']}]\n{body}")
        cur_words += n
    if cur_parts:
        windows.append({"refs": cur_refs, "text": "\n\n".join(cur_parts), "words": cur_words})
    return windows


# -------------------------------------------------------------------- service
class Importer:
    def __init__(self, repo: Repository):
        self.repo = repo

    @staticmethod
    def default_title(path: Path) -> str:
        stem = re.sub(r"[_\-]+", " ", path.stem).strip()
        return stem[:1].upper() + stem[1:] if stem else "Untitled deck"

    def import_file(self, path: str | Path, subject: Optional[str] = None,
                    title: Optional[str] = None) -> ImportResult:
        path = Path(path)
        kind = SUPPORTED.get(path.suffix.lower())
        if not kind:
            raise FriendlyError(
                f"“{path.name}” isn't a file type Wood Wide Web can read. Try a .pptx, .pdf or .docx file.")
        if not path.exists():
            raise FileNotFoundError(path)
        digest = file_hash(path)
        try:
            raw = EXTRACTORS[kind](path)
        except FriendlyError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise FriendlyError(f"“{path.name}” couldn't be read. It may be damaged or still open elsewhere.") from exc
        if not raw:
            raise FriendlyError(f"No text was found in “{path.name}”.")
        chunks = split_long(raw)
        words = sum(word_count(c.text) + word_count(c.notes) for c in chunks)
        existing = self.repo.find_deck_by_hash(digest)
        if existing:  # IMP-08
            self.repo.replace_deck_content(existing["id"], chunks)
            self.repo.set_setting(f"source_path:{existing['id']}", str(path.resolve()))
            return ImportResult(existing["id"], existing["title"], "updated", len(chunks), words)
        deck_title = title or self.default_title(path)
        deck_id = self.repo.create_deck(deck_title, subject or "General", digest, kind, path.name, chunks)
        self.repo.set_setting(f"source_path:{deck_id}", str(path.resolve()))
        return ImportResult(deck_id, deck_title, "created", len(chunks), words)

    def import_folder(self, folder: str | Path, subject: Optional[str] = None,
                      progress: Optional[Callable[[int, int, str], None]] = None) -> dict:
        """Import every lecture file in a folder (IMP-14)."""
        folder = Path(folder)
        files = sorted(p for p in folder.rglob("*")
                       if p.suffix.lower() in SUPPORTED and not p.name.startswith(("~$", ".")))
        if not files:
            raise FriendlyError("That folder has no .pptx, .pdf or .docx files in it.")
        results, errors = [], []
        for i, f in enumerate(files, start=1):
            if progress:
                progress(i, len(files), f.name)
            try:
                results.append(self.import_file(f, subject=subject or folder.name))
            except FriendlyError as exc:
                errors.append(f"{f.name}: {exc}")
        return {"imported": results, "errors": errors}
