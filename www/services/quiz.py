"""Quiz engine with Leitner spaced repetition (QZ-*). No AI is used at quiz time (NFR-09)."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Optional

from .. import config
from ..storage import Repository
from ..workers import FriendlyError
from . import economy as eco

# Leitner boxes 1-5: wrong answers go back to box 1 and return soon; right answers move up
# a box and come back later (QZ-07).
BOX_INTERVALS = {1: 10 * 60, 2: 1 * 86400, 3: 3 * 86400, 4: 7 * 86400, 5: 16 * 86400}
MAX_BOX = 5


CHOP_MIN = 3  # questions a quiz needs before getting them all wrong chops the tree down

def next_box(box: int, correct: bool) -> int:
    return min(MAX_BOX, box + 1) if correct else 1


@dataclass
class Presented:
    question: dict
    order: list[int]  # order[display_index] = original option index
    shown_at: float

    @property
    def options(self) -> list[str]:
        return [self.question["options"][i] for i in self.order]

    @property
    def correct_display(self) -> int:
        return self.order.index(self.question["correct_index"])


@dataclass
class AnswerResult:
    correct: bool
    chosen_display: int
    correct_display: int
    correct_text: str
    explanation: str
    source_ref: str
    acorns: int
    growth: int
    streak: int
    streak_bonus: bool


@dataclass
class QuizSummary:
    total: int
    correct: int
    acorns: int
    growth: int
    stage_before: str
    stage_after: str
    wrong: list[dict]
    water_added: float
    completed: bool = False  # every question in the quiz was answered

    @property
    def all_wrong(self) -> bool:
        """A whole quiz of at least CHOP_MIN questions with not one right: the lumberjack easter egg."""
        return self.completed and self.total >= CHOP_MIN and self.correct == 0


@dataclass
class QuizSession:
    repo: Repository
    questions: list[dict]
    title: str
    mode: str
    rng: random.Random = field(default_factory=random.Random)
    index: int = 0
    current: Optional[Presented] = None
    answered: bool = False
    correct_count: int = 0
    acorns: int = 0
    growth: int = 0
    streak: int = 0
    wrong: list[dict] = field(default_factory=list)
    stage_before: str = ""
    finished: bool = False
    subjects: dict[int, str] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.questions)

    def present(self) -> Presented:
        """Show the current question with options shuffled every time (QZ-02)."""
        q = self.questions[self.index]
        order = list(range(4))
        self.rng.shuffle(order)
        self.current = Presented(q, order, time.monotonic())
        self.answered = False
        return self.current

    def answer(self, display_index: int) -> AnswerResult:
        if self.current is None or self.answered:
            raise FriendlyError("Pick the next question first.")
        p = self.current
        q = p.question
        original = p.order[display_index]
        correct = original == q["correct_index"]
        elapsed_ms = int((time.monotonic() - p.shown_at) * 1000)
        entries: list[tuple[int, str]] = []
        growth = 0
        bonus = False
        if correct:
            self.correct_count += 1
            self.streak += 1
            entries.append((eco.ACORN_PER_CORRECT, "Correct answer"))
            growth = eco.GROWTH_PER_CORRECT
            if self.streak % eco.STREAK_LEN == 0:
                entries.append((eco.ACORN_STREAK_BONUS, f"Streak of {self.streak}"))
                bonus = True
        else:
            self.streak = 0
            self.wrong.append({"stem": q["stem"], "your_answer": q["options"][original],
                               "correct_answer": q["options"][q["correct_index"]],
                               "explanation": q["explanation"], "source_ref": q["source_ref"]})
        box = next_box(q.get("leitner_box", 1), correct)
        due = self.repo.now() + BOX_INTERVALS[box]
        acorns = sum(d for d, _ in entries)
        self.repo.record_answer(  # QZ-10, one transaction (NFR-12)
            q["id"], q["deck_id"], original, correct, elapsed_ms, box, due, entries, growth,
            self.subjects.get(q["deck_id"], "General"), config.WATER_PER_ANSWER if correct else 0.0)
        q["leitner_box"] = box
        self.acorns += acorns
        self.growth += growth
        self.answered = True
        return AnswerResult(correct, display_index, p.correct_display, q["options"][q["correct_index"]],
                            q["explanation"], q["source_ref"], acorns, growth, self.streak, bonus)

    def has_next(self) -> bool:
        return self.index + 1 < self.total

    def next(self) -> Optional[Presented]:
        if not self.answered:
            return self.current
        if not self.has_next():
            return None
        self.index += 1
        return self.present()

    def finish(self) -> QuizSummary:
        """End-of-quiz rewards (ECO-02, HLT-03) and summary (QZ-06)."""
        if not self.finished:
            entries = []
            answered_any = self.index > 0 or self.answered
            if answered_any and self.index + 1 >= self.total and self.answered:
                entries.append((eco.ACORN_QUIZ_BONUS, "Finished a quiz"))
            water = config.WATER_PER_QUIZ if answered_any else 0.0
            self.repo.finish_quiz(entries, water)
            self.acorns += sum(d for d, _ in entries)
            self.finished = True
            self._water = water
        t = self.repo.get_tree()
        return QuizSummary(
            total=self.index + (1 if self.answered else 0), correct=self.correct_count, acorns=self.acorns,
            growth=self.growth, stage_before=self.stage_before, stage_after=eco.stage_name(t["growth_points"]),
            wrong=self.wrong, water_added=getattr(self, "_water", 0.0),
            completed=self.answered and self.index + 1 >= self.total)


class QuizService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def _order(self, qs: list[dict], rng: random.Random) -> list[dict]:
        """Due questions first (lowest box first), then the rest; shuffled within groups."""
        now = self.repo.now()
        due = [q for q in qs if q["due_at"] <= now]
        later = [q for q in qs if q["due_at"] > now]
        rng.shuffle(due)
        rng.shuffle(later)
        due.sort(key=lambda q: q["leitner_box"])
        later.sort(key=lambda q: q["due_at"])
        return due + later

    def start(self, mode: str = "deck", deck_id: Optional[int] = None, subject: Optional[str] = None,
              n: int = 10, seed: Optional[int] = None) -> QuizSession:
        """Modes: deck (QZ-01), review = previously wrong only (QZ-08), mixed = all decks or one
        subject (QZ-09)."""
        rng = random.Random(seed)
        if mode == "deck":
            if deck_id is None:
                raise FriendlyError("Pick a deck to quiz on.")
            qs = self.repo.questions_for_quiz([deck_id])
            title = self.repo.get_deck(deck_id)["title"]
        elif mode == "review":
            ids = self.repo.mistake_question_ids([deck_id] if deck_id else None)
            qs = [q for q in self.repo.questions_for_quiz([deck_id] if deck_id else None) if q["id"] in ids]
            title = "Review mistakes"
            if not qs:
                raise FriendlyError("No mistakes to review — nice work! Answer some questions first.")
        elif mode == "mixed":
            qs = self.repo.questions_for_quiz(None, subject or None)
            title = f"Mixed: {subject}" if subject else "Mixed: all decks"
        else:
            raise FriendlyError("Unknown quiz mode.")
        if not qs:
            raise FriendlyError("There are no questions here yet. Generate some from the Library first.")
        ordered = self._order(qs, rng)[: max(1, n)]
        subjects = {d["id"]: d["subject"] for d in self.repo.list_decks()}
        t = self.repo.get_tree()
        s = QuizSession(self.repo, ordered, title, mode, rng=rng, subjects=subjects,
                        stage_before=eco.stage_name(t["growth_points"]) if t else "Seed")
        s.present()
        return s
