"""Library: import lecture files and manage decks (IMP-01..14)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import customtkinter as ctk

from ...services.importer import SUPPORTED
from .. import theme as T
from ..widgets import Btn, Card, Label, Option, ask_text, confirm, keyboardify, tip


def when(ts) -> str:
    if not ts:
        return "never"
    d = dt.datetime.fromtimestamp(ts)
    days = (dt.date.today() - d.date()).days
    if days <= 0:
        return f"today {d:%H:%M}"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    return f"{d:%d %b %Y}"


class LibraryScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.list_view = ctk.CTkFrame(self, fg_color="transparent")
        self.list_view.grid(row=0, column=0, sticky="nsew")
        self.deck_view = None
        self.subject_filter = "All subjects"

        head = ctk.CTkFrame(self.list_view, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(16, 6))
        Btn(head, "📄  Import file…", self.import_files).pack(side="right", padx=4)
        Btn(head, "📁  Import folder…", self.import_folder, "secondary").pack(side="right", padx=4)
        Btn(head, "🎁  Open study pack…", self.open_pack, "ghost").pack(side="right", padx=4)
        tip(Btn(head, "✏  Create a quiz", self.create_quiz, "ghost"),
            "Write your own questions and answers, without a lecture file.").pack(side="right", padx=4)

        bar = ctk.CTkFrame(self.list_view, fg_color="transparent")
        bar.pack(fill="x", padx=24, pady=(0, 6))
        hint = "Import .pptx, .pdf or .docx lecture files"
        if app.dnd_ok:
            hint += " — or drag them onto this window."
        Label(bar, hint, "small").pack(side="left")
        self.filter_menu = Option(bar, ["All subjects"], command=self._filter, width=200)
        self.filter_menu.pack(side="right")
        Label(bar, "Show:", "small").pack(side="right", padx=6)

        self.scroll = ctk.CTkScrollableFrame(self.list_view, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True, padx=14, pady=(4, 14))
        self.scroll.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------- list view
    def on_show(self):
        if self.deck_view is not None:
            self.deck_view.on_show()
            return
        self.refresh()

    def refresh(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        decks = self.app.core.repo.list_decks()
        subjects = ["All subjects"] + sorted({d["subject"] for d in decks})
        self.filter_menu.configure(values=subjects)
        if self.subject_filter not in subjects:
            self.subject_filter = "All subjects"
        self.filter_menu.set(self.subject_filter)
        if self.subject_filter != "All subjects":
            decks = [d for d in decks if d["subject"] == self.subject_filter]
        if not decks:
            empty = Card(self.scroll)
            empty.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
            Label(empty, "📚 No decks yet", "h2").pack(anchor="w", padx=20, pady=(18, 4))
            Label(empty, "Import a lecture .pptx, .pdf or .docx to get a summary, audio and quiz questions. "
                         "Everything is processed on this laptop.", wrap=640).pack(anchor="w", padx=20)
            Btn(empty, "📄  Import your first lecture", self.import_files).pack(anchor="w", padx=20, pady=18)
        for i, d in enumerate(decks):
            self._deck_card(d).grid(row=i, column=0, sticky="ew", padx=10, pady=6)
        keyboardify(self.scroll)

    def _deck_card(self, d):
        card = Card(self.scroll)
        card.grid_columnconfigure(0, weight=1)
        icon = {"pptx": "presentation", "pdf": "file-text", "docx": "file-pen", "pack": "package", "custom": "pencil"}.get(
            d["source_type"], "file-text")
        title = Label(card, d["title"], "h3", wrap=560, icon=icon)
        title.grid(row=0, column=0, sticky="w", padx=18, pady=(14, 0))
        acc = f"{d['accuracy'] * 100:.0f}%" if d["accuracy"] is not None else "—"
        meta = (f"{d['subject']}  ·  {d['question_count']} questions  ·  accuracy {acc}  ·  "
                f"last studied {when(d['last_studied'])}  ·  added {when(d['created_at'])}")
        if d.get("shared_by"):
            meta += f"  ·  from {d['shared_by']}"
        info = Label(card, meta, "small", wrap=640)
        info.grid(row=1, column=0, sticky="w", padx=18, pady=(2, 14))
        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.grid(row=0, column=1, rowspan=2, padx=14)
        Btn(btns, "Open", lambda: self.open_deck(d["id"]), width=72).pack(side="left", padx=2)
        Btn(btns, "Quiz", lambda: self.quiz_deck(d["id"]), "secondary", width=66).pack(side="left", padx=2)
        tip(Btn(btns, "Export", lambda: self.export(d), "ghost", width=72),
            "Save this deck as a study pack to send to someone.").pack(side="left", padx=2)
        Btn(btns, "Rename", lambda: self.rename(d), "ghost", width=76).pack(side="left", padx=2)
        Btn(btns, "Tag", lambda: self.retag(d), "ghost", width=56).pack(side="left", padx=2)
        Btn(btns, "Delete", lambda: self.delete(d), "ghost", width=70).pack(side="left", padx=2)
        card.bind("<Configure>", lambda e: self._wrap_card(card, btns, (title, info)), add="+")
        return card

    @staticmethod
    def _wrap_card(card, btns, labels) -> None:
        """Wrap the title and details to the room left beside the buttons, so nothing is cut off."""
        scale = card._get_widget_scaling()
        room = (card.winfo_width() - btns.winfo_reqwidth()) / scale - 18 - 2 * 14 - 8
        if room > 120:
            for label in labels:
                if abs(label.cget("wraplength") - room) > 4:
                    label.configure(wraplength=room)

    def _filter(self, value):
        self.subject_filter = value
        self.refresh()

    # -------------------------------------------------------------- actions
    def export(self, d):
        from ..export import export_dialog
        export_dialog(self.app, self, d)

    def rename(self, d):
        new = ask_text(self, "Rename deck", "New title for this deck:", d["title"])
        if new and new.strip():
            self.app.core.repo.update_deck(d["id"], title=new)
            self.refresh()

    def retag(self, d):
        subjects = ", ".join(self.app.core.repo.subjects())
        new = ask_text(self, "Subject tag", f"Subject for this deck (existing: {subjects}):", d["subject"])
        if new and new.strip():
            self.app.core.repo.update_deck(d["id"], subject=new)
            self.refresh()

    def delete(self, d):
        if confirm(self, "Delete deck?", f"“{d['title']}” and its {d['question_count']} questions will be removed "
                                         "from this device. Your tree keeps all its growth.", ok="Delete",
                   danger=True):
            self.app.core.repo.delete_deck(d["id"])
            self.app.toast.show("Deck deleted.", "ok")
            self.refresh()

    def quiz_deck(self, deck_id):
        q = self.app.screen("quiz")
        self.app.show("quiz")
        q.start_for_deck(deck_id)

    def open_deck(self, deck_id, tab=None):
        from .deck import DeckView
        if self.deck_view is not None:
            self.deck_view.destroy()
        self.deck_view = DeckView(self, self.app, deck_id, on_back=self.close_deck)
        self.deck_view.grid(row=0, column=0, sticky="nsew")
        keyboardify(self.deck_view)
        if tab:
            self.deck_view.select(tab)

    def create_quiz(self):
        """Open the editor for writing a quiz yourself."""
        from .builder import QuizBuilder
        if self.deck_view is not None:
            self.deck_view.destroy()
        self.deck_view = QuizBuilder(self, self.app, on_back=self.close_deck, on_saved=self._quiz_saved)
        self.deck_view.grid(row=0, column=0, sticky="nsew")
        keyboardify(self.deck_view)

    def _quiz_saved(self, deck_id, start):
        if start:
            self.close_deck()
            self.quiz_deck(deck_id)
        else:
            self.refresh()
            self.open_deck(deck_id, "Questions")

    def close_deck(self):
        if self.deck_view is not None:
            self.app.core.tts.stop()
            self.deck_view.destroy()
            self.deck_view = None
        self.list_view.tkraise()
        self.refresh()

    # -------------------------------------------------------------- imports
    def import_files(self):
        paths = ctk.filedialog.askopenfilenames(
            title="Import lecture files",
            filetypes=[("Lecture files", "*.pptx *.pdf *.docx"), ("PowerPoint", "*.pptx"), ("PDF", "*.pdf"),
                       ("Word", "*.docx")])
        if paths:
            self.import_paths(list(paths))

    def import_folder(self):
        folder = ctk.filedialog.askdirectory(title="Import a folder of lecture files")
        if not folder:
            return
        self.app.run("import-folder", self.app.core.importer.import_folder, folder, progress=False,
                     on_done=self._folder_done)
        self.app.toast.show("Importing the folder in the background…")

    def _folder_done(self, res):
        n = len(res["imported"])
        msg = f"Imported {n} file{'s' if n != 1 else ''}."
        if res["errors"]:
            msg += f" {len(res['errors'])} couldn't be read: " + "; ".join(res["errors"][:2])
        self.app.toast.show(msg, "ok" if not res["errors"] else "error", 8000)
        self.refresh()

    def import_paths(self, paths):
        """Import dropped or picked files on a worker thread (UI-04)."""
        packs = [p for p in paths if Path(p).suffix.lower() in (".json", ".png", ".wwwpack")]
        dirs = [p for p in paths if Path(p).is_dir()]
        files = [p for p in paths if Path(p).suffix.lower() in SUPPORTED]
        other = [p for p in paths if p not in packs and p not in dirs and p not in files]
        for p in packs:
            self._open_pack_path(p)
        for d in dirs:
            self.app.run(f"import-{d}", self.app.core.importer.import_folder, d, on_done=self._folder_done)
        if other:
            self.app.toast.show(f"“{Path(other[0]).name}” isn't a .pptx, .pdf or .docx file.", "error")
        for p in files:
            self.app.run(f"import-{p}", self.app.core.importer.import_file, p,
                         on_done=self._imported)
            self.app.jobs.get(f"import-{p}", {}).update(msg=f"Reading {Path(p).name}…")
        self.app._show_jobs()

    def _imported(self, res):
        verb = "Updated" if res.status == "updated" else "Imported"
        self.app.toast.show(f"{verb} “{res.title}” — {res.chunk_count} slides/pages, {res.word_count} words.", "ok")
        self.refresh()
        self.open_deck(res.deck_id)

    # ---------------------------------------------------------- study packs
    def open_pack(self):
        path = ctk.filedialog.askopenfilename(
            title="Open a study pack", filetypes=[("Study packs (.www.json, .png)", "*.json *.png *.wwwpack"), ("All files", "*")])
        if path:
            self._open_pack_path(path)

    def _open_pack_path(self, path):
        from .nearby import accept_pack_dialog
        def done(pack):
            desc = self.app.core.packs.describe(pack)
            accept_pack_dialog(self.app, pack, desc, f"{desc['sender']} (file {Path(path).name})")
        self.app.run("open-pack", self.app.core.packs.load_file, path, on_done=done)
