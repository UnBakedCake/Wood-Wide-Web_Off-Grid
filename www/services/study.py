"""Summaries, key terms and question generation (SUM-*, QGN-*). Uses the local AI when it is
available and not in low-spec mode; otherwise falls back to the AI-free tools (SET-02, SET-10)."""
from __future__ import annotations

import logging
import math
import re
import threading
from pathlib import Path
from typing import Callable, Optional

from ..storage import Repository
from ..workers import FriendlyError
from . import textkit
from .ai import AIClient, AIUnavailable
from .importer import model_windows

log = logging.getLogger(__name__)

LENGTHS = {
    "short": ("exactly 5 bullet points", 5),
    "medium": ("8 to 10 bullet points", 9),
    "detailed": ("12 to 16 bullet points, grouped under short topic headings", 14),
}

SYSTEM = ("You are a careful study assistant for university students. You only use facts from the "
          "lecture text you are given. You write in plain British English.")

Progress = Callable[[float, str], None]


class StudyService:
    def __init__(self, repo: Repository, ai: AIClient):
        self.repo = repo
        self.ai = ai

    # --------------------------------------------------------------- helpers
    def low_spec(self) -> bool:
        return self.repo.get_setting("low_spec", "0") == "1"

    def use_ai(self) -> bool:
        return not self.low_spec() and self.ai.available()

    def _chunks(self, deck_id: int) -> list[dict]:
        chunks = self.repo.get_chunks(deck_id)
        if not chunks:
            raise FriendlyError("This deck has no text to work with.")
        return chunks

    # ------------------------------------------------------------- summaries
    def deck_summary(self, deck_id: int, length: str = "short", regenerate: bool = False,
                     on_token: Optional[Callable[[str], None]] = None,
                     progress: Optional[Progress] = None,
                     cancel: Optional[threading.Event] = None) -> dict:
        """Whole-deck summary (SUM-01), saved and reused (SUM-05) unless regenerated (SUM-07).
        Tokens stream to on_token as they arrive (SUM-04)."""
        kind = f"deck:{length}"
        if not regenerate:
            saved = self.repo.get_summary(deck_id, kind)
            if saved:
                return {"text": saved, "cached": True, "engine": "saved"}
        chunks = self._chunks(deck_id)
        if not self.use_ai():
            text = textkit.extractive_summary(chunks, LENGTHS[length][1])
            if on_token:
                on_token(text)
            self.repo.save_summary(deck_id, kind, text)
            return {"text": text, "cached": False, "engine": "fallback"}

        windows = model_windows(chunks)
        instruction, _ = LENGTHS[length]
        if len(windows) <= 2:
            source = "\n\n".join(w["text"] for w in windows)
        else:
            # Map step: compress each ~500-1,000 word window to notes, then reduce (IMP-07)
            notes = []
            for i, w in enumerate(windows):
                if cancel is not None and cancel.is_set():
                    raise FriendlyError("Summary cancelled.")
                if progress:
                    progress(i / (len(windows) + 1), f"Reading part {i + 1} of {len(windows)}…")
                n = self.ai.complete(
                    "Write 4 to 6 terse factual notes about this lecture excerpt. Start each note with '- ' "
                    "and end each note with the slide or page label in square brackets, e.g. [Slide 3].\n\n"
                    f"{w['text']}", SYSTEM, 0.2)
                notes.append(n.strip())
            source = "\n".join(notes)
        if progress:
            progress(0.9, "Writing summary…")
        prompt = (
            f"Summarise this lecture as {instruction}. Each bullet starts with '• ' and is one clear sentence. "
            "End every bullet with the source slide or page label in square brackets exactly as written in the "
            "text, for example [Slide 4] or [Page 2]. No introduction and no conclusion, only the bullets.\n\n"
            f"LECTURE:\n{source}"
        )
        out: list[str] = []
        try:
            for tok in self.ai.stream(prompt, SYSTEM, 0.3, cancel):
                out.append(tok)
                if on_token:
                    on_token(tok)
        except AIUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise FriendlyError("The local AI stopped responding. Your deck is safe; try again.") from exc
        text = tidy_bullets("".join(out))
        if not text:
            raise FriendlyError("The local AI returned an empty summary. Try regenerating it.")
        self.repo.save_summary(deck_id, kind, text)
        return {"text": text, "cached": False, "engine": "ai"}

    def part_summaries(self, deck_id: int, regenerate: bool = False,
                       progress: Optional[Progress] = None) -> dict[str, str]:
        """A short summary per slide or section (SUM-02). Returns {chunk_label: summary}."""
        chunks = self._chunks(deck_id)
        saved = self.repo.list_summaries(deck_id)
        result: dict[str, str] = {}
        todo = []
        for ch in chunks:
            k = f"part:{ch['slide_or_page']}"
            if k in saved and not regenerate:
                result[ch["slide_or_page"]] = saved[k]
            else:
                todo.append(ch)
        if not todo:
            return result
        ai = self.use_ai()
        windows = model_windows(todo) if ai else []
        if ai:
            for i, w in enumerate(windows):
                if progress:
                    progress(i / len(windows), f"Summarising part {i + 1} of {len(windows)}…")
                got = {}
                for _attempt in range(3):
                    try:
                        data = self.ai.json(
                            "For each labelled slide/page/section below write a one-sentence summary (max 25 "
                            'words). Reply as JSON: {"summaries": [{"label": "Slide 1", "summary": "..."}]}\n\n'
                            + w["text"], SYSTEM, 0.2)
                        for item in data.get("summaries", []) if isinstance(data, dict) else []:
                            lab, s = str(item.get("label", "")).strip(), str(item.get("summary", "")).strip()
                            if lab in w["refs"] and s:
                                got[lab] = s
                        if got:
                            break
                    except (ValueError, AttributeError):
                        continue
                for lab in w["refs"]:
                    if lab in got:
                        result[lab] = got[lab]
        for ch in todo:
            if ch["slide_or_page"] not in result:
                result[ch["slide_or_page"]] = textkit.part_summary(ch["text"] or ch.get("notes", ""))
        for ch in todo:
            self.repo.save_summary(deck_id, f"part:{ch['slide_or_page']}", result[ch["slide_or_page"]])
        return result

    def key_terms(self, deck_id: int, regenerate: bool = False) -> list[dict]:
        """Key terms with one-line definitions (SUM-03)."""
        if not regenerate:
            saved = self.repo.get_key_terms(deck_id)
            if saved:
                return saved
        chunks = self._chunks(deck_id)
        terms: list[dict] = []
        if self.use_ai():
            windows = model_windows(chunks)
            pick = _spread(windows, 4)
            per = max(4, math.ceil(14 / len(pick)))
            for w in pick:
                for _attempt in range(3):
                    try:
                        data = self.ai.json(
                            f"List up to {per} key terms from this lecture excerpt with a one-line definition "
                            "taken from the text, plus the slide/page label where it appears. Reply as JSON: "
                            '{"terms": [{"term": "...", "definition": "...", "source": "Slide 2"}]}\n\n'
                            + w["text"], SYSTEM, 0.2)
                        items = data.get("terms", []) if isinstance(data, dict) else []
                        good = [
                            {"term": str(t["term"]).strip()[:60], "definition": str(t["definition"]).strip()[:300],
                             "source_ref": str(t.get("source", "")).strip()[:40]}
                            for t in items if isinstance(t, dict) and t.get("term") and t.get("definition")
                        ]
                        if good:
                            terms += good
                            break
                    except (ValueError, AttributeError, KeyError, TypeError):
                        continue
        if not terms:
            terms = [{k: t[k] for k in ("term", "definition", "source_ref")}
                     for t in textkit.extract_key_terms(chunks)]
        seen, uniq = set(), []
        for t in terms:
            k = t["term"].lower()
            if k not in seen:
                seen.add(k)
                uniq.append(t)
        self.repo.replace_key_terms(deck_id, uniq[:20])
        return uniq[:20]

    # ------------------------------------------------------------- questions
    def generate_questions(self, deck_id: int, n: int = 10, progress: Optional[Progress] = None,
                           cancel: Optional[threading.Event] = None, replace_flagged: bool = False) -> dict:
        """Generate n validated multiple-choice questions and store them (QGN-01..10)."""
        chunks = self._chunks(deck_id)
        if replace_flagged:  # QGN-08
            removed = self.repo.delete_flagged(deck_id)
            n = n or removed
        existing = self.repo.all_stems(deck_id)
        made: list[dict] = []
        engine = "fallback"
        rejected = 0
        if self.use_ai():
            engine = "ai"
            windows = _spread(model_windows(chunks), max(1, min(5, math.ceil(n / 3))))
            per = math.ceil(n / len(windows)) + 1
            for wi, w in enumerate(windows):
                if len(made) >= n or (cancel is not None and cancel.is_set()):
                    break
                need = min(per, n - len(made))
                for attempt in range(3):  # first try + up to 2 retries (QGN-03)
                    if progress:
                        progress(len(made) / n,
                                 f"Writing questions ({len(made)}/{n})" + (f", retry {attempt}" if attempt else "")
                                 + "…")
                    try:
                        data = self.ai.json(question_prompt(w, need), SYSTEM, 0.5 + 0.1 * attempt)
                    except ValueError:
                        rejected += 1
                        continue
                    except AIUnavailable:
                        break
                    raw = data.get("questions", data) if isinstance(data, dict) else data
                    if isinstance(raw, dict):
                        raw = [raw]
                    if not isinstance(raw, list):
                        rejected += 1
                        continue
                    valid = []
                    for q in raw:
                        v = textkit.validate_question(q)
                        if v is None:
                            rejected += 1
                            continue
                        if not v["source_ref"] or v["source_ref"] not in w["refs"]:
                            v["source_ref"] = _best_ref(v, w, chunks)
                        v["generator"] = "ai"
                        valid.append(v)
                    valid = textkit.dedupe(valid, existing + [q["stem"] for q in made])
                    made += valid[:need]
                    need -= len(valid[:need])
                    if need <= 0:
                        break
        if len(made) < n:  # top up with the AI-free generator (QGN-07)
            extra = textkit.fallback_questions(
                chunks, n - len(made), existing_stems=existing + [q["stem"] for q in made],
                terms=None)
            if extra and engine == "ai":
                engine = "ai+fallback"
            made += extra
        made = made[:n]
        if not made:
            raise FriendlyError(
                "Couldn't write questions for this deck. It may be too short — try adding a longer file.")
        self.repo.add_questions(deck_id, made)
        if progress:
            progress(1.0, f"{len(made)} questions ready")
        return {"count": len(made), "engine": engine, "rejected": rejected}

    # ---------------------------------------------------------------- export
    def export_summary(self, deck_id: int, path: str | Path) -> Path:
        """Save the summary and key terms as Markdown or text (SUM-09)."""
        deck = self.repo.get_deck(deck_id)
        sums = self.repo.list_summaries(deck_id)
        path = Path(path)
        md = path.suffix.lower() == ".md"
        lines = [f"# {deck['title']}" if md else deck["title"], "",
                 f"Subject: {deck['subject']}", ""]
        for length in ("short", "medium", "detailed"):
            t = sums.get(f"deck:{length}")
            if t:
                lines += [f"## Summary ({length})" if md else f"Summary ({length})", "", t, ""]
        terms = self.repo.get_key_terms(deck_id)
        if terms:
            lines += ["## Key terms" if md else "Key terms", ""]
            lines += [f"- **{t['term']}**: {t['definition']}" if md else f"- {t['term']}: {t['definition']}"
                      for t in terms]
            lines.append("")
        parts = [(ch["slide_or_page"], sums.get(f"part:{ch['slide_or_page']}"))
                 for ch in self.repo.get_chunks(deck_id)]
        parts = [p for p in parts if p[1]]
        if parts:
            lines += ["## Slide by slide" if md else "Slide by slide", ""]
            lines += [f"- **{lab}**: {s}" if md else f"- {lab}: {s}" for lab, s in parts]
        if len(lines) <= 4:
            raise FriendlyError("Generate a summary first, then export it.")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


def question_prompt(window: dict, n: int) -> str:
    refs = ", ".join(window["refs"])
    return (
        f"Write {n} multiple-choice questions that test understanding of the lecture text below.\n"
        "Rules:\n"
        "- Each question has exactly 4 options and exactly 1 correct option.\n"
        "- Wrong options must be plausible but clearly wrong according to the text.\n"
        "- Do not use 'all of the above' or 'none of the above'.\n"
        "- correct_index is 0, 1, 2 or 3.\n"
        "- explanation is one sentence saying why the answer is right.\n"
        f"- source is the label of the slide/page the answer comes from, one of: {refs}.\n"
        "- difficulty is easy, medium or hard.\n"
        'Reply only with JSON: {"questions": [{"stem": "...", "options": ["...", "...", "...", "..."], '
        '"correct_index": 0, "explanation": "...", "source": "Slide 1", "difficulty": "medium"}]}\n\n'
        f"LECTURE TEXT:\n{window['text']}"
    )


def _spread(items: list, k: int) -> list:
    if len(items) <= k:
        return items
    step = len(items) / k
    return [items[int(i * step)] for i in range(k)]


def _best_ref(q: dict, window: dict, chunks: list[dict]) -> str:
    """Find the slide/page whose words overlap most with the correct answer + stem."""
    want = set(textkit.tokens(q["stem"] + " " + q["options"][q["correct_index"]]))
    best, score = (window["refs"][0] if window["refs"] else ""), -1
    for ch in chunks:
        if ch["slide_or_page"] not in window["refs"]:
            continue
        s = len(want & set(textkit.tokens(ch["text"] + " " + ch.get("notes", ""))))
        if s > score:
            best, score = ch["slide_or_page"], s
    return best


def tidy_bullets(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            lines.append(line.lstrip("#").strip().rstrip(":") + ":")
            continue
        line = re.sub(r"^(?:[-*•●]|\d+[.)])\s*", "", line)
        if line.lower().startswith(("here is", "here are", "sure", "summary:")):
            continue
        lines.append(f"• {line}" if not line.endswith(":") else line)
    return "\n".join(lines)


REF_RE = re.compile(r"\[((?:Slide|Page|Section|Table)[^\]]*)\]")


def bullet_refs(line: str) -> list[str]:
    """Source labels at the end of a summary bullet (SUM-08)."""
    return REF_RE.findall(line)
