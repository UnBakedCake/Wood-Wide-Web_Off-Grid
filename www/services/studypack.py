"""Study packs: build, validate and import (NET-03..05, NET-12, NET-13, NFR-16).

A study pack is plain JSON. Incoming packs are size-limited and checked against a strict
schema; nothing received is ever executed."""
from __future__ import annotations

import base64
import json
import re
import zlib
from pathlib import Path
from typing import Any, Optional

from .. import config
from ..storage import ChunkIn, Repository
from ..workers import FriendlyError
from .questions import validate_question
from .importer import SUPPORTED

FORMAT = "woodwildweb.studypack"
VERSION = 1
PNG_KEY = "woodwildweb.studypack"


class PackError(FriendlyError):
    pass


# ------------------------------------------------------------------ schema
def _s(v: Any, field: str, max_len: int, required: bool = True) -> str:
    if v is None and not required:
        return ""
    if not isinstance(v, str):
        raise PackError(f"Study pack field '{field}' should be text.")
    if len(v) > max_len:
        raise PackError(f"Study pack field '{field}' is too long.")
    return v


def validate_pack(data: Any) -> dict:
    """Validate a decoded pack and return a cleaned copy containing only known fields."""
    if not isinstance(data, dict):
        raise PackError("That isn't a Wood Wild Web study pack.")
    if data.get("format") != FORMAT:
        raise PackError("That isn't a Wood Wild Web study pack.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise PackError("This study pack was made by a newer version of Wood Wild Web.")
    sender = data.get("sender") or {}
    deck = data.get("deck")
    if not isinstance(sender, dict) or not isinstance(deck, dict):
        raise PackError("This study pack is missing its deck details.")
    clean: dict = {
        "format": FORMAT, "version": VERSION,
        "sender": {"name": _s(sender.get("name", "Someone"), "sender.name", 60)},
        "deck": {
            "title": _s(deck.get("title"), "deck.title", 200) or "Shared deck",
            "subject": _s(deck.get("subject", "General"), "deck.subject", 60) or "General",
            "source_type": _s(deck.get("source_type", "pack"), "deck.source_type", 10),
            "source_name": _s(deck.get("source_name", ""), "deck.source_name", 200, False),
        },
    }
    summary = data.get("summary") or {}
    if not isinstance(summary, dict) or len(summary) > 500:
        raise PackError("This study pack's summary is malformed.")
    clean["summary"] = {}
    for k, v in summary.items():
        if not isinstance(k, str) or not re.fullmatch(r"(deck:(short|medium|detailed)|part:[^\n]{1,80})", k):
            continue
        clean["summary"][k] = _s(v, "summary", 20000)
    terms = data.get("key_terms") or []
    if not isinstance(terms, list) or len(terms) > 200:
        raise PackError("This study pack's key terms are malformed.")
    clean["key_terms"] = []
    for t in terms:
        if not isinstance(t, dict):
            raise PackError("This study pack's key terms are malformed.")
        clean["key_terms"].append({"term": _s(t.get("term"), "term", 100),
                                   "definition": _s(t.get("definition"), "definition", 600),
                                   "source_ref": _s(t.get("source_ref", ""), "source_ref", 80, False)})
    qs = data.get("questions") or []
    if not isinstance(qs, list) or len(qs) > 1000:
        raise PackError("This study pack's questions are malformed.")
    clean["questions"] = []
    for q in qs:
        v = validate_question(q)
        if v is None:
            raise PackError("This study pack contains a question that isn't valid.")
        clean["questions"].append(v)
    chunks = data.get("chunks") or []
    if not isinstance(chunks, list) or len(chunks) > 2000:
        raise PackError("This study pack's notes are malformed.")
    clean["chunks"] = []
    for c in chunks:
        if not isinstance(c, dict):
            raise PackError("This study pack's notes are malformed.")
        clean["chunks"].append({"slide_or_page": _s(c.get("slide_or_page"), "slide", 100),
                                "text": _s(c.get("text", ""), "text", 20000, False),
                                "notes": _s(c.get("notes", ""), "notes", 20000, False)})
    tree = data.get("tree")
    if tree is not None:
        clean["tree"] = validate_tree(tree)
    src = data.get("source_file")
    if src is not None:
        if not isinstance(src, dict):
            raise PackError("The attached source file is malformed.")
        name = Path(_s(src.get("name"), "source_file.name", 200)).name
        if Path(name).suffix.lower() not in SUPPORTED:
            raise PackError("The attached source file isn't a .pptx, .pdf or .docx.")
        b64 = _s(src.get("data_b64"), "source_file.data", config.MAX_PACK_BYTES * 2)
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise PackError("The attached source file is damaged.") from exc
        clean["source_file"] = {"name": name, "bytes": raw}
    if not clean["questions"] and not clean["summary"] and not clean["chunks"]:
        raise PackError("This study pack is empty.")
    return clean


def validate_tree(tree: Any) -> dict:
    """Only seed, growth points, health and equipped accessories may be shared (NET-07)."""
    if not isinstance(tree, dict):
        raise PackError("Tree details are malformed.")
    seed, gp = tree.get("seed"), tree.get("growth_points")
    if not isinstance(seed, int) or not isinstance(gp, int) or gp < 0 or gp > 10_000_000:
        raise PackError("Tree details are malformed.")
    health = tree.get("health", "Healthy")
    if health not in ("Healthy", "Thirsty", "Wilting", "Dormant"):
        health = "Healthy"
    eq = tree.get("equipped") or []
    if not isinstance(eq, list):
        eq = []
    from .economy import CATALOG
    known = {i["id"] for i in CATALOG}
    sg = tree.get("subject_growth") or {}
    sg = {str(k)[:60]: int(v) for k, v in sg.items() if isinstance(v, int) and v >= 0} if isinstance(sg, dict) else {}
    return {"seed": seed, "growth_points": gp, "health": health,
            "equipped": [e for e in eq if isinstance(e, str) and e in known][:40],
            "name": str(tree.get("name", ""))[:60], "subject_growth": dict(list(sg.items())[:12])}


def decode(raw: bytes) -> dict:
    """Bytes off the network or disk -> validated pack. Size-limited first (NET-05)."""
    if len(raw) > config.MAX_PACK_BYTES:
        raise PackError("That study pack is bigger than the 5 MB limit.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackError("That study pack isn't valid JSON.") from exc
    return validate_pack(data)


# ----------------------------------------------------------- build/import
def with_pack_ext(path: str | Path) -> Path:
    """'Biology.json' or 'Biology' -> 'Biology.www.json', so packs are recognisable as Wood Wild Web's."""
    path = Path(path)
    name = path.name
    if name.lower().endswith(config.PACK_EXT):
        return path
    if name.lower().endswith(".json"):
        name = name[:-5]
    return path.with_name(name + config.PACK_EXT)


class StudyPacks:
    def __init__(self, repo: Repository, economy):
        self.repo = repo
        self.economy = economy

    def build(self, deck_id: int, include_source: Optional[str] = None, include_notes: bool = True,
              include_tree: bool = True) -> dict:
        """Deck metadata, summary, key terms and questions as JSON (NET-03). The original file
        is only attached if the user ticked "include source file" (NET-12)."""
        deck = self.repo.get_deck(deck_id)
        if not deck:
            raise FriendlyError("That deck no longer exists.")
        pack: dict = {
            "format": FORMAT, "version": VERSION,
            "sender": {"name": self.repo.get_setting("display_name", "A student")},
            "deck": {"title": deck["title"], "subject": deck["subject"], "source_type": deck["source_type"],
                     "source_name": deck["source_name"] or ""},
            "summary": self.repo.list_summaries(deck_id),
            "key_terms": self.repo.get_key_terms(deck_id),
            "questions": [{k: q[k] for k in ("stem", "options", "correct_index", "explanation", "source_ref",
                                             "difficulty")} for q in self.repo.list_questions(deck_id)],
        }
        if include_notes:
            pack["chunks"] = [{"slide_or_page": c["slide_or_page"], "text": c["text"], "notes": c["notes"]}
                              for c in self.repo.get_chunks(deck_id)]
        if include_tree:
            pack["tree"] = self.economy.state().to_public()
        if include_source:
            p = Path(include_source)
            if not p.exists():
                raise FriendlyError("The source file couldn't be found to attach.")
            pack["source_file"] = {"name": p.name, "data_b64": base64.b64encode(p.read_bytes()).decode()}
        raw = encode(pack)
        if len(raw) > config.MAX_PACK_BYTES:
            raise FriendlyError("This study pack would be over 5 MB. Try without the source file.")
        return pack

    def describe(self, pack: dict) -> dict:
        """What the receiver sees before accepting (NET-04)."""
        return {"sender": pack["sender"]["name"], "title": pack["deck"]["title"],
                "subject": pack["deck"]["subject"], "questions": len(pack["questions"]),
                "key_terms": len(pack["key_terms"]), "has_summary": any(k.startswith("deck:") for k in pack["summary"]),
                "slides": len(pack.get("chunks", [])), "source_file": (pack.get("source_file") or {}).get("name"),
                "tree": pack.get("tree")}

    def import_pack(self, pack: dict) -> int:
        """Import a validated, accepted pack as a new deck."""
        deck = pack["deck"]
        chunks = [ChunkIn(c["slide_or_page"], c["text"], c["notes"]) for c in pack.get("chunks", [])]
        if not chunks:  # keep the summary readable as the deck's text
            chunks = [ChunkIn("Summary", pack["summary"].get("deck:short") or pack["summary"].get("deck:medium")
                              or "\n".join(f"{t['term']}: {t['definition']}" for t in pack["key_terms"]) or deck["title"])]
        src = pack.get("source_file")
        if src:
            config.SOURCES_DIR.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r"[^\w.\- ]", "_", src["name"])
            (config.SOURCES_DIR / safe).write_bytes(src["bytes"])
        deck_id = self.repo.create_deck(deck["title"], deck["subject"], None, "pack",
                                        deck["source_name"] or "Study pack", chunks,
                                        shared_by=pack["sender"]["name"])
        for k, v in pack["summary"].items():
            self.repo.save_summary(deck_id, k, v)
        if pack["key_terms"]:
            self.repo.replace_key_terms(deck_id, pack["key_terms"])
        if pack["questions"]:
            for q in pack["questions"]:
                q["generator"] = "pack"
            self.repo.add_questions(deck_id, pack["questions"], generator="pack")
        return deck_id

    # ---------------------------------------------------------------- files
    def save_json(self, pack: dict, path: str | Path) -> Path:
        path = with_pack_ext(path)
        path.write_bytes(encode(pack))
        return path

    def load_file(self, path: str | Path) -> dict:
        path = Path(path)
        if path.stat().st_size > config.MAX_PACK_BYTES * 2:
            raise PackError("That file is bigger than the 5 MB study pack limit.")
        if path.suffix.lower() == ".png":
            return read_png_pack(path)
        return decode(path.read_bytes())

    def save_png(self, pack: dict, path: str | Path) -> Path:
        """"The tree is the save file": a PNG of your tree with the pack in its text chunks (NET-13)."""
        from PIL.PngImagePlugin import PngInfo
        from ..tree.render import Scene, render_png, tree_title
        from .economy import stage_index
        tree = pack.get("tree") or self.economy.state().to_public()
        scene = Scene(tree["seed"], tree["growth_points"], tree["health"], stage_index(tree["growth_points"]),
                      tree["equipped"], tree.get("subject_growth", {}))
        img = render_png(scene, 900, caption=tree_title(pack["sender"]["name"]))
        info = PngInfo()
        payload = base64.b64encode(zlib.compress(encode(pack), 9)).decode()
        info.add_itxt(PNG_KEY, payload, zip=False)
        info.add_text("Software", "Wood Wild Web")
        info.add_text("Description", "A Wood Wild Web study pack. Open it in Wood Wild Web to import the deck.")
        path = Path(path)
        img.save(path, "PNG", pnginfo=info)
        return path


def encode(pack: dict) -> bytes:
    return json.dumps(pack, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def read_png_pack(path: str | Path) -> dict:
    from PIL import Image
    with Image.open(path) as img:
        if img.format != "PNG":
            raise PackError("That image isn't a PNG.")
        text = getattr(img, "text", {}) or {}
        payload = img.info.get(PNG_KEY) or text.get(PNG_KEY)
        is_backup = str(text.get("Comment", "")).startswith("Wood Wild Web backup")
    if not payload and is_backup:
        raise PackError("This tree picture is a whole-library backup, not a study pack. To restore it, use "
                        "Settings → Restore backup.")
    if not payload:
        raise PackError("That picture doesn't contain a Wood Wild Web study pack.")
    try:
        comp = base64.b64decode(payload, validate=True)
        d = zlib.decompressobj()
        raw = d.decompress(comp, config.MAX_PACK_BYTES + 1)  # refuse zip bombs
        if d.unconsumed_tail or len(raw) > config.MAX_PACK_BYTES:
            raise PackError("That study pack is bigger than the 5 MB limit.")
    except PackError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PackError("The study pack inside that picture is damaged.") from exc
    return decode(raw)
