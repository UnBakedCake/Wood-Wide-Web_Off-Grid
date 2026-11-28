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
means let required possibly given therefore since assume then flip last first next every each
following shown below above case cases form prove proof suppose consider recall exercise exercises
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
    joined = " ".join(words)
    if len(joined.replace(" ", "")) < 4 or not re.search(r"[a-z]{3}", joined.lower()):
        return ""  # 'AB', 'q0', single symbols
    return joined


def term_re(term: str) -> str:
    return rf"(?<![\w-]){re.escape(term)}(?![\w-])"


LECTURER_NOTE_RE = re.compile(r"^(?:stress|mention|draw|remember|note|explain|ask|show|point out|emphasi[sz]e|"
                              r"remind|recap|pause|demo|click|go back|today we|we will|next week)\b", re.I)


BULLET_RE = re.compile(r"^\s*(?:[•●▪◦‣∙*–-]|\d+[.)])\s+")


def join_wrapped_lines(text: str) -> str:
    """PDFs and slide exports break sentences across lines. Re-join a line with the next one when it
    doesn't end a sentence and the next line carries on (lowercase start, not a new bullet)."""
    lines = [l.rstrip() for l in text.split("\n")]
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            out.append("")
            continue
        if (out and out[-1] and not out[-1].rstrip().endswith((".", "!", "?", ":", ";"))
                and not BULLET_RE.match(stripped) and stripped[:1].islower()):
            out[-1] = out[-1].rstrip() + " " + stripped
        else:
            out.append(stripped)
    return "\n".join(out)


ADMIN_RE = re.compile(r"\b(tutorials?|lectures?|office hours?|assessment|deadline|weeks? \d|\d\s*(?:am|pm)|"
                      r"led by|module leader|timetable|final exam|coursework|wooclap|blackboard|moodle|enter code|"
                      r"participation)\b", re.I)


def is_admin(text: str) -> bool:
    """A page about the course (times, people, assessment) rather than the subject."""
    return len(ADMIN_RE.findall(text)) >= 2


def sentences(text: str) -> list[str]:
    """Content sentences. Instructions to the lecturer in speaker notes ("Stress that…") are left out."""
    out = []
    text = join_wrapped_lines(text)
    for s in SENT_RE.split(text):
        s = re.sub(r"\s+", " ", s).strip(" •-–*\t")
        if len(s.split()) >= 4 and not LECTURER_NOTE_RE.match(s):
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
    ans = q.get("answer")
    if isinstance(ans, str) and ans.strip():  # the answer's text beats an index: small models miscount
        def key(t: str) -> str:
            return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
        a = key(re.sub(r"^\s*(?:[A-Da-d1-4][\).:]\s+)", "", ans))
        hits = [i for i, o in enumerate(opts) if key(o) == a]
        if not hits and len(a) >= 3:
            # the model often pads the answer ("X, either in principle or in practice") or trims it
            hits = [i for i, o in enumerate(opts) if key(o) and (a.startswith(key(o)) or key(o).startswith(a))]
        if len(hits) == 1:
            ci = hits[0]
        elif not isinstance(ci, int) or isinstance(ci, bool):
            return None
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


def _stems(text: str) -> set[str]:
    return {t[:5] for t in tokens(text)}


def answer_supported(q: dict, source_text: str) -> bool:
    """Catch the model marking a wrong option as correct (NFR-13): reject a question when the
    marked answer shares nothing with its cited slide while another option clearly does."""
    src = _stems(source_text)
    stem_words = _stems(q["stem"])
    overlap = [len((_stems(o) - stem_words) & src) for o in q["options"]]
    right = overlap[q["correct_index"]]
    best_other = max(o for i, o in enumerate(overlap) if i != q["correct_index"])
    return not (right == 0 and best_other >= 2)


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
    from .importer import clean_for_model
    chunks = clean_for_model(chunks)
    chunks = [c for c in chunks if not is_admin(c["text"] + " " + (c.get("notes") or ""))] or chunks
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
                                     "source_ref": ch["slide_or_page"], "sentence": s, "kind": "definition"}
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
        if n >= 3 and clean_term(bg):  # a phrase used again and again is a real term
            candidates.append((n * 1.6, bg))
    # single words only if the lecture capitalises them as names/acronyms (DFA, Turing), not plain verbs
    caps_words = Counter(m.group(0) for m in re.finditer(r"\b[A-Z][A-Za-z]{2,}\b", text))
    in_bigram = {w for bg, n in bigrams.items() if n >= 3 for w in bg.split()}
    for w, n in freq.most_common(60):
        if n >= 3 and len(w) > 4 and w not in in_bigram and caps_words.get(w.capitalize(), 0) + \
                caps_words.get(w.upper(), 0) >= 2:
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
                                 "source_ref": ch["slide_or_page"], "sentence": s, "kind": "mention"}
                    break
            if key in defs:
                break
    return list(defs.values())[:limit]


# ------------------------------------------------------ extractive summary
def _split_title(ch: dict) -> tuple[str, str]:
    """A slide's first short line is usually its title; return (title, body)."""
    lines = [l.strip() for l in ch["text"].split("\n") if l.strip()]
    if len(lines) > 1 and len(lines[0].split()) <= 10 and not lines[0].endswith((".", "!", ":")):
        title = re.sub(r"^(?:what|why|how)\s+(?:is|are|does|do)\s+(?:an?\s+|the\s+)?", "", lines[0], flags=re.I)
        title = title.rstrip("?").strip()
        return title[:1].upper() + title[1:], "\n".join(lines[1:])
    label = ch["slide_or_page"]
    if label.startswith("Section: "):
        return label[9:], "\n".join(lines)
    return "", "\n".join(lines)


DEFN_RE = re.compile(r"^(?:an?\s+|the\s+)?[\w\-]+(?:\s+[\w\-]+){0,4}\s+(?:is|are|refers to|means|describes)\s+"
                     r"(?:an?|the|when|how|where|small|large|a\s+series)\b", re.I)


def _sentence_score(s: str, title: str, deck_freq: Counter) -> float:
    if LECTURER_NOTE_RE.match(s):
        return -1.0  # instructions to the lecturer, not content
    words = s.split()
    n = len(words)
    if n < 6 or n > 40:
        return -1.0
    score = 1.0
    if 9 <= n <= 28:
        score += 1.0
    if DEFN_RE.match(s):
        score += 1.5  # definitions make the best summary lines
    toks = set(tokens(s))
    ttoks = set(tokens(title))
    if ttoks and toks & ttoks:
        score += 1.2  # on-topic for its slide
    if re.search(r"->|=|\+|\d+\s*%", s):
        score -= 2.5  # equations read badly as summary bullets
    if not s[:1].isupper():
        score -= 0.8  # fragments
    # reward content words that matter across the deck, but only a little (avoid one-topic bias)
    score += 0.15 * min(6, sum(1 for t in toks if deck_freq[t] >= 2))
    return score


def extractive_summary(chunks: list[dict], bullets: int = 5, variant: int = 0, detailed: bool = False) -> str:
    """AI-free summary (fallback for SUM-01). It covers the whole lecture: the deck is split into
    `bullets` consecutive sections and each contributes its clearest sentence, prefixed with its slide
    title. `variant` picks the next-best sentences so Regenerate gives a different version (SUM-07).
    Every bullet ends with its source (SUM-08)."""
    from .importer import clean_for_model
    raw_first = chunks[0] if chunks else None
    chunks = [c for c in clean_for_model(chunks) if not is_admin(c["text"] + " " + c.get("notes", ""))] or chunks
    deck_freq: Counter = Counter()
    for ch in chunks:
        deck_freq.update(tokens(ch["text"]))
    slides = []
    for ch in chunks:
        title, body = _split_title(ch)
        cands = []
        for src, weight in ((body, 1.0), (ch.get("notes") or "", 0.6)):
            for sent in sentences(src):
                sc = _sentence_score(sent, title, deck_freq) * weight
                if sc > 0:
                    cands.append((sc, sent))
        cands.sort(key=lambda c: -c[0])
        if cands:
            slides.append({"ref": ch["slide_or_page"], "title": title, "cands": cands,
                           "weight": cands[0][0] + 0.02 * len(cands)})
    if not slides:
        lines = [(ch["text"].split("\n")[0], ch["slide_or_page"]) for ch in chunks if ch["text"]]
        return "\n".join(f"• {t} [{ref}]" for t, ref in lines[:bullets])
    # a short opening title slide ("Photosynthesis — how plants turn light into food") isn't content
    first_words = len(raw_first["text"].split()) if raw_first else 0
    if len(slides) > 3 and raw_first and slides[0]["ref"] == raw_first["slide_or_page"] and first_words <= 15:
        slides = slides[1:]

    def stem_set(text):
        return {t.rstrip("s") for t in tokens(text)}

    def fmt(title, sent, ref):
        sent = sent.rstrip(" .") + "."
        if title and not stem_set(title) <= stem_set(sent):
            return f"• {title.rstrip('?')} — {sent} [{ref}]"
        return f"• {sent} [{ref}]"

    if detailed:  # every slide, under its title, up to two points
        out = []
        for sl in slides:
            out.append(f"{sl['title'] or sl['ref']}:")
            k = len(sl["cands"])
            for j in range(min(2, k)):
                sent = sl["cands"][(j + variant) % k][1]
                out.append(f"• {sent.rstrip(' .')}. [{sl['ref']}]")
        return "\n".join(out)

    # split the deck into `bullets` consecutive groups so the summary covers the whole lecture
    groups: list[list[dict]] = []
    n = min(bullets, len(slides))
    for g in range(n):
        groups.append(slides[g * len(slides) // n:(g + 1) * len(slides) // n])
    out, used = [], []
    for g in groups:
        options = [(sl, c) for sl in g for c in sl["cands"]]
        options.sort(key=lambda o: -(o[1][0] + 0.3 * o[0]["weight"]))
        options = [o for o in options if not any(is_near_duplicate(o[1][1], u, 0.7) for u in used)]
        if not options:
            continue
        sl, (sc, sent) = options[variant % min(3, len(options))]
        used.append(sent)
        out.append(fmt(sl["title"], sent, sl["ref"]))
    return "\n".join(out)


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
    from .importer import clean_for_model
    chunks = [c for c in clean_for_model(chunks)
              if not is_admin(c["text"] + " " + c.get("notes", ""))]  # skip course-admin pages
    if not chunks:
        return []
    terms = [t for t in (terms or extract_key_terms(chunks, limit=18)) if clean_term(t["term"])]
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
        if t.get("kind", "definition") != "definition" or len(t["definition"].split()) < 6:
            continue  # "which term fits" only works for a real definition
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
            if not 8 <= len(s.split()) <= 40 or not s[:1].isupper() or not s.rstrip().endswith((".", "!", "?")):
                continue  # complete sentences only, not slide fragments
            if len(re.findall(r"[=∈δ∪∩→{}()\[\]]", s)) > 2:
                continue  # formulas don't make fair cloze questions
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
