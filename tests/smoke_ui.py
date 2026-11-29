"""Drives the real window through the demo story and reports any UI errors.
Run:  WWW_DATA_DIR=/tmp/www-smoke python tests/smoke_ui.py [screenshot_dir]"""
from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

errors: list[str] = []
shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def pump(app, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def wait_jobs(app, timeout=60):
    end = time.time() + timeout
    while app.jobs and time.time() < end:
        pump(app, 0.1)
    pump(app, 0.3)


def snap(app, name):
    if not shots:
        return
    shots.mkdir(parents=True, exist_ok=True)
    import subprocess
    pump(app, 0.4)
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    if sys.platform == "darwin":
        subprocess.run(["screencapture", "-x", "-R", f"{x},{y},{w},{h}", str(shots / f"{name}.png")], check=False)
    else:  # Windows / Linux: Pillow can grab the screen
        from PIL import ImageGrab
        ImageGrab.grab((x, y, x + w, y + h)).save(shots / f"{name}.png")


def main():
    import tkinter
    from fixtures import make_pdf, make_pptx
    from www.ui.app import App

    def report(self, exc, val, tb):
        errors.append("".join(traceback.format_exception(exc, val, tb)))
    tkinter.Tk.report_callback_exception = report

    app = App()
    app.geometry("1240x800+40+40")
    app.lift()
    app.attributes("-topmost", True)
    pump(app, 1.0)
    if hasattr(app, "onboarding"):
        snap(app, "00_onboarding")
        app.onboarding.tree_name.insert(0, "Oakley")
        app.onboarding.display.insert(0, "Sam")
        app.onboarding.plant()
        pump(app, 0.5)
    snap(app, "01_home")
    tmp = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp")
    pptx = make_pptx(tmp / "Photosynthesis.pptx")
    pdf = make_pdf(tmp / "Chloroplasts.pdf")
    lib = app.screen("library")
    app.show("library")
    lib.import_paths([str(pptx), str(pdf)])
    wait_jobs(app)
    snap(app, "02_deck")
    dv = lib.deck_view
    assert dv is not None, "deck view did not open"
    dv.generate_summary(False)
    wait_jobs(app)
    snap(app, "03_summary")
    dv.select("Slides")
    pump(app)
    dv.goto_slide("Slide 3")
    pump(app)
    snap(app, "04_slides")
    dv.select("Key terms")
    dv.gen_terms(False)
    wait_jobs(app)
    dv.select("Questions")
    dv.gen_questions()
    wait_jobs(app)
    snap(app, "05_questions")
    dv.select("Share")
    pump(app)
    dv._quiz()
    pump(app, 0.5)
    quiz = app.screens["quiz"]
    assert quiz.session is not None, "quiz did not start"
    snap(app, "06_quiz")
    first = True
    while quiz.session is not None:
        s = quiz.session
        pick = s.current.correct_display if not first else (s.current.correct_display + 1) % 4
        first = False
        quiz.answer(pick)
        pump(app, 0.7)
        if s.index == 1:
            snap(app, "07_feedback")
        quiz.next()
        pump(app, 0.2)
    pump(app, 1.0)
    snap(app, "08_end")
    app.show("shop")
    pump(app)
    app.core.repo.finish_quiz([(60, "smoke test")], 0)
    shop = app.screens["shop"]
    for item in ("water_can", "hat", "birdhouse", "mushrooms"):
        shop.buy({"id": item, "slot": "consumable" if item.startswith("water") else "branch"})
        pump(app, 0.2)
    snap(app, "09_shop")
    app.show("tree")
    home = app.screens["tree"]
    home.ff(3)
    pump(app, 1.0)
    snap(app, "10_wilting")
    home.reset_clock()
    for key in ("nearby", "stats", "settings"):
        app.show(key)
        pump(app, 0.6)
        snap(app, f"11_{key}")
    ms = app.screens["tree"].tree.last_ms
    print(f"tree render: {ms:.1f} ms")
    app.on_close()
    if errors:
        print(f"{len(errors)} UI error(s):")
        for e in errors:
            print(e)
        sys.exit(1)
    print("UI smoke test passed")


if __name__ == "__main__":
    main()
