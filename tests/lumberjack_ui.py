"""Plays the lumberjack easter egg in the real window: a whole quiz answered wrong.
Run:  WWW_DATA_DIR=/tmp/www-lumberjack python tests/lumberjack_ui.py [slow-down factor] [seconds to stay open]
A slow-down factor (e.g. 4) stretches the animation so it can be watched or screenshotted."""
from __future__ import annotations

import sys
import time
import tkinter
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

errors: list[str] = []
tkinter.Tk.report_callback_exception = lambda self, e, v, tb: errors.append(
    "".join(traceback.format_exception(e, v, tb)))

from www.ui import lumberjack  # noqa: E402
from www.ui.app import App  # noqa: E402


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def main():
    from fixtures import make_pptx
    slow = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
    if slow != 1.0:
        tick = lumberjack.ChopDown._tick

        def slow_tick(self):
            after = self.c.after
            self.c.after = lambda ms, fn: after(int(ms * slow), fn)
            try:
                tick(self)
            finally:
                del self.c.after
        lumberjack.ChopDown._tick = slow_tick
    app = App()
    app.geometry("1240x800+60+40")
    pump(app, 0.8)
    if hasattr(app, "onboarding"):
        app.onboarding.tree_name.insert(0, "Oakley")
        app.onboarding.display.insert(0, "Sam")
        app.onboarding.plant()
    app.core.repo.set_setting("low_spec", "1")
    app.core.repo.set_setting("tips_dismissed", "1")
    for _ in range(3):
        app.core.economy.cheat_grow()
    res = app.core.importer.import_file(make_pptx(Path("/tmp") / "Lumberjack test.pptx", extra=str(time.time())))
    app.core.study.generate_questions(res.deck_id, 5)
    quiz = app.screen("quiz")
    app.show("quiz")
    pump(app, 0.5)
    quiz.start_for_deck(res.deck_id)
    pump(app, 0.3)
    while quiz.session is not None:
        quiz.answer((quiz.session.current.correct_display + 1) % 4)
        pump(app, 0.15)
        quiz.next()
        pump(app, 0.15)
    start = time.time()
    while quiz.tree.busy and time.time() - start < 30 * slow:
        pump(app, 0.05)
    chopped = not quiz.tree.busy and app.core.economy.state().stage_name == "Seed"
    pump(app, 1.0 + (float(sys.argv[2]) if len(sys.argv) > 2 else 0))
    app.on_close()
    if errors:
        print(f"{len(errors)} Tk error(s):")
        print(errors[0])
        sys.exit(1)
    assert chopped, "the tree should have been chopped back to a seed"
    print(f"Lumberjack test passed in {time.time() - start:.1f}s — no Tk errors")


if __name__ == "__main__":
    main()
