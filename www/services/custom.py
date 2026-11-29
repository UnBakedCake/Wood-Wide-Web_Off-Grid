"""Quizzes you write yourself: your own questions, four options each, one of them right.

A home-made quiz is saved as an ordinary deck (source type "custom"), so it shows in the Library,
quizzes, shares and backs up like any imported lecture. Each question also becomes one page of the
deck's text ("Question 3"), which is what the quiz's "view source" link and the Slides tab show."""
from __future__ import annotations

from ..storage.repository import ChunkIn, Repository
from ..workers import FriendlyError

OPTIONS = 4  # every question in the app has exactly four options
# Same limits as study packs check on arrival (questions.validate_question), so a home-made quiz can
# always be shared: a longer or shorter question would make the whole pack be rejected.
MAX_LEN = {"title": 120, "subject": 60, "stem": 400, "option": 200, "explanation": 500}
MIN_STEM = 3


def _text(value, field: str) -> str:
    text = " ".join(str(value or "").split())
    return text[:MAX_LEN[field]]


def clean_question(q: dict, number: int) -> dict:
    """A tidied copy of one question, or FriendlyError saying what to fix in plain words."""
    where = f"Question {number}"
    stem = _text(q.get("stem"), "stem")
    if not stem:
        raise FriendlyError(f"{where} needs some question text.")
    if len(stem) < MIN_STEM:
        raise FriendlyError(f"{where} is too short. Write a few more words, e.g. “What is 2 + 2?”")
    options = [_text(o, "option") for o in (q.get("options") or [])]
    options += [""] * (OPTIONS - len(options))
    if len(options) != OPTIONS or not all(options):
        raise FriendlyError(f"{where} needs all {OPTIONS} answer options filled in.")
    if len({o.lower() for o in options}) != OPTIONS:
        raise FriendlyError(f"{where} has two options that are the same. Make each one different.")
    correct = q.get("correct_index")
    if not isinstance(correct, int) or not 0 <= correct < OPTIONS:
        raise FriendlyError(f"{where}: choose which option is the right answer.")
    explanation = _text(q.get("explanation"), "explanation") or f"The answer is {options[correct]}."
    return {"stem": stem, "options": options, "correct_index": correct, "explanation": explanation,
            "source_ref": where, "difficulty": "medium", "generator": "custom"}


class CustomQuizzes:
    def __init__(self, repo: Repository):
        self.repo = repo

    def create(self, title: str, questions: list[dict], subject: str = "") -> int:
        """Check every question, then save the quiz as a new deck. Returns its deck id."""
        title = _text(title, "title")
        if not title:
            raise FriendlyError("Give your quiz a title.")
        if not questions:
            raise FriendlyError("Add at least one question.")
        cleaned = [clean_question(q, i + 1) for i, q in enumerate(questions)]
        pages = [ChunkIn(q["source_ref"], f"{q['stem']}\nAnswer: {q['options'][q['correct_index']]}. "
                                          f"{q['explanation']}") for q in cleaned]
        deck_id = self.repo.create_deck(title, _text(subject, "subject") or "General", None, "custom",
                                        "Written in Wood Wild Web", pages)
        self.repo.add_questions(deck_id, cleaned, generator="custom")
        return deck_id
