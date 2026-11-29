"""Multiple-choice questions: the prompts, validating what the model returns, catching wrong
answers and dropping duplicates (QGN-02, QGN-03, QGN-06, NFR-13)."""
from __future__ import annotations

import re
from typing import Any, Optional

from .textkit import is_near_duplicate, tokens

LETTERS = "ABCD"
OPTION_PREFIX_RE = re.compile(r"^\s*(?:[A-Da-d1-4][\).:]\s+)")  # "A) ", "b. ", "3: "


# ---------------------------------------------------------------- prompts
def question_prompt(passage: dict, n: int = 1) -> str:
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
        f"- source is the label of the slide/page the answer comes from, one of: {', '.join(passage['refs'])}.\n"
        "- difficulty is easy, medium or hard.\n"
        'Reply only with JSON: {"questions": [{"stem": "...", "options": ["...", "...", "...", "..."], '
        '"answer": "...", "explanation": "...", "source": "Slide 1", "difficulty": "medium"}]}\n\n'
        f"LECTURE TEXT:\n{passage['text']}"
    )


def verify_prompt(q: dict, source: str) -> str:
    """Ask the model to answer a question from the source, without telling it the answer."""
    opts = "\n".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(q["options"]))
    return ("Answer this multiple-choice question using ONLY the text below. "
            'Reply only with JSON: {"answer": "<letter A, B, C or D>"}\n\n'
            f"TEXT:\n{source}\n\nQUESTION: {q['stem']}\n{opts}")


def verify_agrees(q: dict, reply: Any) -> bool:
    """Did the model's own answer (a letter or an option's text) match the marked one?
    An answer we can't read counts as agreement, so a failed check doesn't lose a question."""
    ans = str(reply.get("answer", "") if isinstance(reply, dict) else "").strip()
    m = re.match(r"^\(?([A-Da-d])\b", ans)
    if m:
        return LETTERS.index(m.group(1).upper()) == q["correct_index"]
    hits = [i for i, o in enumerate(q["options"]) if o.lower() == ans.lower()]
    return hits == [q["correct_index"]] if hits else True


# ------------------------------------------------------------- validation
def _options(raw: Any) -> Optional[list[str]]:
    """Four distinct, non-empty option texts, with any 'A)' prefixes removed."""
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    opts = []
    for o in raw:
        if isinstance(o, dict):
            o = o.get("text") or o.get("option")
        if not isinstance(o, (str, int, float)):
            return None
        o = OPTION_PREFIX_RE.sub("", str(o)).strip()
        if not o or len(o) > 200:
            return None
        opts.append(o)
    return opts if len({o.lower() for o in opts}) == 4 else None


def _match_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _correct_index(q: dict, opts: list[str]) -> Optional[int]:
    """Which option is correct. The answer's text beats an index, because small models miscount."""
    index = q.get("correct_index", q.get("answer_index", q.get("answer")))
    answer = q.get("answer")
    if isinstance(answer, str) and answer.strip():
        a = _match_key(OPTION_PREFIX_RE.sub("", answer))
        keys = [_match_key(o) for o in opts]
        hits = [i for i, k in enumerate(keys) if k == a]
        if not hits and len(a) >= 3:  # the model often pads the answer ("X, either in principle…") or trims it
            hits = [i for i, k in enumerate(keys) if k and (a.startswith(k) or k.startswith(a))]
        if len(hits) == 1:
            return hits[0]
        if not isinstance(index, int) or isinstance(index, bool):
            return None
    if isinstance(index, str):
        s = index.strip()
        if s.isdigit():
            index = int(s)
        elif len(s) == 1 and s.upper() in LETTERS:
            index = LETTERS.index(s.upper())
        else:
            same = [i for i, o in enumerate(opts) if o.lower() == s.lower()]
            index = same[0] if len(same) == 1 else None
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 3:
        return None
    return index


def validate_question(q: Any) -> Optional[dict]:
    """Return a normalised question, or None if it isn't usable: it needs a stem, exactly 4 distinct
    options, exactly one correct answer and an explanation (QGN-02, NFR-13)."""
    if not isinstance(q, dict):
        return None
    stem = q.get("stem") or q.get("question")
    # 3+ characters: a home-made question like "Again?" is fine, and must survive being shared
    if not isinstance(stem, str) or not 3 <= len(stem.strip()) <= 400:
        return None
    opts = _options(q.get("options") or q.get("choices"))
    if opts is None:
        return None
    index = _correct_index(q, opts)
    explanation = str(q.get("explanation") or "").strip()
    if index is None or not explanation:
        return None
    difficulty = str(q.get("difficulty") or "medium").lower().strip()
    return {"stem": stem.strip(), "options": opts, "correct_index": index, "explanation": explanation[:500],
            "source_ref": str(q.get("source_ref") or q.get("source") or "").strip()[:60],
            "difficulty": difficulty if difficulty in ("easy", "medium", "hard") else "medium"}


def _stems(text: str) -> set[str]:
    return {t[:5] for t in tokens(text)}


def answer_supported(q: dict, source_text: str) -> bool:
    """Catch the model marking a wrong option as correct (NFR-13): reject a question when the
    marked answer shares nothing with its cited slide while another option clearly does."""
    src = _stems(source_text)
    stem_words = _stems(q["stem"])
    overlap = [len((_stems(o) - stem_words) & src) for o in q["options"]]
    best_other = max(n for i, n in enumerate(overlap) if i != q["correct_index"])
    return not (overlap[q["correct_index"]] == 0 and best_other >= 2)


def best_ref(q: dict, chunks: list[dict], refs: list[str]) -> str:
    """The slide/page (out of refs) sharing most words with the question and its answer."""
    want = set(tokens(q["stem"] + " " + q["options"][q["correct_index"]]))
    best, score = (refs[0] if refs else ""), -1
    for ch in chunks:
        if ch["slide_or_page"] in refs:
            s = len(want & set(tokens(ch["text"] + " " + ch.get("notes", ""))))
            if s > score:
                best, score = ch["slide_or_page"], s
    return best


def dedupe(questions: list[dict], existing_stems: list[str] = ()) -> list[dict]:
    """Drop duplicate and near-duplicate questions (QGN-06)."""
    kept: list[dict] = []
    seen = list(existing_stems)
    for q in questions:
        if not any(is_near_duplicate(q["stem"], s) for s in seen):
            kept.append(q)
            seen.append(q["stem"])
    return kept
