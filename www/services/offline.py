"""AI-free study tools, used in low-spec mode or when the local AI isn't available (SET-02, SET-10):
an extractive summary, key terms and a fill-in-the-blank question generator (QGN-07)."""
from __future__ import annotations

import random
import re
from collections import Counter
from typing import Optional

from .prep import clean_for_model, content_chunks
from .questions import dedupe, validate_question
from .textkit import (DEFN_RE, LECTURER_NOTE_RE, STOPWORDS, capitalise, chunk_text, clean_term, is_admin,
                      is_near_duplicate, sentences, term_re, tokens)

DEF_PATTERNS = [
    re.compile(r"^(?P<term>[A-Z][\w\- ]{1,50}?)\s*(?::|–|—| - )\s*(?P<def>.{12,240})$"),  # "Term: definition"
    re.compile(r"^(?:An?|The)?\s*(?P<term>[A-Za-z][\w\- ]{1,50}?)\s+(?:is|are|refers to|means|describes)\s+"
               r"(?P<def>(?:an?|the|when|how|a measure|the process)\b.{8,240})$", re.I),  # "Term is a …"
]


# --------------------------------------------------------------- key terms
def _definitions(chunks: list[dict]) -> dict[str, dict]:
    """Terms the lecture defines outright ("Term: …", "Term is a …"), keyed by lower-case term."""
    found: dict[str, dict] = {}
    for ch in chunks:
        for line in chunk_text(ch, "\n").split("\n"):
            for s in sentences(line) or [line.strip()]:
                matches = (p.match(s.strip()) for p in DEF_PATTERNS)
                m = next((m for m in matches if m and clean_term(m.group("term"))), None)
                term = clean_term(m.group("term")) if m else ""
                if term and term.lower() not in found:
                    definition = capitalise(m.group("def").strip()).rstrip(".") + "."
                    found[term.lower()] = {"term": term, "definition": definition, "source_ref": ch["slide_or_page"],
                                           "sentence": s, "kind": "definition"}
    return found


def _frequent_terms(text: str) -> list[str]:
    """Phrases the lecture keeps using, most important first: capitalised names, repeated two-word
    phrases, and single words only if the lecture capitalises them (DFA, Turing), not plain verbs."""
    bigrams: Counter = Counter()
    for line in text.split("\n"):
        words = re.findall(r"[a-z][a-z\-']+", line.lower())
        for a, b in zip(words, words[1:]):
            if a not in STOPWORDS and b not in STOPWORDS and len(a) > 2 and len(b) > 2:
                bigrams[f"{a} {b}"] += 1
    names = Counter(clean_term(m.group(0)) for m in re.finditer(
        r"\b(?:[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b", text))
    capitalised = Counter(m.group(0) for m in re.finditer(r"\b[A-Z][A-Za-z]{2,}\b", text))

    scored: list[tuple[float, str]] = []
    scored += [(n * (1.5 if " " in p else 1.0), p) for p, n in names.items() if p and n >= 2]
    scored += [(n * 1.6, bg) for bg, n in bigrams.items() if n >= 3 and clean_term(bg)]
    in_bigram = {w for bg, n in bigrams.items() if n >= 3 for w in bg.split()}
    for w, n in Counter(tokens(text)).most_common(60):
        if (n >= 3 and len(w) > 4 and w not in in_bigram
                and capitalised.get(w.capitalize(), 0) + capitalised.get(w.upper(), 0) >= 2):
            scored.append((n * 0.8, w))
    return [term for _, term in sorted(scored, reverse=True)]


def _overlaps(key: str, known: dict) -> bool:
    """Already covered: the same term, its plural, or a term inside another."""
    if key.rstrip("s") in {k.rstrip("s") for k in known}:
        return True
    return key in known or any(re.search(rf"\b{re.escape(key)}\b", k) or re.search(rf"\b{re.escape(k)}\b", key)
                               for k in known)


def _first_mention(term: str, chunks: list[dict]) -> Optional[dict]:
    for ch in chunks:
        for s in sentences(chunk_text(ch, "\n")):
            if re.search(term_re(term), s, re.I) and 6 <= len(s.split()) <= 40:
                return {"term": capitalise(term), "definition": s.rstrip(".") + ".",
                        "source_ref": ch["slide_or_page"], "sentence": s, "kind": "mention"}
    return None


def extract_key_terms(chunks: list[dict], limit: int = 15) -> list[dict]:
    """Key terms with a one-line definition (fallback for SUM-03). Real definitions come first; then
    frequent terms, explained by the first sentence that uses them."""
    chunks = content_chunks(chunks)
    terms = _definitions(chunks)
    for term in _frequent_terms("\n".join(chunk_text(c, "\n") for c in chunks)):
        if len(terms) >= limit:
            break
        if not _overlaps(term.lower(), terms):
            mention = _first_mention(term, chunks)
            if mention:
                terms[term.lower()] = mention
    return list(terms.values())[:limit]


# -------------------------------------------------------------- summaries
def _split_title(ch: dict) -> tuple[str, str]:
    """A slide's first short line is usually its title; return (title, body)."""
    lines = [l.strip() for l in ch["text"].split("\n") if l.strip()]
    if len(lines) > 1 and len(lines[0].split()) <= 10 and not lines[0].endswith((".", "!", ":")):
        title = re.sub(r"^(?:what|why|how)\s+(?:is|are|does|do)\s+(?:an?\s+|the\s+)?", "", lines[0], flags=re.I)
        return capitalise(title.rstrip("?").strip()), "\n".join(lines[1:])
    label = ch["slide_or_page"]
    if label.startswith("Section: "):
        return label[9:], "\n".join(lines)
    return "", "\n".join(lines)


def _sentence_score(s: str, title: str, deck_freq: Counter) -> float:
    """How good a summary line a sentence makes. Negative means never use it."""
    n = len(s.split())
    if LECTURER_NOTE_RE.match(s) or not 6 <= n <= 40:
        return -1.0
    words = set(tokens(s))
    title_words = set(tokens(title))
    score = 1.0
    if 9 <= n <= 28:
        score += 1.0
    if DEFN_RE.match(s):
        score += 1.5  # definitions make the best summary lines
    if title_words & words:
        score += 1.2  # on-topic for its slide
    if re.search(r"->|=|\+|\d+\s*%", s):
        score -= 2.5  # equations read badly as summary bullets
    if not s[:1].isupper():
        score -= 0.8  # fragments
    # reward words that matter across the deck, but only a little (avoid one-topic bias)
    return score + 0.15 * min(6, sum(1 for t in words if deck_freq[t] >= 2))


def _ranked_slides(chunks: list[dict]) -> list[dict]:
    """Each slide with its candidate sentences, best first."""
    deck_freq: Counter = Counter()
    for ch in chunks:
        deck_freq.update(tokens(ch["text"]))
    slides = []
    for ch in chunks:
        title, body = _split_title(ch)
        cands = [(score, sent) for src, weight in ((body, 1.0), (ch.get("notes") or "", 0.6))
                 for sent in sentences(src)
                 if (score := _sentence_score(sent, title, deck_freq) * weight) > 0]
        cands.sort(key=lambda c: -c[0])
        if cands:
            slides.append({"ref": ch["slide_or_page"], "title": title, "cands": cands,
                           "weight": cands[0][0] + 0.02 * len(cands)})
    return slides


def _word_stems(text: str) -> set[str]:
    return {t.rstrip("s") for t in tokens(text)}


def _bullet(title: str, sent: str, ref: str) -> str:
    sent = sent.rstrip(" .") + "."
    if title and not _word_stems(title) <= _word_stems(sent):
        return f"• {title.rstrip('?')} — {sent} [{ref}]"
    return f"• {sent} [{ref}]"


def extractive_summary(chunks: list[dict], bullets: int = 5, variant: int = 0, detailed: bool = False) -> str:
    """AI-free summary (fallback for SUM-01). It covers the whole lecture: the deck is split into
    `bullets` consecutive sections and each contributes its clearest sentence, prefixed with its slide
    title. `variant` picks the next-best sentences so Regenerate gives a different version (SUM-07).
    Every bullet ends with its source (SUM-08)."""
    title_slide = chunks[0] if chunks else None
    chunks = content_chunks(chunks)
    slides = _ranked_slides(chunks)
    if not slides:
        lines = [(ch["text"].split("\n")[0], ch["slide_or_page"]) for ch in chunks if ch["text"]]
        return "\n".join(f"• {t} [{ref}]" for t, ref in lines[:bullets])
    # a short opening title slide ("Photosynthesis — how plants turn light into food") isn't content
    if (len(slides) > 3 and title_slide and slides[0]["ref"] == title_slide["slide_or_page"]
            and len(title_slide["text"].split()) <= 15):
        slides = slides[1:]

    if detailed:  # every slide, under its title, up to two points
        out = []
        for sl in slides:
            out.append(f"{sl['title'] or sl['ref']}:")
            k = len(sl["cands"])
            out += [f"• {sl['cands'][(j + variant) % k][1].rstrip(' .')}. [{sl['ref']}]" for j in range(min(2, k))]
        return "\n".join(out)

    n = min(bullets, len(slides))
    sections = [slides[g * len(slides) // n:(g + 1) * len(slides) // n] for g in range(n)]
    out, used = [], []
    for section in sections:
        options = sorted(((sl, c) for sl in section for c in sl["cands"]),
                         key=lambda o: -(o[1][0] + 0.3 * o[0]["weight"]))
        options = [o for o in options if not any(is_near_duplicate(o[1][1], u, 0.7) for u in used)]
        if options:
            sl, (_, sent) = options[variant % min(3, len(options))]
            used.append(sent)
            out.append(_bullet(sl["title"], sent, sl["ref"]))
    return "\n".join(out)


def part_summary(text: str, max_words: int = 35) -> str:
    """One slide's summary: its first sentence, cut to max_words."""
    ss = sentences(text)
    if not ss:
        return " ".join(text.split()[:max_words])
    words = ss[0].split()
    return ss[0] if len(words) <= max_words else " ".join(words[:max_words]) + "…"


# ------------------------------------------------------------- questions
def _distractor_pool(terms: list[dict], chunks: list[dict]) -> list[str]:
    """Wrong answers come from the lecture's other key terms, padded with frequent words."""
    names = [t["term"] for t in terms]
    if len(names) < 4:
        freq: Counter = Counter()
        for ch in chunks:
            freq.update(tokens(ch["text"]))
        for w, _ in freq.most_common(40):
            if w not in {x.lower() for x in names}:
                names.append(w.capitalize())
            if len(names) >= 8:
                break
    return names


def _mcq(stem: str, answer: str, distractors: list[str], rng: random.Random, **fields) -> dict:
    opts = rng.sample(distractors, 3) + [answer]
    rng.shuffle(opts)
    return {"stem": stem, "options": opts, "correct_index": opts.index(answer), "generator": "fallback", **fields}


def _definition_questions(terms: list[dict], names: list[str], rng: random.Random) -> list[dict]:
    """"Which term best fits this description?" — only for terms the lecture really defines."""
    out = []
    for t in terms:
        if t.get("kind", "definition") != "definition" or len(t["definition"].split()) < 6:
            continue
        term, d = t["term"], t["definition"]
        blanked = re.sub(term_re(term), "_____", d, flags=re.I)
        wrong = [x for x in names if x.lower() != term.lower() and x.lower() not in term.lower()
                 and term.lower() not in x.lower() and not re.search(term_re(x), blanked, re.I)]
        if len(wrong) >= 3:
            out.append(_mcq(f"Which term best fits this description? “{blanked}”", term, wrong, rng,
                            explanation=f"{term}: {d}", source_ref=t.get("source_ref", ""), difficulty="easy"))
    return out


def _cloze_questions(chunks: list[dict], terms: list[dict], names: list[str], rng: random.Random) -> list[dict]:
    """"Fill in the blank" questions: a key term blanked out of a complete sentence."""
    out = []
    for ch in chunks:
        for s in sentences(chunk_text(ch, "\n")):
            if not 8 <= len(s.split()) <= 40 or not s[:1].isupper() or not s.rstrip().endswith((".", "!", "?")):
                continue  # complete sentences only, not slide fragments
            if len(re.findall(r"[=∈δ∪∩→{}()\[\]]", s)) > 2:
                continue  # formulas don't make fair questions
            for t in terms:
                if not re.search(term_re(t["term"]), s, re.I) or s == t.get("sentence"):
                    continue
                wrong = [x for x in names if x.lower() != t["term"].lower() and x.lower() not in s.lower()]
                if len(wrong) < 3:
                    continue
                blanked = re.sub(term_re(t["term"]), "_____", s, count=1, flags=re.I)
                out.append(_mcq(f"Fill in the blank: {blanked}", t["term"], wrong, rng,
                                explanation=f"The original line on {ch['slide_or_page']} reads: “{s}”",
                                source_ref=ch["slide_or_page"], difficulty="medium"))
                break
    return out


def fallback_questions(chunks: list[dict], n: int = 10, seed: Optional[int] = None,
                       existing_stems: list[str] = ()) -> list[dict]:
    """No-AI question generator (QGN-07): definition questions and fill-in-the-blank questions,
    with the lecture's other key terms as the wrong answers."""
    rng = random.Random(seed)
    chunks = [c for c in clean_for_model(chunks) if not is_admin(chunk_text(c))]  # never quiz on course admin
    if not chunks:
        return []
    terms = [dict(t, term=capitalise(t["term"])) for t in extract_key_terms(chunks, limit=18) if clean_term(t["term"])]
    names = _distractor_pool(terms, chunks)
    if len(names) < 4:
        return []
    out = _definition_questions(terms, names, rng) + _cloze_questions(chunks, terms, names, rng)
    rng.shuffle(out)
    valid = [dict(v, generator="fallback") for v in map(validate_question, out) if v]
    return dedupe(valid, list(existing_stems))[:n]
