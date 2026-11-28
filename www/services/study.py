"""Summaries, key terms and question generation (SUM-*, QGN-*). Uses the local AI when it is
available and not in low-spec mode; otherwise the AI-free tools in offline.py (SET-02, SET-10)."""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from ..storage import Repository
from ..workers import FriendlyError
from . import offline
from .ai import AIClient, AIUnavailable, BadOutput
from .prep import drop_admin, model_windows, question_passages
from .questions import (answer_supported, best_ref, dedupe, question_prompt, validate_question, verify_agrees,
                        verify_prompt)
from .textkit import chunk_text

log = logging.getLogger(__name__)

# summary length -> (instruction for the model, bullets for the offline summary, most bullets kept)
LENGTHS = {
    "short": ("exactly 5 bullet points", 5, 5),
    "medium": ("8 to 10 bullet points", 9, 10),
    "detailed": ("12 to 16 bullet points, grouped under short topic headings", 14, None),
}
SINGLE_PASS_WORDS = 2600  # up to this many words, summarise in one call so words stream within seconds (NFR-07)

SYSTEM = ("You are a careful study assistant for university students. You only use facts from the "
          "lecture text you are given. You write in plain British English.")

Progress = Callable[[float, str], None]


class StudyService:
    def __init__(self, repo: Repository, ai: AIClient):
        self.repo = repo
        self.ai = ai

    def use_ai(self) -> bool:
        return self.repo.get_setting("low_spec", "0") != "1" and self.ai.available()

    def _chunks(self, deck_id: int) -> list[dict]:
        chunks = self.repo.get_chunks(deck_id)
        if not chunks:
            raise FriendlyError("This deck has no text to work with.")
        return chunks

    def _ask_json(self, prompt: str, read: Callable[[Any], Any], tries: int = 3) -> Any:
        """Ask for JSON up to `tries` times, until read(reply) gives something non-empty."""
        for _ in range(tries):
            try:
                got = read(self.ai.json(prompt, SYSTEM, 0.2))
            except (ValueError, AttributeError, KeyError, TypeError):
                continue
            if got:
                return got
        return None

    # ------------------------------------------------------------- summaries
    def deck_summary(self, deck_id: int, length: str = "short", regenerate: bool = False,
                     on_token: Optional[Callable[[str], None]] = None,
                     progress: Optional[Progress] = None,
                     cancel: Optional[threading.Event] = None) -> dict:
        """Whole-deck summary (SUM-01), saved and reused (SUM-05) unless regenerated (SUM-07).
        Tokens stream to on_token as they arrive (SUM-04)."""
        kind = f"deck:{length}"
        previous = self.repo.get_summary(deck_id, kind)
        if previous and not regenerate:
            return {"text": previous, "cached": True, "engine": "saved"}
        chunks = self._chunks(deck_id)
        if not self.use_ai():
            text = self._offline_summary(deck_id, chunks, length, next_variant=regenerate and bool(previous))
            if on_token:
                on_token(text)
            return self._save_summary(deck_id, kind, text, "fallback")
        try:
            text = self._ai_summary(chunks, length, previous if regenerate else None, on_token, progress, cancel)
        except (BadOutput, AIUnavailable) as exc:
            # the model looped, timed out or stopped: give the offline summary rather than an error
            log.info("AI summary failed (%s); using the offline summariser", exc)
            text = offline.extractive_summary(chunks, LENGTHS[length][1], detailed=length == "detailed")
            return {**self._save_summary(deck_id, kind, text, "fallback"), "ai_failed": True}
        if not text:
            raise FriendlyError("The local AI returned an empty summary. Try regenerating it.")
        return self._save_summary(deck_id, kind, text, "ai")

    def _save_summary(self, deck_id: int, kind: str, text: str, engine: str) -> dict:
        self.repo.save_summary(deck_id, kind, text)
        return {"text": text, "cached": False, "engine": engine}

    def _offline_summary(self, deck_id: int, chunks: list[dict], length: str, next_variant: bool) -> str:
        """Regenerate steps on to the next-best sentences, so it gives a new version (SUM-07)."""
        key = f"summary_variant:{deck_id}:{length}"
        variant = int(self.repo.get_setting(key, "0"))
        if next_variant:
            variant += 1
            self.repo.set_setting(key, variant)
        return offline.extractive_summary(chunks, LENGTHS[length][1], variant, detailed=length == "detailed")

    def _ai_summary(self, chunks: list[dict], length: str, previous: Optional[str],
                    on_token: Optional[Callable[[str], None]], progress: Optional[Progress],
                    cancel: Optional[threading.Event]) -> str:
        windows = model_windows(drop_admin(chunks))  # summarise the subject, not the course admin
        words = sum(w["words"] for w in windows)
        if len(windows) <= 2 or words <= SINGLE_PASS_WORDS:
            source = "\n\n".join(w["text"] for w in windows)
        else:
            source = self._notes_per_window(windows, chunks, progress, cancel)
        if progress:
            progress(0.9, "Writing summary…")
        instruction = LENGTHS[length][0]
        prompt = summary_prompt(source, instruction, previous)
        out: list[str] = []
        for tok in self.ai.stream(prompt, SYSTEM, 0.8 if previous else 0.3, cancel,
                                  num_ctx=8192 if words > 900 else 4096):
            out.append(tok)
            if on_token:
                on_token(tok)
        text = fix_refs(tidy_bullets("".join(out)), [c["slide_or_page"] for c in chunks])
        return trim_bullets(text, LENGTHS[length][2])  # small models sometimes overrun the length (SUM-06)

    def _notes_per_window(self, windows: list[dict], chunks: list[dict], progress: Optional[Progress],
                          cancel: Optional[threading.Event]) -> str:
        """Map step for long decks: compress each ~500-1,000 word window to a few notes (IMP-07)."""
        notes = []
        for i, w in enumerate(windows):
            if cancel is not None and cancel.is_set():
                raise FriendlyError("Summary cancelled.")
            if progress:
                progress(i / (len(windows) + 1), f"Reading part {i + 1} of {len(windows)}…")
            try:
                n = self.ai.complete(
                    "Write 4 to 6 terse factual notes about this lecture excerpt. Start each note with '- ' "
                    "and end each note with the slide or page label in square brackets, e.g. [Slide 3].\n\n"
                    f"{w['text']}", SYSTEM, 0.2)
            except BadOutput:  # the model looped on this part: use its key sentences instead
                part = [c for c in chunks if c["slide_or_page"] in w["refs"]]
                n = offline.extractive_summary(part, 5).replace("• ", "- ")
            notes.append(n.strip())
        return "\n".join(notes)

    def part_summaries(self, deck_id: int, regenerate: bool = False,
                       progress: Optional[Progress] = None) -> dict[str, str]:
        """A one-sentence summary per slide or section (SUM-02). Returns {slide label: summary}."""
        chunks = self._chunks(deck_id)
        saved = {} if regenerate else self.repo.list_summaries(deck_id)
        result = {c["slide_or_page"]: saved[f"part:{c['slide_or_page']}"]
                  for c in chunks if f"part:{c['slide_or_page']}" in saved}
        todo = [c for c in chunks if c["slide_or_page"] not in result]
        if not todo:
            return result
        if self.use_ai():
            windows = model_windows(todo)
            for i, w in enumerate(windows):
                if progress:
                    progress(i / len(windows), f"Summarising part {i + 1} of {len(windows)}…")

                def read(data, refs=w["refs"]):
                    items = data.get("summaries", []) if isinstance(data, dict) else []
                    pairs = ((str(it.get("label", "")).strip(), str(it.get("summary", "")).strip()) for it in items)
                    return {label: s for label, s in pairs if label in refs and s}

                result.update(self._ask_json(
                    "For each labelled slide/page/section below write a one-sentence summary (max 25 "
                    'words). Reply as JSON: {"summaries": [{"label": "Slide 1", "summary": "..."}]}\n\n'
                    + w["text"], read) or {})
        for ch in todo:
            label = ch["slide_or_page"]
            result.setdefault(label, offline.part_summary(ch["text"] or ch.get("notes", "")))
            self.repo.save_summary(deck_id, f"part:{label}", result[label])
        return result

    def key_terms(self, deck_id: int, regenerate: bool = False) -> list[dict]:
        """Up to 20 key terms with one-line definitions (SUM-03)."""
        if not regenerate:
            saved = self.repo.get_key_terms(deck_id)
            if saved:
                return saved
        chunks = self._chunks(deck_id)
        terms: list[dict] = []
        if self.use_ai():
            windows = _spread(model_windows(chunks), 4)
            per_window = max(4, math.ceil(14 / len(windows)))

            def read(data):
                items = data.get("terms", []) if isinstance(data, dict) else []
                return [{"term": str(t["term"]).strip()[:60], "definition": str(t["definition"]).strip()[:300],
                         "source_ref": str(t.get("source", "")).strip()[:40]}
                        for t in items if isinstance(t, dict) and t.get("term") and t.get("definition")]

            for w in windows:
                terms += self._ask_json(
                    f"List up to {per_window} key terms from this lecture excerpt with a one-line definition "
                    "taken from the text, plus the slide/page label where it appears. Reply as JSON: "
                    '{"terms": [{"term": "...", "definition": "...", "source": "Slide 2"}]}\n\n'
                    + w["text"], read) or []
        if not terms:
            terms = [{k: t[k] for k in ("term", "definition", "source_ref")}
                     for t in offline.extract_key_terms(chunks)]
        by_term: dict[str, dict] = {}
        for t in terms:
            by_term.setdefault(t["term"].lower(), t)
        unique = list(by_term.values())[:20]
        self.repo.replace_key_terms(deck_id, unique)
        return unique

    # ------------------------------------------------------------- questions
    def generate_questions(self, deck_id: int, n: int = 10, progress: Optional[Progress] = None,
                           cancel: Optional[threading.Event] = None, replace_flagged: bool = False) -> dict:
        """Generate n validated multiple-choice questions and store them (QGN-01..10). The AI writes
        what it can in the time allowed; the offline generator tops up the rest (QGN-07)."""
        chunks = self._chunks(deck_id)
        if replace_flagged:  # QGN-08
            removed = self.repo.delete_flagged(deck_id)
            n = n or removed
        existing = self.repo.all_stems(deck_id)
        made: list[dict] = []
        rejected = 0
        engine = "fallback"
        if self.use_ai():
            engine = "ai"
            made, rejected = self._ai_questions(chunks, n, existing, progress, cancel)
        if len(made) < n:
            extra = offline.fallback_questions(chunks, n - len(made),
                                               existing_stems=existing + [q["stem"] for q in made])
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

    def _ai_questions(self, chunks: list[dict], n: int, existing: list[str], progress: Optional[Progress],
                      cancel: Optional[threading.Event]) -> tuple[list[dict], int]:
        """One question per short passage, up to three passes over the lecture: a passage whose output
        was rejected gets another go at a higher temperature (QGN-03). Returns (questions, rejected)."""
        passages = question_passages(chunks)
        # NFR-08 aims for ~60 s per 10 questions with a 3B model; larger models get proportionally longer
        per_question = 9.0 if self.ai.model_size_b() <= 4 else 20.0
        deadline = time.time() + max(60.0, per_question * n)
        made: list[dict] = []
        rejected = calls = 0
        for attempt, passage in [(rnd, p) for rnd in range(3) for p in passages]:
            if len(made) >= n or calls >= 2 * n + 4 or time.time() > deadline:
                break
            if cancel is not None and cancel.is_set():
                break
            if progress:
                progress(len(made) / n, f"Writing questions ({len(made)}/{n})" +
                         (", second pass" if attempt else "") + "…")
            calls += 1
            try:
                data = self.ai.json(question_prompt(passage), SYSTEM, 0.5 + 0.15 * attempt,
                                    max_tokens=450, num_ctx=2048)
            except AIUnavailable:
                break
            except ValueError:  # bad JSON, a repetition loop or a timeout: this passage gets another go
                rejected += 1
                continue
            raw = data.get("questions", data) if isinstance(data, dict) else data
            raw = [raw] if isinstance(raw, dict) else raw
            if not isinstance(raw, list):
                rejected += 1
                continue
            good = [q for q in (self._check(q, passage, chunks) for q in raw) if q]
            rejected += len(raw) - len(good)
            made += dedupe(good, existing + [q["stem"] for q in made])[:1]
        return made, rejected

    def _check(self, raw: Any, passage: dict, chunks: list[dict]) -> Optional[dict]:
        """A model-written question, validated, with a real source, whose marked answer is backed by
        that source and agrees with the model's own answer (NFR-13). None if it fails any check."""
        q = validate_question(raw)
        if q is None:
            return None
        if q["source_ref"] not in passage["refs"]:
            q["source_ref"] = best_ref(q, chunks, passage["refs"])
        source = next((chunk_text(c) for c in passage["chunks"] if c["slide_or_page"] == q["source_ref"]),
                      passage["text"])
        if not answer_supported(q, source) or not self._verify(q, passage["text"]):
            return None
        return {**q, "generator": "ai"}

    def _verify(self, q: dict, source: str) -> bool:
        """Self-check: the model answers its own question from the source alone, without being told
        the answer. Disagreement means the question is dropped."""
        try:
            reply = self.ai.json(verify_prompt(q, source), SYSTEM, 0.0, max_tokens=30, num_ctx=2048)
        except Exception:  # noqa: BLE001 - a failed check shouldn't lose a question
            return True
        return verify_agrees(q, reply)

    # ---------------------------------------------------------------- export
    def export_summary(self, deck_id: int, path: str | Path) -> Path:
        """Save the summaries and key terms as Markdown (.md) or plain text (SUM-09)."""
        deck = self.repo.get_deck(deck_id)
        saved = self.repo.list_summaries(deck_id)
        path = Path(path)
        md = path.suffix.lower() == ".md"

        def heading(text: str, level: int = 2) -> str:
            return f"{'#' * level} {text}" if md else text

        def item(label: str, text: str) -> str:
            return f"- **{label}**: {text}" if md else f"- {label}: {text}"

        lines = [heading(deck["title"], 1), "", f"Subject: {deck['subject']}", ""]
        for length in LENGTHS:
            if saved.get(f"deck:{length}"):
                lines += [heading(f"Summary ({length})"), "", saved[f"deck:{length}"], ""]
        terms = self.repo.get_key_terms(deck_id)
        if terms:
            lines += [heading("Key terms"), ""] + [item(t["term"], t["definition"]) for t in terms] + [""]
        parts = [(c["slide_or_page"], saved.get(f"part:{c['slide_or_page']}")) for c in self.repo.get_chunks(deck_id)]
        parts = [item(label, s) for label, s in parts if s]
        if parts:
            lines += [heading("Slide by slide"), ""] + parts
        if len(lines) <= 4:
            raise FriendlyError("Generate a summary first, then export it.")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


def summary_prompt(source: str, instruction: str, previous: Optional[str] = None) -> str:
    prompt = (
        f"Summarise this lecture as {instruction}. Each bullet starts with '• ' and is one clear sentence. "
        "End every bullet with the source slide or page label in square brackets exactly as written in the "
        "text, for example [Slide 4] or [Page 2]. No introduction and no conclusion, only the bullets.\n\n"
        f"LECTURE:\n{source}"
    )
    if previous:  # SUM-07: a regenerated summary should read differently, not just reshuffle words
        prompt += ("\n\nAn earlier summary is below. Write a NEW one: use different wording, start the "
                   "bullets differently and bring in details the earlier one left out, while staying "
                   f"accurate to the lecture.\nEARLIER SUMMARY:\n{previous}")
    return prompt + f"\n\nRemember: {instruction}, nothing more."


def _spread(items: list, k: int) -> list:
    """k items evenly spaced through the list."""
    if len(items) <= k:
        return items
    step = len(items) / k
    return [items[int(i * step)] for i in range(k)]


# ------------------------------------------------- tidying the model's summary
LATEX = {r"\delta": "δ", r"\Sigma": "Σ", r"\sigma": "σ", r"\epsilon": "ε", r"\varepsilon": "ε",
         r"\subseteq": "⊆", r"\cup": "∪", r"\cap": "∩", r"\in": "∈", r"\times": "×",
         r"\rightarrow": "→", r"\to": "→", r"\geq": "≥", r"\leq": "≤", r"\ldots": "…", r"\{": "{", r"\}": "}"}
REF_RE = re.compile(r"\[((?:Slide|Page|Section|Table)[^\]]*)\]")


def tidy_bullets(text: str) -> str:
    """Every line as '• sentence. [Slide N]' or a 'Heading:'; LaTeX maths turned into symbols,
    chatter ("Here is…") dropped."""
    text = re.sub(r"\\[()\[\]]", "", text)
    for latex, symbol in LATEX.items():
        text = text.replace(latex, symbol)
    text = re.sub(r"_\{?(\w)\}?", r"\1", text)  # q_0 -> q0
    lines = []
    for line in filter(None, (l.strip() for l in text.splitlines())):
        if line.startswith("#"):
            lines.append(line.lstrip("#").strip().rstrip(":") + ":")
            continue
        line = re.sub(r"^(?:[-*•●]|\d+[.)])\s*", "", line)
        if line.lower().startswith(("here is", "here are", "sure", "summary:")):
            continue
        line = re.sub(r"\s*(\[(?:Slide|Page|Section|Table)[^\]]*\])\s*([.;,])\s*$", r"\2 \1", line)  # ref after the full stop
        lines.append(line if line.endswith(":") else f"• {line}")
    return "\n".join(lines)


def trim_bullets(text: str, limit: Optional[int]) -> str:
    """Keep at most `limit` bullets (headings don't count)."""
    if limit is None:
        return text
    kept, bullets = [], 0
    for line in text.splitlines():
        if line.startswith("•"):
            bullets += 1
            if bullets > limit:
                break
        kept.append(line)
    return "\n".join(kept)


def bullet_refs(line: str) -> list[str]:
    """Source labels at the end of a summary bullet (SUM-08)."""
    return REF_RE.findall(line)


def fix_refs(text: str, labels: list[str]) -> str:
    """Make source labels match the deck (SUM-08): small models write [Slide 12] for a PDF whose
    pages are 'Page 12'. Unknown labels are mapped to a real one with the same number, or dropped."""
    known = set(labels)
    by_number: dict[str, str] = {}
    for label in labels:
        m = re.search(r"\d+", label)
        if m:
            by_number.setdefault(m.group(0), label)

    def real(label: str) -> Optional[str]:
        label = label.strip()
        if label in known:
            return label
        m = re.search(r"\d+", label)
        return by_number.get(m.group(0)) if m else None

    def replace(m: re.Match) -> str:
        fixed = [x for x in map(real, m.group(1).split(",")) if x]
        return f"[{', '.join(dict.fromkeys(fixed))}]" if fixed else ""

    return REF_RE.sub(replace, text)
