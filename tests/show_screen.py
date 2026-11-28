"""Open the app on a given screen (for screenshots during development).
Usage: python tests/show_screen.py quiz|shop|nearby|stats|settings|deck:<Tab>|quizq|end|wilt|dark"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from www.ui.app import App  # noqa: E402

target = sys.argv[1] if len(sys.argv) > 1 else "tree"
app = App()
app.geometry("1240x800+60+40")


def go():
    if target.startswith("deck"):
        tab = target.split(":")[1] if ":" in target else "Summary"
        lib = app.screen("library")
        app.show("library")
        lib.open_deck(app.core.repo.list_decks()[-1]["id"], tab)
    elif target in ("quizq", "fb"):
        q = app.screen("quiz")
        app.show("quiz")
        q.start_for_deck(max(app.core.repo.list_decks(), key=lambda d: d["question_count"])["id"])
        if target == "fb":
            s = q.session
            q.answer((s.current.correct_display + 1) % 4)
    elif target == "wilt":
        app.core.economy.fast_forward(2.5)
        app.show("tree")
        app.screens["tree"].refresh()
    else:
        app.show(target)


app.after(600, go)
app.mainloop()
