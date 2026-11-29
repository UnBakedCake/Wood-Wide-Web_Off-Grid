"""Create a quiz yourself: write your own questions, four options each, and tick the right one.
Opened from the Library; saving makes an ordinary deck you can quiz, share and back up."""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk

from ...services.custom import OPTIONS
from ...workers import FriendlyError
from .. import theme as T
from ..widgets import Btn, Label, confirm, keyboardify, tip

KEYS = "ABCD"


def _entry(master, placeholder: str, width: int = 0) -> ctk.CTkEntry:
    e = ctk.CTkEntry(master, font=T.font("body"), placeholder_text=placeholder, height=max(32, T.px(34)),
                     fg_color=T.SURFACE, border_color=T.BORDER, text_color=T.TEXT)
    if width:
        e.configure(width=width)
    return e


class QuestionCard(ctk.CTkFrame):
    """One question: its text, four options with a "right answer" choice, and an optional explanation."""

    def __init__(self, master, on_remove):
        super().__init__(master, fg_color=T.SURFACE, corner_radius=14, border_width=1, border_color=T.BORDER)
        self.grid_columnconfigure(1, weight=1)
        self.title = Label(self, "", "h3")
        self.title.grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(12, 4))
        self.remove_b = Btn(self, "🗑 Remove", lambda: on_remove(self), "ghost", width=100)
        self.remove_b.grid(row=0, column=2, sticky="e", padx=12, pady=(12, 4))
        self.stem = _entry(self, "Type the question, e.g. What gas do plants take in for photosynthesis?")
        self.stem.grid(row=1, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 8))
        self.correct = tk.IntVar(value=-1)
        self.options: list[ctk.CTkEntry] = []
        self.marks: list[ctk.CTkLabel] = []
        for i in range(OPTIONS):
            rb = ctk.CTkRadioButton(self, text=KEYS[i], variable=self.correct, value=i, command=self._marked,
                                    font=T.font("body"), text_color=T.TEXT, fg_color=T.PRIMARY,
                                    hover_color=T.PRIMARY_HOVER, width=60)
            rb.grid(row=2 + i, column=0, sticky="w", padx=(16, 4), pady=3)
            tip(rb, "Choose this if it's the right answer.")
            e = _entry(self, f"Option {KEYS[i]}")
            e.grid(row=2 + i, column=1, sticky="ew", pady=3)
            mark = Label(self, "", "small", width=90)
            mark.grid(row=2 + i, column=2, sticky="w", padx=12)
            self.options.append(e)
            self.marks.append(mark)
        self.explanation = _entry(self, "Why is it right? (optional, shown after answering)")
        self.explanation.grid(row=2 + OPTIONS, column=0, columnspan=3, sticky="ew", padx=16, pady=(8, 14))
        self._marked()

    def _marked(self) -> None:
        """Show which option is right and which are wrong, beside each one."""
        right = self.correct.get()
        for i, mark in enumerate(self.marks):
            if right < 0:
                mark.configure(text="")
            elif i == right:
                mark.configure(text="✔ Right answer", text_color=T.CORRECT_FG)
            else:
                mark.configure(text="✘ Wrong", text_color=T.WRONG_FG)

    def number(self, n: int, can_remove: bool) -> None:
        self.title.configure(text=f"Question {n}")
        self.remove_b.configure(state="normal" if can_remove else "disabled")

    def fill(self, q: dict) -> None:
        self.stem.insert(0, q.get("stem", ""))
        for e, text in zip(self.options, q.get("options", [])):
            e.insert(0, text)
        self.correct.set(q.get("correct_index", -1))
        self.explanation.insert(0, q.get("explanation", ""))
        self._marked()

    def get(self) -> dict:
        return {"stem": self.stem.get(), "options": [e.get() for e in self.options],
                "correct_index": self.correct.get() if self.correct.get() >= 0 else None,
                "explanation": self.explanation.get()}

    def is_blank(self) -> bool:
        q = self.get()
        return not (q["stem"].strip() or any(o.strip() for o in q["options"]) or q["explanation"].strip())


class QuizBuilder(ctk.CTkFrame):
    def __init__(self, master, app, on_back, on_saved):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app, self.on_back, self.on_saved = app, on_back, on_saved

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(18, 4))
        Btn(head, "←  Library", self.back, "ghost", width=110).pack(side="left")
        Label(head, "Create your own quiz", "h1").pack(side="left", padx=14)
        Label(self, "Write your own questions. Each one has four options: choose the right answer with the "
                    "circle beside it.", "small", wrap=760).pack(anchor="w", padx=28)

        meta = ctk.CTkFrame(self, fg_color="transparent")
        meta.pack(fill="x", padx=24, pady=(10, 6))
        meta.grid_columnconfigure(1, weight=1)
        Label(meta, "Title", "body").grid(row=0, column=0, sticky="w", padx=(4, 10))
        self.title = _entry(meta, "e.g. Photosynthesis revision")
        self.title.grid(row=0, column=1, sticky="ew")
        Label(meta, "Subject", "body").grid(row=0, column=2, sticky="w", padx=(18, 10))
        self.subject = _entry(meta, "e.g. Biology", width=T.px(200))
        self.subject.grid(row=0, column=3, sticky="w")

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True, padx=14, pady=(4, 4))
        self.scroll.grid_columnconfigure(0, weight=1)
        self.cards: list[QuestionCard] = []

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=24, pady=(4, 16))
        Btn(foot, "➕ Add question", self.add_question, "secondary").pack(side="left")
        self.count_l = Label(foot, "", "small")
        self.count_l.pack(side="left", padx=12)
        Btn(foot, "▶ Save and start quiz", lambda: self.save(start=True)).pack(side="right")
        Btn(foot, "💾 Save quiz", self.save, "ghost").pack(side="right", padx=8)
        self.add_question()

    # ------------------------------------------------------------ questions
    def add_question(self, q: dict | None = None) -> QuestionCard:
        card = QuestionCard(self.scroll, self.remove_question)
        if q:
            card.fill(q)
        self.cards.append(card)
        self._relayout()
        keyboardify(card)
        if q is None:
            card.stem.focus_set()
            self.after(50, lambda: self.scroll._parent_canvas.yview_moveto(1.0))
        return card

    def remove_question(self, card: QuestionCard) -> None:
        if len(self.cards) <= 1:
            return
        if not card.is_blank() and not confirm(self, "Remove question?", "This question and its options will "
                                                                         "be removed.", ok="Remove", danger=True):
            return
        self.cards.remove(card)
        card.destroy()
        self._relayout()

    def _relayout(self) -> None:
        for i, card in enumerate(self.cards):
            card.grid(row=i, column=0, sticky="ew", padx=10, pady=6)
            card.number(i + 1, len(self.cards) > 1)
        n = len(self.cards)
        self.count_l.configure(text=f"{n} question{'s' if n != 1 else ''}")

    # ----------------------------------------------------------------- save
    def save(self, start: bool = False) -> int | None:
        questions = [c.get() for c in self.cards if not c.is_blank()]
        try:
            deck_id = self.app.core.custom.create(self.title.get(), questions, self.subject.get())
        except FriendlyError as exc:
            self.app.toast.show(str(exc), "error", 6000)
            return None
        self.app.toast.show(f"Saved “{self.title.get().strip()}” with {len(questions)} question"
                            f"{'s' if len(questions) != 1 else ''}.", "ok")
        self.on_saved(deck_id, start)
        return deck_id

    def back(self) -> None:
        unsaved = self.title.get().strip() or any(not c.is_blank() for c in self.cards)
        if unsaved and not confirm(self, "Leave without saving?", "Your questions haven't been saved yet.",
                                   ok="Leave", danger=True):
            return
        self.on_back()
