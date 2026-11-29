"""Exports a deck from the Library's Export button in the real window, as a file and as a tree picture.
Run:  WWW_DATA_DIR=/tmp/www-export python tests/export_ui.py [output folder] [seconds to stay open]"""
from __future__ import annotations

import sys
import tempfile
import time
import tkinter
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

errors: list[str] = []
tkinter.Tk.report_callback_exception = lambda self, e, v, tb: errors.append(
    "".join(traceback.format_exception(e, v, tb)))

import customtkinter as ctk  # noqa: E402

from www.ui import widgets  # noqa: E402
from www.ui.app import App  # noqa: E402


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def press_in_dialog(app, label, delay=500, hold=0.0):
    """Click the dialog button whose text contains label."""
    def go():
        dlgs, stack = [], [app]
        while stack:
            w = stack.pop()
            stack.extend(w.winfo_children())
            if isinstance(w, widgets.Dialog) and w.winfo_exists():
                dlgs.append(w)
        if not dlgs:
            app.after(100, go)
            return
        stack = [dlgs[-1]]
        while stack:
            w = stack.pop()
            stack.extend(w.winfo_children())
            if isinstance(w, ctk.CTkButton) and label in w.cget("text"):
                app.after(int(hold * 1000), w.invoke)
                return
        raise AssertionError(f"no {label!r} button")
    app.after(delay, go)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    hold = float(sys.argv[2]) if len(sys.argv) > 2 else 0
    app = App()
    app.geometry("1240x800+60+40")
    pump(app, 0.8)
    if hasattr(app, "onboarding"):
        app.onboarding.tree_name.insert(0, "Oakley")
        app.onboarding.display.insert(0, "Sam")
        app.onboarding.plant()
    app.core.repo.set_setting("tips_dismissed", "1")
    q = {"stem": "Which option is right?", "options": ["Right", "Wrong 1", "Wrong 2", "Wrong 3"], "correct_index": 0}
    deck_id = app.core.custom.create("Export test", [q], "Testing")
    lib = app.screen("library")
    app.show("library")
    pump(app, 0.5)
    deck = next(d for d in app.core.repo.list_decks() if d["id"] == deck_id)
    results = {}
    for kind, label in (("json", "file"), ("png", "tree picture")):
        target = out / ("Export test.www.json" if kind == "json" else "Export test.png")
        ctk.filedialog.asksaveasfilename = lambda **kw: str(target)  # stands in for the Save dialog
        press_in_dialog(app, label, hold=hold)
        lib.export(deck)
        for _ in range(300):
            if target.exists():
                break
            pump(app, 0.02)
        pump(app, 0.3)
        results[kind] = app.core.packs.load_file(target)["deck"]["title"] == "Export test"
    pump(app, hold)
    app.on_close()
    if errors:
        print(f"{len(errors)} Tk error(s):")
        print(errors[0])
        sys.exit(1)
    assert results == {"json": True, "png": True}, results
    print("Export test passed — saved a .www.json and a tree picture, both open as the deck")


if __name__ == "__main__":
    main()
