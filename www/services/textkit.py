"""AI-free text tools: question validation, de-duplication, key terms, extractive
summaries and the fallback question generator (QGN-02, QGN-06, QGN-07, SET-10)."""
from __future__ import annotations

import difflib
import random
import re
from collections import Counter
from typing import Any, Optional

STOPWORDS = set("""
a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having
he her here hers herself him himself his how i if in into is it its itself just me more most my myself no
nor not now of off on once only or other our ours ourselves out over own same she should so some such than
that the their theirs them themselves then there these they this those through to too under until up very
was we were what when where which while who whom why will with you your yours yourself yourselves may might
must shall would use used using one two three many much new well like via per e.g i.e etc lecture slide
slides page week today example examples figure fig chapter section notes speaker module course student
students learning outcome outcomes make makes made take takes taken cover covers form forms give gives
get gets equation definition introduction summary today recap key important called known
""".split())

SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9“\"(])|\n+")
DEF_PATTERNS = [
    re.compile(r"^(?P<term>[A-Z][\w\- ]{1,50}?)\s*(?::|–|—| - )\s*(?P<def>.{12,240})$"),
    re.compile(r"^(?:An?|The)?\s*(?P<term>[A-Za-z][\w\- ]{1,50}?)\s+(?:is|are|refers to|means|describes)\s+"
               r"(?P<def>(?:an?|the|when|how|a measure|the process)\b.{8,240})$", re.I),
]


ARTICLES = {"the", "a", "an", "this", "these", "those", "our", "its", "their"}


def clean_term(term: str) -> str:
    """Tidy a candidate key term; return '' if it isn't a sensible term."""
    words = term.strip(" .,:;").split()
    while words and words[0].lower() in ARTICLES:
        words = words[1:]
    if not 1 <= len(words) <= 4:
        return ""
    if words[0].lower() in STOPWORDS or words[-1].lower() in STOPWORDS:
        return ""
    if any(w.lower() in STOPWORDS and w.lower() not in ("of", "and") for w in words):
        return ""
    return " ".join(words)


def term_re(term: str) -> str:
    return rf"(?<![\w-]){re.escape(term)}(?![\w-])"


def sentences(text: str) -> list[str]:
    out = []
    for s in SENT_RE.split(text):
        s = re.sub(r"\s+", " ", s).strip(" •-–*\t")
        if len(s.split()) >= 4:
            out.append(s)
    return out


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z\-']+", text.lower()) if w not in STOPWORDS and len(w) > 2]


# ------------------------------------------------------------ validation
def validate_question(q: Any) -> Optional[dict]:
    """Return a normalised question or None. Exactly 4 distinct options, exactly one
    correct answer, an explanation and a source reference (QGN-02, NFR-13)."""
    if not isinstance(q, dict):
        return None
    stem = q.get("stem") or q.get("question")
    options = q.get("options") or q.get("choices")
    if not isinstance(stem, str) or not isinstance(options, list):
        return None
    stem = stem.strip()
    if len(stem) < 8 or len(stem) > 400:
        return None
    if len(options) != 4:
        return None
    opts = []
    for o in options:
        if isinstance(o, dict):
            o = o.get("text") or o.get("option")
        if not isinstance(o, (str, int, float)):
            return None
        o = re.sub(r"^\s*(?:[A-Da-d1-4][\).:]\s+)", "", str(o)).strip()
        if not o or len(o) > 200:
            return None
        opts.append(o)
    if len({o.lower() for o in opts}) != 4:
        return None
    ci = q.get("correct_index", q.get("answer_index", q.get("answer")))
    if isinstance(ci, str):
        s = ci.strip()
        if s.isdigit():
            ci = int(s)
        elif len(s) == 1 and s.upper() in "ABCD":
            ci = "ABCD".index(s.upper())
        else:
            matches = [i for i, o in enumerate(opts) if o.lower() == s.lower()]
            ci = matches[0] if len(matches) == 1 else None
    if isinstance(ci, bool) or not isinstance(ci, int) or not 0 <= ci <= 3:
        return None
    explanation = str(q.get("explanation") or "").strip()
    if not explanation:
        return None
    source = str(q.get("source_ref") or q.get("source") or "").strip()
    difficulty = str(q.get("difficulty") or "medium").lower().strip()
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"
    return {"stem": stem, "options": opts, "correct_index": ci, "explanation": explanation[:500],
            "source_ref": source[:60], "difficulty": difficulty}


def _norm(s: str) -> str:
    return " ".join(tokens(s))


def is_near_duplicate(a: str, b: str, threshold: float = 0.82) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return a.strip().lower() == b.strip().lower()
    if na == nb:
        return True
    sa, sb = set(na.split()), set(nb.split())
    jacc = len(sa & sb) / max(1, len(sa | sb))
    return jacc >= 0.8 or difflib.SequenceMatcher(None, na, nb).ratio() >= threshold


def dedupe(questions: list[dict], existing_stems: list[str] = ()) -> list[dict]:
    """Drop duplicate and near-duplicate questions (QGN-06)."""
    kept: list[dict] = []
    seen = list(existing_stems)
    for q in questions:
        if any(is_near_duplicate(q["stem"], s) for s in seen):
            continue
        kept.append(q)
        seen.append(q["stem"])
    return kept


# ------------------------------------------------------------- key terms
def extract_key_terms(chunks: list[dict], limit: int = 15) -> list[dict]:
    """Key terms with one-line definitions, no AI (fallback for SUM-03)."""
    defs: dict[str, dict] = {}
    all_text = []
    for ch in chunks:
        body = ch["text"] + ("\n" + ch["notes"] if ch.get("notes") else "")
        all_text.append(body)
        for line in body.split("\n"):
            for s in sentences(line) or [line.strip()]:
                for pat in DEF_PATTERNS:
                    m = pat.match(s.strip())
                    if not m:
                        continue
                    term = clean_term(m.group("term"))
                    if not term:
                        continue
                    key = term.lower()
                    if key not in defs:
                        definition = m.group("def").strip()
                        definition = definition[0].upper() + definition[1:]
                        defs[key] = {"term": term, "definition": definition.rstrip(".") + ".",
                                     "source_ref": ch["slide_or_page"], "sentence": s}
                    break
    text = "\n".join(all_text)
    # frequent capitalised phrases and frequent words fill in the gaps
    freq = Counter(tokens(text))
    bigrams: Counter = Counter()
    for line in text.split("\n"):
        toks = re.findall(r"[a-z][a-z\-']+", line.lower())
        for a, b in zip(toks, toks[1:]):
            if a not in STOPWORDS and b not in STOPWORDS and len(a) > 2 and len(b) > 2:
                bigrams[f"{a} {b}"] += 1
    caps = Counter(clean_term(m.group(0)) for m in re.finditer(
        r"\b(?:[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b", text))
    candidates: list[tuple[float, str]] = []
    for phrase, n in caps.items():
        if phrase and n >= 2:
            candidates.append((n * (1.5 if " " in phrase else 1.0), phrase))
    for bg, n in bigrams.items():
        if n >= 2:
            candidates.append((n * 1.6, bg))
    in_bigram = {w for bg, n in bigrams.items() if n >= 2 for w in bg.split()}
    for w, n in freq.most_common(60):
        if n >= 3 and len(w) > 4 and w not in in_bigram:
            candidates.append((n * 0.8, w))
    candidates.sort(reverse=True)
    for _, term in candidates:
        if len(defs) >= limit:
            break
        key = term.lower()
        if key.rstrip("s") in {k.rstrip("s") for k in defs}:
            continue
        if key in defs or any(re.search(rf"\b{re.escape(key)}\b", k) or re.search(rf"\b{re.escape(k)}\b", key)
                              for k in defs):
            continue
        for ch in chunks:
            for s in sentences(ch["text"] + "\n" + (ch.get("notes") or "")):
                if re.search(term_re(term), s, re.I) and 6 <= len(s.split()) <= 40:
                    defs[key] = {"term": term[:1].upper() + term[1:], "definition": s.rstrip(".") + ".",
                                 "source_ref": ch["slide_or_page"], "sentence": s}
                    break
            if key in defs:
                break
    return list(defs.values())[:limit]


# ------------------------------------------------------ extractive summary
def extractive_summary(chunks: list[dict], bullets: int = 5) -> str:
    """Pick the most central sentences, each tagged with its source (fallback for SUM-01)."""
    scored: list[tuple[float, int, str, str]] = []
    freq = Counter()
    for ch in chunks:
        freq.update(tokens(ch["text"]))
    order = 0
    for ch in chunks:
        for s in sentences(ch["text"]):
            toks = tokens(s)
            if not 5 <= len(s.split()) <= 45 or not toks:
                continue
            score = sum(freq[t] for t in set(toks)) / (len(toks) ** 0.6)
            scored.append((score, order, s, ch["slide_or_page"]))
            order += 1
    if not scored:
        lines = [(ch["text"].split("\n")[0], ch["slide_or_page"]) for ch in chunks if ch["text"]]
        return "\n".join(f"• {t} [{ref}]" for t, ref in lines[:bullets])
    best = sorted(scored, reverse=True)[: bullets * 3]
    picked: list[tuple[int, str, str]] = []
    for score, order, s, ref in best:
        if len(picked) >= bullets:
            break
        if any(is_near_duplicate(s, p[1], 0.7) for p in picked):
            continue
        picked.append((order, s, ref))
    picked.sort()
    return "\n".join(f"• {s.rstrip('.')}. [{ref}]" for _, s, ref in picked)


def part_summary(text: str, max_words: int = 35) -> str:
    ss = sentences(text)
    if not ss:
        first = " ".join(text.split()[:max_words])
        return first
    out = ss[0]
    if len(out.split()) > max_words:
        out = " ".join(out.split()[:max_words]) + "…"
    return out


# ------------------------------------------------------ fallback questions
def fallback_questions(chunks: list[dict], n: int = 10, seed: Optional[int] = None,
                       existing_stems: list[str] = (), terms: Optional[list[dict]] = None) -> list[dict]:
    """No-AI generator: pick key sentences, blank a key term, use other key terms as
    distractors (QGN-07)."""
    rng = random.Random(seed)
    terms = terms or extract_key_terms(chunks, limit=30)
    for t in terms:
        t["term"] = t["term"][:1].upper() + t["term"][1:]
    names = [t["term"] for t in terms]
    if len(names) < 4:
        # pad the distractor pool with frequent content words
        freq = Counter()
        for ch in chunks:
            freq.update(tokens(ch["text"]))
        for w, _ in freq.most_common(40):
            if w not in {x.lower() for x in names}:
                names.append(w.capitalize())
            if len(names) >= 8:
                break
    if len(names) < 4:
        return []
    out: list[dict] = []
    # 1) definition questions: "Which term matches this definition?"
    for t in terms:
        d = t["definition"]
        blanked = re.sub(term_re(t["term"]), "_____", d, flags=re.I)
        distract = [x for x in names if x.lower() != t["term"].lower()
                    and x.lower() not in t["term"].lower() and t["term"].lower() not in x.lower()
                    and not re.search(term_re(x), blanked, re.I)]
        if len(distract) < 3:
            continue
        opts = rng.sample(distract, 3) + [t["term"]]
        rng.shuffle(opts)
        out.append({
            "stem": f"Which term best fits this description? “{blanked}”",
            "options": opts, "correct_index": opts.index(t["term"]),
            "explanation": f"{t['term']}: {d}", "source_ref": t.get("source_ref", ""),
            "difficulty": "easy", "generator": "fallback",
        })
    # 2) cloze questions from key sentences
    for ch in chunks:
        for s in sentences(ch["text"] + "\n" + (ch.get("notes") or "")):
            if not 7 <= len(s.split()) <= 40:
                continue
            for t in terms:
                if re.search(term_re(t["term"]), s, re.I) and s != t.get("sentence"):
                    distract = [x for x in names if x.lower() != t["term"].lower()
                                and x.lower() not in s.lower()]
                    if len(distract) < 3:
                        continue
                    blanked = re.sub(term_re(t["term"]), "_____", s, count=1, flags=re.I)
                    opts = rng.sample(distract, 3) + [t["term"]]
                    rng.shuffle(opts)
                    out.append({
                        "stem": f"Fill in the blank: {blanked}",
                        "options": opts, "correct_index": opts.index(t["term"]),
                        "explanation": f"The original line on {ch['slide_or_page']} reads: “{s}”",
                        "source_ref": ch["slide_or_page"], "difficulty": "medium", "generator": "fallback",
                    })
                    break
    rng.shuffle(out)
    valid = [v for v in (validate_question(q) for q in out) if v]
    for v in valid:
        v["generator"] = "fallback"
    return dedupe(valid, list(existing_stems))[:n]
