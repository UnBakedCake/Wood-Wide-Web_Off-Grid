"""Opens every kind of dialog in the real window, answers it, and reports any Tk errors.
Run:  WWW_DATA_DIR=/tmp/www-dialogs python tests/dialogs_ui.py"""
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
answered: list[str] = []  # titles of the dialogs the test answered, in order
tkinter.Tk.report_callback_exception = lambda self, e, v, tb: errors.append(
    "".join(traceback.format_exception(e, v, tb)))

from www.ui import widgets  # noqa: E402
from www.ui.app import App  # noqa: E402


def answer_next_dialog(app, how, delay=400, title=None):
    """Find the open Dialog (the one called `title`, if given) and press its button / type into it.
    With a title, a step whose dialog never appears can't answer a later step's dialog instead."""
    def go():
        dlgs, stack = [], [app]
        while stack:  # dialogs may belong to a screen, not the main window
            w = stack.pop()
            stack.extend(w.winfo_children())
            if isinstance(w, widgets.Dialog) and w.winfo_exists() and title in (None, w.title()):
                dlgs.append(w)
        if not dlgs:
            app.after(100, go)
            return
        d = dlgs[-1]
        d.focus_force()          # triggers CTkToplevel's <FocusIn> → lift(), the call that used to crash
        d.update()
        answered.append(d.title())
        how(d)
    app.after(delay, go)


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def main():
    from fixtures import make_pptx
    app = App()
    app.geometry("1240x800+60+40")
    pump(app, 0.8)
    if hasattr(app, "onboarding"):
        app.onboarding.tree_name.insert(0, "Oakley")
        app.onboarding.display.insert(0, "Sam")
        app.onboarding.plant()
    app.core.repo.set_setting("low_spec", "1")  # offline generator: this test is about dialogs, not the AI
    results = {}

    answer_next_dialog(app, lambda d: d.close(True))
    results["confirm"] = widgets.confirm(app, "Delete deck?", "Test message", ok="Delete", danger=True)

    def type_and_save(d):
        entry = next(w for w in d.body.winfo_children() if isinstance(w, widgets.ctk.CTkEntry))
        entry.delete(0, "end")
        entry.insert(0, "Renamed deck")
        d.close(entry.get())
    answer_next_dialog(app, type_and_save)
    results["ask_text"] = widgets.ask_text(app, "Rename deck", "New title:", "Old title")

    answer_next_dialog(app, lambda d: d.close(True))
    widgets.info(app, "Info", "Just checking.")
    results["info"] = True

    # real library actions that use dialogs: rename, re-tag, delete
    tmp = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp")
    pptx = make_pptx(tmp / "Dialogs test.pptx")
    lib = app.screen("library")
    app.show("library")
    res = app.core.importer.import_file(pptx)
    lib.close_deck()
    deck = app.core.repo.get_deck(res.deck_id)
    deck["question_count"] = 0
    answer_next_dialog(app, type_and_save)
    lib.rename(deck)
    results["rename_applied"] = app.core.repo.get_deck(res.deck_id)["title"] == "Renamed deck"
    answer_next_dialog(app, lambda d: d.close(True))
    lib.delete({**deck, "title": "Renamed deck"})
    results["delete_applied"] = app.core.repo.get_deck(res.deck_id) is None

    # incoming study pack dialog (with the sender's tree drawn inside)
    from www.ui.screens.nearby import accept_pack_dialog
    res2 = app.core.importer.import_file(make_pptx(tmp / "Pack source.pptx"))
    app.core.study.generate_questions(res2.deck_id, 5)
    pack = app.core.packs.build(res2.deck_id)
    answer_next_dialog(app, lambda d: d.close(False))
    accept_pack_dialog(app, pack, app.core.packs.describe(pack), "Test sender")
    results["pack_dialog"] = True

    # Quiz on a deck with no questions: you're asked to generate them, then the quiz starts
    res3 = app.core.importer.import_file(make_pptx(tmp / "No questions yet.pptx", extra="Stomata"))
    assert res3.status == "created", "the quiz-prompt deck must be new, with no questions"
    quiz = app.screen("quiz")
    app.show("quiz")
    answer_next_dialog(app, lambda d: d.close(True), title="Generate questions first?")
    quiz.start_for_deck(res3.deck_id)
    for _ in range(500):
        if quiz.session is not None:
            break
        pump(app, 0.02)
    results["quiz_prompt"] = "Generate questions first?" in answered and quiz.session is not None and len(app.core.repo.list_questions(res3.deck_id)) > 0
    quiz.end() if quiz.session else None
    app.show("tree")

    # Escape closes a dialog
    answer_next_dialog(app, lambda d: d.event_generate("<Escape>"), title="Escape test")
    results["escape"] = widgets.confirm(app, "Escape test", "Press Escape") is False

    pump(app, 0.5)
    app.on_close()
    print(results)
    if errors:
        print(f"{len(errors)} Tk error(s):")
        print(errors[0])
        sys.exit(1)
    assert results == {"confirm": True, "ask_text": "Renamed deck", "info": True, "rename_applied": True,
                       "delete_applied": True, "pack_dialog": True, "quiz_prompt": True, "escape": True}, results
    print("Dialog test passed — no Tk errors")


if __name__ == "__main__":
    main()
