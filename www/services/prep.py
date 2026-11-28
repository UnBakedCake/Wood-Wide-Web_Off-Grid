"""Getting a deck's text ready for the model (IMP-07). The stored deck is never changed: these
functions return cleaned copies and groups of slides small enough for a local model."""
from __future__ import annotations

import re
import unicodedata

from .textkit import DEFN_RE, chunk_text, is_admin, is_near_duplicate, sentences

MIN_WORDS = 500
MAX_WORDS = 1000

MATH_RE = re.compile(r"[=∈∉δΣ∑∗*∪∩→⊆⊂≠≤≥λε]")
# Narrower than textkit.ADMIN_RE: only used to rank passages, so "in this lecture" isn't penalised
ADMIN_HINTS_RE = re.compile(r"\b(tutorials?|lectures? (?:are|will)|office hours?|assessment|deadline|blackboard|"
                            r"moodle|timetable|room|attendance|weeks? \d|\d\s*(?:am|pm)|led by|module leader)\b", re.I)


def _nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def _line_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def clean_for_model(chunks: list[dict]) -> list[dict]:
    """A copy of the deck's text that small models cope with. Slide exports are full of things that
    make a 3B model loop, so this removes:
      1. lines that repeat on many pages (footers, course codes, page numbers),
      2. diagram labels ('a a', 'q0 q1', 'a, b'),
      3. animation build-up slides that repeat the slide before."""
    page_count: dict[str, int] = {}
    for ch in chunks:
        for key in {_line_key(l) for l in _nfkc(ch["text"]).split("\n") if l.strip()}:
            page_count[key] = page_count.get(key, 0) + 1
    many = max(4, int(len(chunks) * 0.3))
    boilerplate = {k for k, n in page_count.items() if n >= many and len(k) < 60}

    def keep_line(line: str) -> bool:
        line = line.strip()
        if not line or _line_key(line) in boilerplate or re.fullmatch(r"[\d\s.,/|-]+", line):
            return False
        is_label = all(len(t) <= 3 for t in re.split(r"[\s,;]+", line) if t)
        return not is_label or bool(MATH_RE.search(line))

    out: list[dict] = []
    for ch in chunks:
        text = "\n".join(l for l in _nfkc(ch["text"]).split("\n") if keep_line(l))
        notes = _nfkc(ch.get("notes", ""))
        if len((text + " " + notes).split()) < 4:
            continue  # nothing left but a title or a diagram
        if out and is_near_duplicate(text, out[-1]["text"], 0.85):
            continue  # the same slide again
        out.append({**ch, "text": text, "notes": notes})
    return out or [dict(c, text=_nfkc(c["text"])) for c in chunks]


def drop_admin(chunks: list[dict]) -> list[dict]:
    """Leave out pages about the course (times, rooms, assessment), unless that's all there is."""
    return [c for c in chunks if not is_admin(chunk_text(c))] or chunks


def content_chunks(chunks: list[dict]) -> list[dict]:
    """Cleaned pages about the subject: what the offline tools work from."""
    return drop_admin(clean_for_model(chunks))


def _body(ch: dict) -> str:
    return ch["text"] + (f"\nSpeaker notes: {ch['notes']}" if ch.get("notes") else "")


def _window(group: list[dict]) -> dict:
    """Slides joined into one labelled text, remembering which slides it covers."""
    return {"refs": [c["slide_or_page"] for c in group],
            "text": "\n\n".join(f"[{c['slide_or_page']}]\n{_body(c)}" for c in group)}


def model_windows(chunks: list[dict], min_words: int = MIN_WORDS, max_words: int = MAX_WORDS) -> list[dict]:
    """Group cleaned slides into windows of ~500-1,000 words for the model. Each window is
    {'refs': [slide labels], 'text': labelled text, 'words': n}."""
    windows: list[dict] = []
    group: list[dict] = []
    words = 0
    for ch in clean_for_model(chunks):
        n = len(_body(ch).split())
        if group and words + n > max_words and words >= min_words // 2:
            windows.append({**_window(group), "words": words})
            group, words = [], 0
        group.append(ch)
        words += n
    if group:
        windows.append({**_window(group), "words": words})
    return windows


def _passage_score(group: list[dict]) -> float:
    """Passages with definitions and full sentences make the best questions; course admin the worst."""
    text = " ".join(chunk_text(c) for c in group)
    sents = sentences(text)
    definitions = sum(1 for s in sents if DEFN_RE.match(s))
    admin = len(ADMIN_HINTS_RE.findall(text))
    return len(text.split()) / 60 + 2.0 * definitions + 0.5 * len(sents) - 3.0 * admin


def question_passages(chunks: list[dict], target_words: int = 180) -> list[dict]:
    """Short passages to write questions from, best first but spread across the lecture. Small models
    write far better questions from ~180 focused words than from 1,000 words of dense notes."""
    groups: list[list[dict]] = []
    group: list[dict] = []
    words = 0
    for ch in clean_for_model(chunks):
        n = len(chunk_text(ch).split())
        if group and words + n > target_words:
            groups.append(group)
            group, words = [], 0
        group.append(ch)
        words += n
    if group:
        groups.append(group)

    scored = [(_passage_score(g), i, g) for i, g in enumerate(groups)]
    good = [x for x in scored if x[0] > 1.0] or scored
    # take turns between the start, middle and end of the lecture so questions aren't all from the start
    thirds = [sorted((x for x in good if x[1] * 3 // max(1, len(groups)) == t), key=lambda x: -x[0]) for t in range(3)]
    order = []
    while any(thirds):
        for third in thirds:
            if third:
                order.append(third.pop(0)[2])
    return [{**_window(g), "chunks": g, "words": sum(len(c["text"].split()) for c in g)} for g in order]
