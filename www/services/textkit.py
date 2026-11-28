"""Small text helpers shared by the rest of the services: words, sentences, terms, duplicates."""
from __future__ import annotations

import difflib
import re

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
ARTICLES = {"the", "a", "an", "this", "these", "those", "our", "its", "their"}

SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9“\"(])|\n+")
BULLET_RE = re.compile(r"^\s*(?:[•●▪◦‣∙*–-]|\d+[.)])\s+")
# "X is a ...", "X refers to the ..." — the sentences that make the best summary lines and questions
DEFN_RE = re.compile(r"^(?:an?\s+|the\s+)?[\w\-]+(?:\s+[\w\-]+){0,4}\s+(?:is|are|refers to|means|describes)\s+"
                     r"(?:an?|the|when|how|where|small|large|a\s+series)\b", re.I)
# Instructions to the lecturer in speaker notes ("Stress that…") are not content
LECTURER_NOTE_RE = re.compile(r"^(?:stress|mention|draw|remember|note|explain|ask|show|point out|emphasi[sz]e|"
                              r"remind|recap|pause|demo|click|go back|today we|we will|next week)\b", re.I)
ADMIN_RE = re.compile(r"\b(tutorials?|lectures?|office hours?|assessment|deadline|weeks? \d|\d\s*(?:am|pm)|"
                      r"led by|module leader|timetable|final exam|coursework|wooclap|blackboard|moodle|enter code|"
                      r"participation)\b", re.I)


def chunk_text(ch: dict, sep: str = " ") -> str:
    """A slide/page's text with its speaker notes."""
    return ch["text"] + sep + (ch.get("notes") or "")


def capitalise(s: str) -> str:
    return s[:1].upper() + s[1:]


def is_admin(text: str) -> bool:
    """A page about the course (times, people, assessment) rather than the subject."""
    return len(ADMIN_RE.findall(text)) >= 2


def tokens(text: str) -> list[str]:
    """Lower-case content words (no stopwords, nothing shorter than 3 letters)."""
    return [w for w in re.findall(r"[a-z][a-z\-']+", text.lower()) if w not in STOPWORDS and len(w) > 2]


def join_wrapped_lines(text: str) -> str:
    """PDFs and slide exports break sentences across lines. Re-join a line with the next one when it
    doesn't end a sentence and the next line carries on (lowercase start, not a new bullet)."""
    out: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        carries_on = (out and out[-1] and not out[-1].endswith((".", "!", "?", ":", ";"))
                      and not BULLET_RE.match(line) and line[:1].islower())
        if carries_on:
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out)


def sentences(text: str) -> list[str]:
    """Content sentences of at least four words, without notes to the lecturer."""
    out = []
    for s in SENT_RE.split(join_wrapped_lines(text)):
        s = re.sub(r"\s+", " ", s).strip(" •-–*\t")
        if len(s.split()) >= 4 and not LECTURER_NOTE_RE.match(s):
            out.append(s)
    return out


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
    """Regex for a term as a whole word."""
    return rf"(?<![\w-]){re.escape(term)}(?![\w-])"


def is_near_duplicate(a: str, b: str, threshold: float = 0.82) -> bool:
    na, nb = " ".join(tokens(a)), " ".join(tokens(b))
    if not na or not nb:
        return a.strip().lower() == b.strip().lower()
    if na == nb:
        return True
    sa, sb = set(na.split()), set(nb.split())
    jaccard = len(sa & sb) / max(1, len(sa | sb))
    return jaccard >= 0.8 or difflib.SequenceMatcher(None, na, nb).ratio() >= threshold
