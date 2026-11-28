"""Summaries, key terms and question generation (SUM-*, QGN-*). Uses the local AI when it is
available and not in low-spec mode; otherwise falls back to the AI-free tools (SET-02, SET-10)."""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from ..storage import Repository
from ..workers import FriendlyError
from . import textkit
from .ai import AIClient, AIUnavailable, BadOutput
from .importer import clean_for_model, model_windows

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
            # Regenerate steps through alternative sentence choices, so it gives a new version (SUM-07)
            vkey = f"summary_variant:{deck_id}:{length}"
            variant = int(self.repo.get_setting(vkey, "0"))
            if regenerate and self.repo.get_summary(deck_id, kind):
                variant += 1
                self.repo.set_setting(vkey, variant)
            text = textkit.extractive_summary(chunks, LENGTHS[length][1], variant, detailed=length == "detailed")
            if on_token:
                on_token(text)
            self.repo.save_summary(deck_id, kind, text)
            return {"text": text, "cached": False, "engine": "fallback"}

        # summarise the subject, not the course admin (times, rooms, exam weighting)
        content = [c for c in chunks if not textkit.is_admin(c["text"] + " " + (c.get("notes") or ""))] or chunks
        windows = model_windows(content)
        instruction, _ = LENGTHS[length]
        total_words = sum(w["words"] for w in windows)
        if len(windows) <= 2 or total_words <= 2600:
            # one pass, so the first words stream within seconds (NFR-07); the larger context fits ~2,600 words
            source = "\n\n".join(w["text"] for w in windows)
        else:
            # Map step: compress each ~500-1,000 word window to notes, then reduce (IMP-07)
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
                    n = textkit.extractive_summary(part, 5).replace("• ", "- ")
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
        temperature = 0.3
        previous = self.repo.get_summary(deck_id, kind) if regenerate else None
        if previous:  # SUM-07: a regenerated summary should read differently, not just reshuffle words
            prompt += ("\n\nAn earlier summary is below. Write a NEW one: use different wording, start the "
                       "bullets differently and bring in details the earlier one left out, while staying "
                       f"accurate to the lecture.\nEARLIER SUMMARY:\n{previous}")
            temperature = 0.8
        prompt += f"\n\nRemember: {instruction}, nothing more."
        out: list[str] = []
        try:
            for tok in self.ai.stream(prompt, SYSTEM, temperature, cancel, num_ctx=8192 if total_words > 900 else 4096):
                out.append(tok)
                if on_token:
                    on_token(tok)
        except (BadOutput, AIUnavailable) as exc:
            # The model looped, timed out or stopped: give the offline summary rather than an error.
            log.info("AI summary failed (%s); using the offline summariser", exc)
            text = textkit.extractive_summary(chunks, LENGTHS[length][1], detailed=length == "detailed")
            self.repo.save_summary(deck_id, kind, text)
            return {"text": text, "cached": False, "engine": "fallback", "ai_failed": True}
        text = fix_refs(tidy_bullets("".join(out)), [c["slide_or_page"] for c in chunks])
        if length != "detailed":  # small models sometimes overrun the requested length (SUM-06)
            limit = {"short": 5, "medium": 10}[length]
            kept, n = [], 0
            for line in text.splitlines():
                if line.startswith("•"):
                    n += 1
                    if n > limit:
                        break
                kept.append(line)
            text = "\n".join(kept)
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
            # Small models write far better questions from a short, focused passage than from 1,000 words of
            # dense notes, so work through ~250-word passages, richest first, spread across the lecture.
            passages = question_passages(chunks)
            # NFR-08 aims for ~60 s per 10 questions with a 3B model; larger models are slower per question,
            # and generation runs in the background, so give them proportionally longer
            per_q = 9.0 if self.ai.model_size_b() <= 4 else 20.0
            deadline = time.time() + max(60.0, per_q * n)
            calls = 0
            # up to 3 passes: a passage whose output was bad is retried up to 2 more times (QGN-03)
            schedule = [(rnd, w) for rnd in range(3) for w in passages]
            for attempt, w in schedule:
                if len(made) >= n or calls >= 2 * n + 4 or time.time() > deadline:
                    break
                if cancel is not None and cancel.is_set():
                    break
                need = 1  # a small model writes one good question per short passage far more reliably
                if progress:
                    progress(len(made) / n, f"Writing questions ({len(made)}/{n})" +
                             (", second pass" if attempt else "") + "…")
                calls += 1
                try:
                    data = self.ai.json(question_prompt(w, need), SYSTEM, 0.5 + 0.15 * attempt,
                                        max_tokens=450, num_ctx=2048)
                except ValueError:  # bad JSON, a repetition loop or a timeout: try again later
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
                    src = next((c["text"] + " " + c.get("notes", "") for c in w["chunks"]
                                if c["slide_or_page"] == v["source_ref"]), w["text"])
                    if not textkit.answer_supported(v, src) or not self._verify(v, w["text"]):
                        rejected += 1  # the marked answer isn't supported by its own source
                        continue
                    v["generator"] = "ai"
                    valid.append(v)
                valid = textkit.dedupe(valid, existing + [q["stem"] for q in made])
                made += valid[:need]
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

    def _verify(self, q: dict, source: str) -> bool:
        """Self-check (NFR-13): the model answers its own question from the cited slide alone,
        without being told the answer. Disagreement means the question is dropped."""
        letters = "ABCD"
        opts = "\n".join(f"{letters[i]}. {o}" for i, o in enumerate(q["options"]))
        prompt = ("Answer this multiple-choice question using ONLY the text below. "
                  'Reply only with JSON: {"answer": "<letter A, B, C or D>"}\n\n'
                  f"TEXT:\n{source}\n\nQUESTION: {q['stem']}\n{opts}")
        try:
            data = self.ai.json(prompt, SYSTEM, 0.0, max_tokens=30, num_ctx=2048)
        except Exception:  # noqa: BLE001 - a failed check shouldn't lose a question
            return True
        ans = str(data.get("answer", "") if isinstance(data, dict) else "").strip()
        m = re.match(r"^\(?([A-Da-d])\b", ans)
        if m:
            return letters.index(m.group(1).upper()) == q["correct_index"]
        hits = [i for i, o in enumerate(q["options"]) if o.lower() == ans.lower()]
        return hits == [q["correct_index"]] if hits else True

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
        "- The correct option must be stated in the text. Wrong options must be plausible but clearly wrong "
        "according to the text.\n"
        "- Do not use 'all of the above' or 'none of the above'.\n"
        "- Ask about the subject's ideas, never about the course itself (lecturers, times, rooms).\n"
        "- Keep options short (under 12 words) and of the same kind (all terms, or all statements).\n"
        "- answer is the exact text of the correct option, copied from options.\n"
        "- explanation is one sentence saying why the answer is right.\n"
        f"- source is the label of the slide/page the answer comes from, one of: {refs}.\n"
        "- difficulty is easy, medium or hard.\n"
        'Reply only with JSON: {"questions": [{"stem": "...", "options": ["...", "...", "...", "..."], '
        '"answer": "...", "explanation": "...", "source": "Slide 1", "difficulty": "medium"}]}\n\n'
        f"LECTURE TEXT:\n{window['text']}"
    )


ADMIN_RE = re.compile(r"\b(tutorials?|lectures? (?:are|will)|office hours?|assessment|deadline|blackboard|"
                      r"moodle|timetable|room|attendance|weeks? \d|\d\s*(?:am|pm)|led by|module leader)\b", re.I)


def question_passages(chunks: list[dict], target_words: int = 180) -> list[dict]:
    """Short passages for question writing, best first but spread across the lecture."""
    cleaned = clean_for_model(chunks)
    groups: list[list[dict]] = []
    cur: list[dict] = []
    words = 0
    for ch in cleaned:
        n = len((ch["text"] + " " + ch.get("notes", "")).split())
        if cur and words + n > target_words:
            groups.append(cur)
            cur, words = [], 0
        cur.append(ch)
        words += n
    if cur:
        groups.append(cur)

    def score(g: list[dict]) -> float:
        text = " ".join(c["text"] + " " + c.get("notes", "") for c in g)
        sents = textkit.sentences(text)
        defs = sum(1 for x in sents if textkit.DEFN_RE.match(x))
        admin = len(ADMIN_RE.findall(text))
        return len(text.split()) / 60 + 2.0 * defs + 0.5 * len(sents) - 3.0 * admin

    scored = [(score(g), i, g) for i, g in enumerate(groups)]
    good = [x for x in scored if x[0] > 1.0] or scored
    # round-robin over thirds of the lecture so questions aren't all from the start
    thirds = [sorted([x for x in good if x[1] * 3 // max(1, len(groups)) == t], key=lambda x: -x[0])
              for t in range(3)]
    order = []
    while any(thirds):
        for t in thirds:
            if t:
                order.append(t.pop(0))
    out = []
    for _, _, g in order:
        out.append({"refs": [c["slide_or_page"] for c in g], "chunks": g,
                    "text": "\n\n".join(f"[{c['slide_or_page']}]\n{c['text']}" +
                                        (f"\nSpeaker notes: {c['notes']}" if c.get("notes") else "") for c in g),
                    "words": sum(len(c["text"].split()) for c in g)})
    return out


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
    # models sometimes write maths as LaTeX: \( q_0 \), \delta, \Sigma, \subseteq
    latex = {r"\delta": "δ", r"\Sigma": "Σ", r"\sigma": "σ", r"\epsilon": "ε", r"\varepsilon": "ε",
             r"\subseteq": "⊆", r"\cup": "∪", r"\cap": "∩", r"\in": "∈", r"\times": "×",
             r"\rightarrow": "→", r"\to": "→", r"\geq": "≥", r"\leq": "≤", r"\ldots": "…", r"\{": "{", r"\}": "}"}
    text = re.sub(r"\\[()\[\]]", "", text)
    for k, v in latex.items():
        text = text.replace(k, v)
    text = re.sub(r"_\{?(\w)\}?", r"\1", text)  # q_0 -> q0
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
        line = re.sub(r"\s*(\[(?:Slide|Page|Section|Table)[^\]]*\])\s*([.;,])\s*$", r"\2 \1", line)
        lines.append(f"• {line}" if not line.endswith(":") else line)
    return "\n".join(lines)


REF_RE = re.compile(r"\[((?:Slide|Page|Section|Table)[^\]]*)\]")


def bullet_refs(line: str) -> list[str]:
    """Source labels at the end of a summary bullet (SUM-08)."""
    return REF_RE.findall(line)


def fix_refs(text: str, labels: list[str]) -> str:
    """Make source labels match the deck (SUM-08): small models write [Slide 12] for a PDF whose
    pages are 'Page 12'. Unknown labels are mapped to a real one with the same number, or dropped."""
    known = set(labels)
    by_num: dict[str, str] = {}
    for lab in labels:
        m = re.search(r"(\d+)", lab)
        if m:
            by_num.setdefault(m.group(1), lab)

    def one(label: str) -> str | None:
        label = label.strip()
        if label in known:
            return label
        m = re.search(r"(\d+)", label)
        return by_num.get(m.group(1)) if m else None

    def repl(m: re.Match) -> str:
        fixed = [x for x in (one(p) for p in m.group(1).split(",")) if x]
        return f"[{', '.join(dict.fromkeys(fixed))}]" if fixed else ""

    return REF_RE.sub(repl, text)
