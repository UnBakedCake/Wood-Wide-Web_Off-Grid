"""Fills in the Create a quiz editor in the real window, saves it and checks the deck.
Run:  WWW_DATA_DIR=/tmp/www-builder python tests/builder_ui.py [seconds to stay open]"""
from __future__ import annotations

import sys
import time
import tkinter
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

errors: list[str] = []
tkinter.Tk.report_callback_exception = lambda self, e, v, tb: errors.append(
    "".join(traceback.format_exception(e, v, tb)))

from www.ui.app import App  # noqa: E402

QUESTIONS = [
    {"stem": f"Test question {n}: which option is the correct one?",
     "options": [f"Correct answer (Q{n})" if i == right else f"Incorrect answer {i + 1 - (i > right)} (Q{n})"
                 for i in range(4)],
     "correct_index": right, "explanation": ""}
    for n, right in enumerate([0, 2, 1], start=1)]


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def main():
    hold = float(sys.argv[1]) if len(sys.argv) > 1 else 0
    app = App()
    app.geometry("1240x800+60+40")
    pump(app, 0.8)
    if hasattr(app, "onboarding"):
        app.onboarding.tree_name.insert(0, "Oakley")
        app.onboarding.display.insert(0, "Sam")
        app.onboarding.plant()
    app.core.repo.set_setting("tips_dismissed", "1")
    lib = app.screen("library")
    app.show("library")
    lib.create_quiz()
    b = lib.deck_view
    pump(app, 0.3)
    assert b.save() is None  # nothing filled in yet: refused with a message, not saved
    b.title.insert(0, "Builder test")
    b.subject.insert(0, "Testing")
    for i, q in enumerate(QUESTIONS):
        card = b.cards[0] if i == 0 else b.add_question()
        card.stem.insert(0, q["stem"])
        for e, text in zip(card.options, q["options"]):
            e.insert(0, text)
        pump(app, 0.1)
        card.correct.set(q["correct_index"])
        card._marked()
    b.add_question()  # a blank card left at the end is ignored
    pump(app, 0.5)
    marks = [m.cget("text").strip() for m in b.cards[1].marks]  # the ✔ and ✘ become icons
    assert marks == ["Wrong", "Wrong", "Right answer", "Wrong"], marks
    pump(app, hold)
    deck_id = b.save()
    pump(app, 0.5)
    saved = app.core.repo.list_questions(deck_id)
    assert [(q["stem"], q["options"], q["correct_index"]) for q in saved] == \
           [(q["stem"], q["options"], q["correct_index"]) for q in QUESTIONS]
    pump(app, hold)
    app.on_close()
    if errors:
        print(f"{len(errors)} Tk error(s):")
        print(errors[0])
        sys.exit(1)
    print("Builder test passed — no Tk errors")


if __name__ == "__main__":
    main()
