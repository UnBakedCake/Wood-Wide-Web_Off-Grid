"""One deck: summary, key terms, slides, questions and sharing (SUM-*, QGN-*, TTS-*, NET-03/12/13)."""
from __future__ import annotations

import random
import re
import threading
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from ... import config
from ...services import pages
from ...services.prep import clean_for_model
from ...services.study import REF_RE
from ...services.textkit import BULLET_RE
from ...tree.render import tree_filename
from .. import theme as T
from ..widgets import (AudioBar, Btn, Card, Label, Option, Progress, Segmented, Switch, Textbox, confirm,
                       keyboardify, segmented_set, tip)

TABS = ["Summary", "Key terms", "Slides", "Questions", "Share"]
LENGTHS = {"Short": "short", "Medium": "medium", "Detailed": "detailed"}
SOURCE_TYPES = {"pptx": "PowerPoint", "pdf": "PDF", "docx": "Word", "pack": "Study pack", "custom": "Your own quiz"}
NO_PEERS = "No classmates found yet"


def ask_save_path(ext: str, kind: str, name: str) -> str:
    return ctk.filedialog.asksaveasfilename(defaultextension=ext, filetypes=[(kind, f"*{ext}")], initialfile=name)


def highlight_sentence(tb, i: int, sentence: str) -> None:
    """TTS-08: highlight the sentence being read aloud (i < 0 clears it)."""
    tb.tag_remove("reading", "1.0", "end")
    if i >= 0 and sentence:
        idx = tb.search(sentence[:40], "1.0", "end")
        if idx:
            tb.tag_add("reading", idx, f"{idx}+{len(sentence)}c")
            tb.see(idx)


def accent_colour() -> str:
    """Green text that stays readable in dark mode."""
    return T.resolve(T.PRIMARY) if ctk.get_appearance_mode() == "Light" else "#9fdcae"


class DeckView(ctk.CTkFrame):
    def __init__(self, master, app, deck_id: int, on_back):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app, self.deck_id, self.on_back = app, deck_id, on_back
        self.core = app.core
        self.deck = self.core.repo.get_deck(deck_id)
        self.cancel = threading.Event()

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(18, 4))
        Btn(head, "←  Library", on_back, "ghost", width=110).pack(side="left")
        self.title_l = Label(head, self.deck["title"], "h1", wrap=620)
        self.title_l.pack(side="left", padx=14)
        tip(Btn(head, "❓ Quiz this deck", self._quiz), "Practise this lecture's questions.").pack(side="right")
        src = SOURCE_TYPES.get(self.deck["source_type"])
        Label(self, f"🏷 {self.deck['subject']}  ·  {src}: {self.deck['source_name'] or ''}", "small").pack(
            anchor="w", padx=28)

        self.tabbar = Segmented(self, TABS, command=self.select)
        self.tabbar.pack(anchor="w", padx=24, pady=(10, 6))
        tip(self.tabbar, "Summary: the lecture in a few points · Key terms: words to know · Slides: the full text · "
                         "Questions: make and check quiz questions · Share: send the deck to classmates.")
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)
        self.tabs: dict[str, ctk.CTkFrame] = {}
        self.select("Summary")

    def on_show(self):
        if self.current == "Questions":
            self._load_questions()

    def select(self, name):
        segmented_set(self.tabbar, name)
        if name not in self.tabs:
            build = {"Summary": self._build_summary, "Key terms": self._build_terms, "Slides": self._build_slides,
                     "Questions": self._build_questions, "Share": self._build_share}[name]
            f = ctk.CTkFrame(self.body, fg_color="transparent")
            f.grid(row=0, column=0, sticky="nsew")
            self.tabs[name] = f
            build(f)
            keyboardify(f)
        self.tabs[name].tkraise()
        self.current = name
        if name == "Questions":
            self._load_questions()

    def _quiz(self):
        q = self.app.screen("quiz")
        self.app.show("quiz")
        q.start_for_deck(self.deck_id)

    # =============================================================== Summary
    def _build_summary(self, f):
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))
        Label(top, "Length:", "body").pack(side="left")
        default = self.app.setting("summary_length", "Short")
        self.len_seg = Segmented(top, list(LENGTHS), command=lambda v: self._show_summary())
        self.len_seg.pack(side="left", padx=8)
        segmented_set(self.len_seg, default)
        self.gen_b = Btn(top, "✨ Summarise", lambda: self.generate_summary(False))
        self.gen_b.pack(side="left", padx=8)
        self.regen_b = tip(Btn(top, "↻ Regenerate", lambda: self.generate_summary(True), "ghost"),
                           "Write a fresh version of this summary in different words.")
        self.regen_b.pack(side="left")
        Btn(top, "⬇ Export text", self.export_summary, "ghost").pack(side="right")
        tip(Btn(top, "🎧 Export audio", self.export_audio, "ghost"),
            "Save the summary read aloud as a sound file, to listen to on your phone.").pack(side="right", padx=6)
        self.sum_status = Label(f, "", "small")
        self.sum_status.pack(anchor="w")
        self.start_card = self._start_card(f)
        self.sum_box = Textbox(f, height=360)
        self.sum_box.pack(fill="both", expand=True, pady=6)
        tb = self.sum_box._textbox
        tb.configure(spacing3=T.px(8), spacing1=T.px(2))  # breathing room between bullets
        tb.tag_configure("reading", background=T.resolve(T.SURFACE_2), underline=True)
        tb.tag_configure("link", foreground=accent_colour(), underline=True)
        tb.tag_bind("link", "<Enter>", lambda e: tb.configure(cursor="hand2"))
        tb.tag_bind("link", "<Leave>", lambda e: tb.configure(cursor=""))
        bottom = ctk.CTkFrame(f, fg_color="transparent")
        bottom.pack(fill="x")
        self.sum_audio = AudioBar(bottom, self.app, self._summary_text,
                                  on_sentence=lambda i, s: highlight_sentence(self.sum_box._textbox, i, s),
                                  label="Read summary")
        self.sum_audio.pack(side="left")
        self.jump = Option(bottom, ["Jump to source…"], command=self._jump, width=200)
        self.jump.pack(side="right")
        tip(self.jump, "Each point ends with the slide it came from. Click it, or pick one here, to see that slide.")
        self._show_summary()

    def _start_card(self, f):
        """Shown until there's a summary: summary, key terms and questions are independent, so the
        student can begin with whichever they like (or all three at once)."""
        card = Card(f, border_color=T.ACCENT, border_width=2)
        Label(card, "Start wherever you like", "h3").pack(anchor="w", padx=16, pady=(12, 0))
        Label(card, "A summary, key terms and quiz questions are each made straight from your slides — none of "
                    "them needs the others first. They run in the background, so you can start all three.",
              "body", wrap=760).pack(anchor="w", padx=16)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(8, 14))
        Btn(row, "✨ Summarise", lambda: self.generate_summary(False)).pack(side="left", padx=4)
        Btn(row, "🔑 Find key terms", self._start_terms, "secondary").pack(side="left", padx=4)
        Btn(row, "❓ Write 10 questions", self._start_questions, "secondary").pack(side="left", padx=4)
        return card

    def _start_terms(self):
        self.select("Key terms")
        self.gen_terms(False)

    def _start_questions(self):
        self.select("Questions")
        segmented_set(self.count_seg, "10")
        self.gen_questions()

    def _length(self):
        return LENGTHS[self.len_seg.get() or "Short"]

    def _summary_text(self):
        return self.sum_box.get("1.0", "end").strip()

    def _set_summary(self, text, final=True):
        tb = self.sum_box._textbox
        self.sum_box.configure(state="normal")
        self.sum_box.delete("1.0", "end")
        self.sum_box.insert("1.0", text)
        refs: dict[str, None] = {}  # ordered set
        if final:
            for m in REF_RE.finditer(text):  # SUM-08: bullets link back to their slide/page
                start, end, tag = f"1.0+{m.start()}c", f"1.0+{m.end()}c", f"ref{m.start()}"
                labels = [r.strip() for r in m.group(1).split(",")]
                tb.tag_add("link", start, end)
                tb.tag_add(tag, start, end)
                tb.tag_bind(tag, "<Button-1>", lambda e, r=labels[0]: self.goto_slide(r))
                refs.update(dict.fromkeys(labels))
        self.jump.configure(values=["Jump to source…", *refs])
        self.jump.set("Jump to source…")
        self.sum_box.configure(state="disabled")

    def _show_summary(self):
        if getattr(self, "_streaming", None) and self._streaming[1] == self._length():
            return  # a summary for this length is still being written
        saved = self.core.repo.get_summary(self.deck_id, f"deck:{self._length()}")
        if saved:
            self._set_summary(saved)
            self.sum_status.configure(text="Saved summary — no need to regenerate unless you want to.")
            self.gen_b.configure(state="disabled")
            self.start_card.pack_forget()
        else:
            self._set_summary("No summary yet.")
            self.sum_status.configure(text="")
            self.gen_b.configure(state="normal")
            self.start_card.pack(fill="x", pady=(6, 0), before=self.sum_box)

    def generate_summary(self, regenerate):
        self.select("Summary")
        length = self._length()
        if regenerate and self.core.repo.get_summary(self.deck_id, f"deck:{length}"):
            if not confirm(self, "Regenerate summary?", "This replaces the saved summary with a new one.",
                           ok="Regenerate"):
                return
        self._set_summary("", final=False)
        self.start_card.pack_forget()
        self.sum_box.configure(state="normal")
        engine = "local AI" if self.core.study.use_ai() else "offline summariser (AI is off)"
        self.sum_status.configure(text=f"✨ Writing with the {engine}…")
        self.gen_b.configure(state="disabled")
        self.regen_b.configure(state="disabled")
        post = self.app.workers.post
        self._stream_id = getattr(self, "_stream_id", 0) + 1
        sid = self._stream_id
        self._streaming = (sid, length)

        def on_token(tok):  # SUM-04: stream into the UI (only into the view that asked for it)
            post(lambda: self._append(tok) if self._streaming == (sid, self._length()) else None)

        def done(res):
            self._streaming = None
            self.regen_b.configure(state="normal")
            if self._length() != length:
                self._show_summary()
                return
            self._set_summary(res["text"])
            if res.get("ai_failed"):
                status = ("⚠ The local AI got stuck on this lecture, so this summary was made by the offline "
                          "summariser. Try Regenerate to ask the AI again.")
            elif res["engine"] == "ai":
                status = "✔ Summary written by the local AI and saved."
            elif res["engine"] == "fallback":
                status = (f"✔ {'New version' if regenerate else 'Summary'} saved — key sentences picked from your "
                          "slides by the offline summariser. Start the local AI for AI-written summaries.")
            else:
                status = "✔ Saved summary."
            self.sum_status.configure(text=status)

        def fail(msg):
            self._streaming = None
            self.regen_b.configure(state="normal")
            self._show_summary()
            self.app.toast.show(msg, "error")

        self.app.run(f"summary-{self.deck_id}", self.core.study.deck_summary, self.deck_id, length,
                     regenerate=regenerate, on_token=on_token, progress=True, on_done=done, on_error=fail)

    def _append(self, tok):
        if not self.winfo_exists():
            return
        self.sum_box.configure(state="normal")
        self.sum_box.insert("end", tok)
        self.sum_box.see("end")

    def _jump(self, value):
        if value and not value.startswith("Jump"):
            self.goto_slide(value)

    def export_summary(self):
        path = ctk.filedialog.asksaveasfilename(defaultextension=".md",
                                                filetypes=[("Markdown", "*.md"), ("Text", "*.txt")],
                                                initialfile=f"{self.deck['title']} summary.md")
        if path:
            self.app.run("export", self.core.study.export_summary, self.deck_id, path,
                         on_done=lambda p: self.app.toast.show(f"Saved to {p}", "ok"))

    def export_audio(self):
        """TTS-09: one audio file to listen to on a phone."""
        text = self.core.repo.get_summary(self.deck_id, f"deck:{self._length()}")
        if not text:
            self.app.toast.show("Make a summary first, then export it as audio.", "info")
            return
        path = ask_save_path(".wav", "WAV audio", f"{self.deck['title']} summary.wav")
        if path:
            self.app.run("audio-export", self.core.tts.export, text, path, progress=True,
                         on_done=lambda p: self.app.toast.show(f"Audio saved to {p}", "ok"))

    # ============================================================= Key terms
    def _build_terms(self, f):
        self.terms_page = ctk.CTkFrame(f, fg_color="transparent")  # the list of terms
        self.terms_page.pack(fill="both", expand=True)
        self.flash = Flashcards(f, self.app, on_close=self._close_flashcards,  # shown instead of the list
                                is_active=lambda: self.current == "Key terms" and self.winfo_viewable())
        top = ctk.CTkFrame(self.terms_page, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))
        Btn(top, "✨ Find key terms", lambda: self.gen_terms(False)).pack(side="left")
        Btn(top, "↻ Regenerate", lambda: self.gen_terms(True), "ghost").pack(side="left", padx=8)
        self.flash_b = tip(Btn(top, "🃏 Flashcards", self._open_flashcards, "secondary"),
                           "Test yourself on each term. Just for practice: it doesn't change your acorns or tree.")
        self.flash_b.pack(side="right")
        self.terms_box = Textbox(self.terms_page, height=380)
        self.terms_box.pack(fill="both", expand=True, pady=6)
        self.terms_box._textbox.tag_configure("term", font=T.font("h3"))
        AudioBar(self.terms_page, self.app, lambda: self.terms_box.get("1.0", "end"),
                 label="Read terms").pack(anchor="w")
        self._show_terms(self.core.repo.get_key_terms(self.deck_id))

    def _open_flashcards(self):
        terms = self.core.repo.get_key_terms(self.deck_id)
        if not terms:
            self.app.toast.show("Find key terms first, then practise them as flashcards.", "info")
            return
        self.terms_page.pack_forget()
        self.flash.pack(fill="both", expand=True)
        self.flash.start(terms)

    def _close_flashcards(self):
        self.flash.pack_forget()
        self.terms_page.pack(fill="both", expand=True)

    def _show_terms(self, terms):
        if hasattr(self, "flash_b"):
            self.flash_b.configure(state="normal" if terms else "disabled")
        tb = self.terms_box
        tb.configure(state="normal")
        tb.delete("1.0", "end")
        if not terms:
            tb.insert("end", "No key terms yet. Press “Find key terms”.")
        for t in terms:
            tb.insert("end", t["term"], "term")
            src = f"  [{t['source_ref']}]" if t.get("source_ref") else ""
            tb.insert("end", f" — {t['definition']}{src}\n\n")
        tb.configure(state="disabled")

    def gen_terms(self, regenerate):
        tb = self.terms_box
        tb.configure(state="normal")
        tb.delete("1.0", "end")
        tb.insert("end", "Finding key terms… this runs in the background, so feel free to look at other tabs.")
        tb.configure(state="disabled")
        def failed(msg):
            self._show_terms(self.core.repo.get_key_terms(self.deck_id))
            self.app.toast.show(msg, "error")
        self.app.run(f"terms-{self.deck_id}", self.core.study.key_terms, self.deck_id, regenerate,
                     on_done=self._show_terms, on_error=failed)
        self.app.jobs.get(f"terms-{self.deck_id}", {}).update(msg="Finding key terms…")

    # ================================================================ Slides
    def _build_slides(self, f):
        """Every slide as a card. PDF decks show the real page (rendered on this laptop); other decks,
        or the Text view, show the slide's words as tidy bullet points."""
        self.chunks = self.core.repo.get_chunks(self.deck_id)
        self.page_status = self.core.pages.status(self.deck_id)
        self.page_paths: dict = {}
        self.slide_cards: dict[str, ctk.CTkFrame] = {}
        self._reading_card = None
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))
        tip(Btn(top, "✨ Summarise each slide", self.gen_parts),
            "Adds a one-line “In short” to every slide.").pack(side="left")
        Label(top, f"{len(self.chunks)} slides/pages", "small").pack(side="left", padx=10)
        self.view_seg = None
        if self.page_status in ("ready", "can_render"):
            self.view_seg = Segmented(top, ["Pages", "Text"], command=lambda _v: self._render_slides())
            self.view_seg.pack(side="right")
            segmented_set(self.view_seg, "Pages")
            tip(self.view_seg, "Pages shows the PDF exactly as it looks. Text shows just the words.")
        self.slides_note = Label(f, "", "small", wrap=760)  # packed only when there is something to say
        self.slides_note_anchor = top
        if self.page_status == "missing":
            self._note("The original PDF has moved, so its pages can't be drawn — showing its text instead. "
                       "Import the PDF again to see the pages.")
        self.slides_list = ctk.CTkScrollableFrame(f, fg_color="transparent")
        self.slides_list.grid_columnconfigure(0, weight=1)
        self._build_viewer(f)
        row = self.slides_row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", side="bottom")
        labels = [c["slide_or_page"] for c in self.chunks] or ["—"]
        self.slide_pick = Option(row, labels, command=self.goto_slide, width=220)
        self.slide_pick.pack(side="left")
        AudioBar(row, self.app, self._one_slide_text, label="Read this slide").pack(side="left", padx=8)
        AudioBar(row, self.app, self._all_notes_text, on_sentence=self._reading_slide,
                 label="Read all").pack(side="right")
        if self.page_status == "ready":
            self.page_paths = self.core.pages.render(self.deck_id)  # cached: just lists the files
        elif self.page_status == "can_render":
            self._note("Drawing the PDF's pages… the first view can take a few seconds.")
            self.app.run(f"pages-{self.deck_id}", self.core.pages.render, self.deck_id, progress=True,
                         on_done=self._pages_ready, on_error=self._pages_failed)
        self._render_slides()

    def _note(self, text: str):
        """Show (or, with no text, hide) the line of help under the Slides toolbar."""
        self.slides_note.configure(text=text)
        if text:
            self.slides_note.pack(anchor="w", after=self.slides_note_anchor)
        else:
            self.slides_note.pack_forget()

    def _pages_ready(self, paths):
        if not self.winfo_exists():
            return
        self.page_paths, self.page_status = paths, "ready"
        self._note("")
        self._render_slides()

    def _pages_failed(self, msg):
        if self.winfo_exists():
            self._note("The PDF's pages couldn't be drawn, so here is its text.")
            if self.view_seg is not None:
                self.view_seg.pack_forget()
                self.view_seg = None
            self._render_slides()

    def _showing_pages(self) -> bool:
        return self.view_seg is not None and self.view_seg.get() == "Pages"

    def _render_slides(self, _result=None):
        self._sums = self.core.repo.list_summaries(self.deck_id)
        if self._showing_pages():  # one big page at a time
            self.slides_list.pack_forget()
            self.viewer.pack(fill="both", expand=True, pady=(4, 8))
            self._show_page()
            return
        self.viewer.pack_forget()
        self.slides_list.pack(fill="both", expand=True, pady=(4, 8))
        for w in self.slides_list.winfo_children():
            w.destroy()
        self.slide_cards.clear()
        sums = self._sums
        # footers, page numbers and diagram labels removed, so titles and bullets read cleanly
        self._clean_text = {c["slide_or_page"]: c["text"] for c in clean_for_model(self.chunks)}
        width = max(480, min(880, self.slides_list.winfo_width() - 70)) if self.slides_list.winfo_width() > 100 \
            else 760
        for i, c in enumerate(self.chunks):
            card = self._slide_card(c, sums.get(f"part:{c['slide_or_page']}"), width)
            card.grid(row=i, column=0, sticky="ew", padx=4, pady=6)
            self.slide_cards[c["slide_or_page"]] = card
        if not self.chunks:
            Label(self.slides_list, "This deck has no slide text.", "body").grid(row=0, column=0, sticky="w")

    def _slide_card(self, c: dict, in_short, width: int) -> ctk.CTkFrame:
        """A slide's words as a tidy card: number, title, then one bullet per point."""
        card = Card(self.slides_list, corner_radius=16)
        ctk.CTkFrame(card, fg_color=T.PRIMARY, width=T.px(5), height=1, corner_radius=3).pack(  # accent stripe
            side="left", fill="y", padx=(8, 0), pady=14)
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(side="left", fill="both", expand=True)
        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(14, 6))
        ctk.CTkLabel(head, text=c["slide_or_page"], font=T.font("small"), fg_color=T.SURFACE_2, corner_radius=10,
                     text_color=T.MUTED, padx=10, height=T.px(24)).pack(side="left", anchor="n")
        text = self._clean_text.get(c["slide_or_page"], c["text"]) or ""
        lines = join_broken_lines([l.strip() for l in text.split("\n") if l.strip()])
        title = lines[0] if len(lines) > 1 and len(lines[0].split()) <= 12 else ""
        body = lines[1:] if title else lines
        Label(head, title or (lines[0] if lines else "Untitled"), "h3", wrap=width - 140).pack(
            side="left", padx=12, anchor="n")
        if title or len(lines) > 1:
            pts = ctk.CTkFrame(inner, fg_color="transparent")
            pts.pack(fill="x", padx=16, pady=(0, 10))
            for l in body:
                r = ctk.CTkFrame(pts, fg_color="transparent")
                r.pack(fill="x", pady=2)
                Label(r, "•", "body", color=accent_colour()).pack(side="left", anchor="n", padx=(4, 8))
                Label(r, BULLET_RE.sub("", l), "body", wrap=width - 60).pack(side="left", anchor="n",
                                                                              fill="x", expand=True)
        elif not lines:
            Label(inner, "(no text on this slide)", "small").pack(anchor="w", padx=16, pady=(0, 10))
        if in_short:
            Label(inner, f"✨ In short: {in_short}", "body", color=accent_colour(), wrap=width - 40).pack(
                anchor="w", padx=16, pady=(0, 10))
        if c.get("notes"):
            box = ctk.CTkFrame(inner, fg_color=T.SURFACE_2, corner_radius=10)
            box.pack(fill="x", padx=14, pady=(0, 12))
            Label(box, "🗒 Speaker notes", "small").pack(anchor="w", padx=12, pady=(8, 0))
            Label(box, c["notes"], "body", wrap=width - 60).pack(anchor="w", padx=12, pady=(0, 10))
        else:
            ctk.CTkFrame(inner, fg_color="transparent", height=4).pack()
        return card

    # ----------------------------------------------------- the PDF page viewer
    def _build_viewer(self, f):
        """Pages view: the real PDF page, as large as the window allows, one at a time."""
        self.viewer = ctk.CTkFrame(f, fg_color="transparent")
        nav = ctk.CTkFrame(self.viewer, fg_color="transparent")
        nav.pack(fill="x", pady=(0, 6))
        self.prev_b = Btn(nav, "‹  Previous", lambda: self._turn(-1), "ghost", width=120)
        self.prev_b.pack(side="left")
        self.page_l = Label(nav, "", "h3")
        self.page_l.pack(side="left", padx=16)
        self.next_b = Btn(nav, "Next  ›", lambda: self._turn(1), "ghost", width=120)
        self.next_b.pack(side="left")
        Label(nav, "← → to turn pages", "small").pack(side="right")
        self.stage = ctk.CTkFrame(self.viewer, fg_color=T.SURFACE_2, corner_radius=16)
        self.stage.pack(fill="both", expand=True)
        self.page_pic = ctk.CTkLabel(self.stage, text="", font=T.font("body"), text_color=T.MUTED)
        self.page_pic.place(relx=0.5, rely=0.5, anchor="center")
        self.page_short = Label(self.viewer, "", "body", color=accent_colour(), wrap=820)
        # pages in reading order (a long page may be split into several text chunks: show it once)
        self.page_list = list(dict.fromkeys(n for n in (pages.page_number(c["slide_or_page"]) for c in self.chunks)
                                            if n is not None))
        self.page_i = 0
        self._resize_job = None
        self.stage.bind("<Configure>", lambda _e: self._queue_page())
        root = self.winfo_toplevel()
        for seq, step in (("<Left>", -1), ("<Right>", 1), ("<Prior>", -1), ("<Next>", 1)):
            root.bind(seq, lambda e, s=step: self._page_key(s), add="+")

    def _queue_page(self):
        """Redraw once the window has stopped resizing."""
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._show_page)

    def _show_page(self):
        self._resize_job = None
        if not self._showing_pages() or not self.page_list or not self.winfo_exists():
            return
        n = self.page_list[self.page_i]
        self.page_l.configure(text=f"Page {n} of {len(self.page_list)}")
        self.prev_b.configure(state="normal" if self.page_i > 0 else "disabled")
        self.next_b.configure(state="normal" if self.page_i < len(self.page_list) - 1 else "disabled")
        label = next((c["slide_or_page"] for c in self.chunks if pages.page_number(c["slide_or_page"]) == n), None)
        if label:
            self.slide_pick.set(label)
        short = " ".join(v for k, v in self._sums.items()
                         if k.startswith("part:") and pages.page_number(k[5:]) == n)
        self.page_short.configure(text=f"✨ In short: {short}" if short else "")
        if short:
            self.page_short.pack(anchor="w", pady=(8, 0))
        else:
            self.page_short.pack_forget()
        path = self.page_paths.get(n)
        if path is None:
            self.page_pic.configure(image=None, text="Drawing this page…")
            return
        sw, sh = self.stage.winfo_width() - 32, self.stage.winfo_height() - 32
        if sw < 50 or sh < 50:
            return  # not laid out yet: <Configure> will call back
        with Image.open(path) as im:
            img = im.copy()
        scale = min(sw / img.width, sh / img.height)
        size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
        self._page_img = ctk.CTkImage(light_image=img, dark_image=img, size=size)  # keep a reference
        self.page_pic.configure(image=self._page_img, text="")

    def _turn(self, step: int):
        if self.page_list:
            self.page_i = max(0, min(len(self.page_list) - 1, self.page_i + step))
            self._show_page()

    def _page_key(self, step: int):
        if self.current != "Slides" or not self._showing_pages() or not self.winfo_viewable():
            return None
        focus = self.focus_get()
        if focus is not None and focus.winfo_class() in ("Entry", "Text"):
            return None
        self._turn(step)
        return "break"

    def _goto_page(self, label: str) -> bool:
        n = pages.page_number(label)
        if n not in self.page_list:
            return False
        self.page_i = self.page_list.index(n)
        self._show_page()
        return True

    def _one_slide_text(self):
        lab = self.slide_pick.get()
        c = next((c for c in self.chunks if c["slide_or_page"] == lab), None)
        return f"{lab}. {c['text']} {c['notes']}" if c else ""

    def _all_notes_text(self):
        return "\n".join(f"{c['slide_or_page']}. {c['text']}\n{c['notes']}" for c in self.chunks)

    def _reading_slide(self, i, sentence):
        """TTS-08: outline the slide being read aloud and keep it in view."""
        if self._reading_card is not None and self._reading_card.winfo_exists():
            self._reading_card.configure(border_color=T.BORDER, border_width=1)
        self._reading_card = None
        if i < 0 or not sentence:
            return
        key = sentence[:30]
        c = next((c for c in self.chunks if key in f"{c['slide_or_page']}. {c['text']}\n{c['notes']}"), None)
        if c and self._showing_pages():
            self._goto_page(c["slide_or_page"])  # turn to the page being read
        elif c and c["slide_or_page"] in self.slide_cards:
            self._reading_card = self.slide_cards[c["slide_or_page"]]
            self._reading_card.configure(border_color=T.FOCUS, border_width=2)
            self._scroll_to(self._reading_card)

    def _scroll_to(self, card):
        self.slides_list.update_idletasks()
        total = max(1, self.slides_list.winfo_height())
        self.slides_list._parent_canvas.yview_moveto(max(0, card.winfo_y() - 8) / total)

    def goto_slide(self, label):
        self.select("Slides")
        label = label.strip()
        if self._showing_pages():
            self._goto_page(label)
            return
        card = self.slide_cards.get(label)
        if card is None:
            base = re.sub(r"\s*\(part \d+\)", "", label)
            label = next((k for k in self.slide_cards if k.startswith(base)), None)
            if label is None:
                return
            card = self.slide_cards[label]
        self.slide_pick.set(label)
        self.after(50, lambda: card.winfo_exists() and self._scroll_to(card))

    def gen_parts(self):
        self.app.run(f"parts-{self.deck_id}", self.core.study.part_summaries, self.deck_id, progress=True,
                     on_done=self._render_slides)

    # ============================================================= Questions
    def _build_questions(self, f):
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", pady=(4, 6))
        Label(top, "How many:", "body").pack(side="left")
        self.count_seg = Segmented(top, ["5", "10", "20"])
        self.count_seg.pack(side="left", padx=8)
        segmented_set(self.count_seg, "10")
        self.q_gen_b = Btn(top, "✨ Generate questions", self.gen_questions)
        self.q_gen_b.pack(side="left", padx=6)
        self.q_cancel_b = Btn(top, "Cancel", self._cancel, "ghost", width=80)
        self.flag_b = tip(Btn(top, "↻ Replace flagged", self.replace_flagged, "ghost"),
                          "Flag a question that's wrong or unclear; it's hidden from quizzes and can be replaced.")
        self.flag_b.pack(side="right")
        prog = ctk.CTkFrame(f, fg_color="transparent")
        prog.pack(fill="x")
        self.q_prog = Progress(prog)
        self.q_prog.set(0)
        self.q_status = Label(prog, "Generation runs in the background — keep studying while it works.", "small")
        self.q_status.pack(anchor="w")
        self.q_list = ctk.CTkScrollableFrame(f, fg_color="transparent")
        self.q_list.pack(fill="both", expand=True, pady=6)
        self.q_list.grid_columnconfigure(0, weight=1)

    def _load_questions(self):
        if "Questions" not in self.tabs:
            return
        for w in self.q_list.winfo_children():
            w.destroy()
        qs = self.core.repo.list_questions(self.deck_id, include_flagged=True)
        flagged = sum(q["flagged"] for q in qs)
        self.flag_b.configure(text=f"↻ Replace {flagged} flagged" if flagged else "↻ Replace flagged",
                              state="normal" if flagged else "disabled")
        if not qs:
            Label(self.q_list, "No questions yet. Choose how many and press “Generate questions”.",
                  wrap=700).grid(row=0, column=0, sticky="w", padx=8, pady=8)
        for i, q in enumerate(qs[:300]):
            self._q_row(i, q)
        keyboardify(self.q_list)

    def _q_row(self, i, q):
        card = Card(self.q_list)
        card.grid(row=i, column=0, sticky="ew", padx=4, pady=4)
        card.grid_columnconfigure(0, weight=1)
        diff = q["difficulty"].capitalize()
        gen = {"ai": "AI", "fallback": "offline", "pack": "shared"}.get(q["generator"], q["generator"])
        flag = "🚩 Flagged (hidden from quizzes) · " if q["flagged"] else ""
        Label(card, f"{flag}{diff} · {q['source_ref'] or '—'} · box {q['leitner_box']} · {gen}", "small").grid(
            row=0, column=0, sticky="w", padx=14, pady=(10, 0))
        Label(card, q["stem"], "body", wrap=640).grid(row=1, column=0, sticky="w", padx=14)
        opts = "   ".join(f"{'✔' if j == q['correct_index'] else '·'} {o}" for j, o in enumerate(q["options"]))
        Label(card, opts, "small", wrap=640).grid(row=2, column=0, sticky="w", padx=14, pady=(2, 10))
        Btn(card, "Unflag" if q["flagged"] else "🚩 Flag", lambda: self._flag(q), "ghost", width=80).grid(
            row=0, column=1, rowspan=3, padx=10)

    def _flag(self, q):
        self.core.repo.set_flag(q["id"], not q["flagged"])
        self._load_questions()

    def _cancel(self):
        self.cancel.set()
        self.q_status.configure(text="Cancelling after the current step…")

    def gen_questions(self, replace_flagged=False):
        n = int(self.count_seg.get() or 10)
        self.cancel = threading.Event()
        self.q_gen_b.configure(state="disabled")
        self.q_cancel_b.pack(side="left")
        self.q_prog.pack(fill="x", pady=(4, 2), before=self.q_status)
        self.q_prog.set(0.02)
        post = self.app.workers.post
        engine = "local AI" if self.core.study.use_ai() else "offline generator"
        self.q_status.configure(text=f"Writing {n} questions with the {engine}…")

        def prog(frac, msg):  # QGN-10: progress bar while you keep using the app
            def upd():
                if self.winfo_exists():
                    self.q_prog.set(max(0.02, frac))
                    self.q_status.configure(text=msg)
            post(upd)

        def done(res):
            self.app.toast.show(f"{res['count']} new questions ready for “{self.deck['title']}”.", "ok")
            if not self.winfo_exists():
                return
            self._end_gen()
            src = {"ai": "the local AI", "fallback": "the offline generator",
                   "ai+fallback": "the local AI (topped up offline)"}[res["engine"]]
            self.q_status.configure(text=f"✔ {res['count']} questions written by {src}."
                                    + (f" {res['rejected']} bad answers from the model were caught and retried."
                                       if res.get("rejected") else ""))
            self._load_questions()

        def fail(msg):
            self.app.toast.show(msg, "error")
            if self.winfo_exists():
                self._end_gen()
                self.q_status.configure(text=msg)

        self.app.run(f"questions-{self.deck_id}", self.core.study.generate_questions, self.deck_id, n,
                     progress=prog, cancel=self.cancel, replace_flagged=replace_flagged, on_done=done, on_error=fail)

    def _end_gen(self):
        self.q_gen_b.configure(state="normal")
        self.q_cancel_b.pack_forget()
        self.q_prog.pack_forget()

    def replace_flagged(self):
        n = self.core.repo.flagged_count(self.deck_id)
        if n and confirm(self, "Replace flagged questions?", f"Delete {n} flagged question(s) and write "
                                                             f"{n} new ones?", ok="Replace"):
            self.count_seg.set(str(n))  # may be a count that isn't one of the buttons
            self.gen_questions(replace_flagged=True)

    # ================================================================= Share
    def _build_share(self, f):
        net = self.core.network
        c = Card(f)
        c.pack(fill="x", pady=6)
        Label(c, "Share this deck as a study pack", "h3").pack(anchor="w", padx=18, pady=(14, 2))
        Label(c, "A study pack holds the deck's title, summary, key terms, slide text and questions as JSON. "
                 "Your original lecture file stays on this laptop unless you tick the box below.",
              "small", wrap=760).pack(anchor="w", padx=18)
        self.include_src = ctk.BooleanVar(value=False)
        src_path = self.core.repo.get_setting(f"source_path:{self.deck_id}")
        cb = ctk.CTkCheckBox(c, text="Include source file" + (f" ({Path(src_path).name})" if src_path else
                                                              " (not available for this deck)"),
                             variable=self.include_src, font=T.font("body"), text_color=T.TEXT,
                             fg_color=T.PRIMARY, hover_color=T.PRIMARY_HOVER)
        cb.pack(anchor="w", padx=18, pady=10)
        if not src_path or not Path(src_path).exists():
            cb.configure(state="disabled")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 14))
        Btn(row, "💾 Save study pack (.www.json)", self.save_json, "secondary").pack(side="left", padx=4)
        Btn(row, "🌳 Save as tree picture (.png)", self.save_png, "secondary").pack(side="left", padx=4)

        c2 = Card(f)
        c2.pack(fill="x", pady=6)
        Label(c2, "On the Wood Wild Web (local network only)", "h3").pack(anchor="w", padx=18, pady=(14, 2))
        self.offer_var = ctk.BooleanVar(value=self.deck_id in net.offered_decks())
        Switch(c2, "Let nearby classmates pull this deck", command=self._offer, variable=self.offer_var).pack(
            anchor="w", padx=18, pady=8)
        row2 = ctk.CTkFrame(c2, fg_color="transparent")
        row2.pack(fill="x", padx=14, pady=(0, 14))
        self.peer_pick = Option(row2, [NO_PEERS], width=260)
        self.peer_pick.pack(side="left", padx=4)
        Btn(row2, "🍄 Send to classmate", self.send_to_peer).pack(side="left", padx=4)
        Btn(row2, "↻", self._refresh_peers, "ghost", width=40).pack(side="left")
        self.share_status = Label(c2, "" if net.sharing_enabled() else
                                  "Sharing is off. Turn it on in Nearby to find classmates.", "small")
        self.share_status.pack(anchor="w", padx=18, pady=(0, 12))
        self._refresh_peers()

    def _src(self):
        if not self.include_src.get():
            return None
        return self.core.repo.get_setting(f"source_path:{self.deck_id}")

    def _save_pack(self, save, path, message, ms=4200):
        if path:
            src = self._src()
            self.app.run(f"pack-{save.__name__}", lambda: save(self.core.packs.build(self.deck_id, src), path),
                         on_done=lambda p: self.app.toast.show(message.format(p), "ok", ms))

    def save_json(self):
        self._save_pack(self.core.packs.save_json,
                        ask_save_path(".json", "Wood Wild Web study pack", f"{self.deck['title']}{config.PACK_EXT}"),
                        "Study pack saved to {}")

    def save_png(self):
        """NET-13: the tree is the save file."""
        self._save_pack(self.core.packs.save_png,
                        ask_save_path(".png", "PNG", tree_filename(self.core.repo.get_setting("display_name", ""))),
                        "Saved. Anyone with Wood Wild Web can open this picture to get the deck: {}", 7000)

    def _offer(self):
        self.core.network.set_offered(self.deck_id, bool(self.offer_var.get()))

    def _refresh_peers(self):
        self.peers = self.core.network.peer_list()
        names = [f"{p['name']} · {p['stage']} ({p['address']})" for p in self.peers] or [NO_PEERS]
        self.peer_pick.configure(values=names)
        self.peer_pick.set(names[0])

    def send_to_peer(self):
        if not self.peers:
            self.app.toast.show("No classmates found. Turn sharing on in Nearby, or connect by IP.", "info")
            return
        label = self.peer_pick.get()
        peer = next((p for p in self.peers if label.startswith(p["name"]) and p["address"] in label), self.peers[0])
        src = self._src()

        def work():
            return self.core.network.send_pack(peer, self.core.packs.build(self.deck_id, src))
        self.app.run("send", work, on_done=lambda m: self.app.toast.show(m, "ok"))


class Flashcards(ctk.CTkFrame):
    """Key terms as flip cards. "Got it" / "Missed it" are only for the student's own practice:
    they never change acorns, water or the tree. Missed cards can be reviewed again at the end,
    like Review mistakes in the quiz."""

    def __init__(self, master, app, on_close, is_active):
        super().__init__(master, fg_color="transparent")
        self.app, self.on_close, self.is_active = app, on_close, is_active
        self.full: list[dict] = []    # the whole set, for "Shuffle all again"
        self.cards: list[dict] = []   # this round (the whole set, or just the missed ones)
        self.missed: list[dict] = []
        self.i, self.flipped, self.reviewing = 0, False, False

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))
        Btn(top, "←  All key terms", on_close, "ghost", width=140).pack(side="left")
        self.count_l = Label(top, "", "body")
        self.count_l.pack(side="left", padx=14)
        Label(top, "Practice only: doesn't change your acorns or tree.", "small").pack(side="right")
        self.prog = Progress(self)
        self.prog.pack(fill="x", pady=(0, 10))

        # the card itself: click anywhere on it to flip
        self.card = Card(self, border_color=T.ACCENT, border_width=2, corner_radius=20)
        self.card.pack(fill="both", expand=True, pady=6)
        self.side_l = Label(self.card, "", "small")
        self.side_l.pack(anchor="w", padx=22, pady=(16, 0))
        self.main_l = Label(self.card, "", "big", wrap=700, justify="center", anchor="center")
        self.main_l.pack(expand=True, padx=30, pady=10)
        self.src_l = Label(self.card, "", "small", justify="center", anchor="center")
        self.src_l.pack(pady=(0, 6))
        self.hint_l = Label(self.card, "", "small", justify="center", anchor="center")
        self.hint_l.pack(pady=(0, 16))
        tk_bind(self.card, "<Button-1>", lambda _e: self.flip())

        self.actions = ctk.CTkFrame(self, fg_color="transparent")
        self.actions.pack(fill="x", pady=(8, 0))
        self.flip_b = Btn(self.actions, "🔄 Show definition", self.flip, width=200)
        self.missed_b = Btn(self.actions, "✘ Missed it", lambda: self.mark(False), "danger", width=150)
        self.got_b = Btn(self.actions, "✔ Got it", lambda: self.mark(True), width=150)

        # the end-of-set screen, shown in place of the card
        self.end = Card(self, corner_radius=20)
        self.end_title = Label(self.end, "", "h2", justify="center", anchor="center")
        self.end_title.pack(pady=(40, 6))
        self.end_text = Label(self.end, "", "body", wrap=620, justify="center", anchor="center")
        self.end_text.pack(padx=24)
        self.end_row = ctk.CTkFrame(self.end, fg_color="transparent")
        self.end_row.pack(pady=(18, 40))

        root = self.winfo_toplevel()
        for seq, fn in (("<space>", self.flip), ("<Right>", lambda: self.mark(True)),
                        ("<Left>", lambda: self.mark(False))):
            root.bind(seq, lambda e, fn=fn: self._key(fn), add="+")

    # ------------------------------------------------------------------ flow
    def start(self, terms: list[dict], reviewing: bool = False):
        if not reviewing:
            self.full = list(terms)
        self.cards = random.sample(terms, len(terms))
        self.missed, self.i, self.reviewing = [], 0, reviewing
        self.end.pack_forget()
        self.card.pack(fill="both", expand=True, pady=6)
        self.actions.pack(fill="x", pady=(8, 0))
        self._show()

    def _show(self):
        c = self.cards[self.i]
        self.flipped = False
        kind = "Reviewing missed cards" if self.reviewing else "Flashcards"
        self.count_l.configure(text=f"{kind} · card {self.i + 1} of {len(self.cards)}")
        self.prog.set(self.i / len(self.cards))
        self.card.configure(fg_color=T.SURFACE)
        self.side_l.configure(text="TERM")
        self.main_l.configure(text=c["term"], font=T.font("big"))
        self.src_l.configure(text="")
        self.hint_l.configure(text="Say the meaning to yourself, then click the card or press Space.")
        self.missed_b.pack_forget()
        self.got_b.pack_forget()
        self.flip_b.pack(side="top")

    def flip(self):
        if not self.cards or self.i >= len(self.cards) or not self.card.winfo_ismapped():
            return
        if self.flipped:
            self._show()
            return
        c = self.cards[self.i]
        self.flipped = True
        self.card.configure(fg_color=T.SURFACE_2)
        self.side_l.configure(text=f"DEFINITION · {c['term']}")
        self.main_l.configure(text=c["definition"], font=T.font("h2"))
        self.src_l.configure(text=f"From {c['source_ref']}" if c.get("source_ref") else "")
        self.hint_l.configure(text="Did you know it?   ← Missed it   ·   Got it →")
        self.flip_b.pack_forget()
        self.missed_b.pack(side="left", expand=True, anchor="e", padx=8)
        self.got_b.pack(side="left", expand=True, anchor="w", padx=8)

    def mark(self, knew: bool):
        if not self.flipped or self.i >= len(self.cards):
            return  # answer only after seeing the definition
        if not knew:
            self.missed.append(self.cards[self.i])
        self.i += 1
        if self.i < len(self.cards):
            self._show()
        else:
            self._finish()

    def _finish(self):
        self.prog.set(1)
        self.card.pack_forget()
        self.actions.pack_forget()
        self.end.pack(fill="both", expand=True, pady=6)
        n, missed = len(self.cards), list(self.missed)
        self.count_l.configure(text="Set finished")
        if not missed:
            self.end_title.configure(text="🌟 You knew every one!")
            self.end_text.configure(text=f"All {n} cards right. Shuffle them for another go, or go back to the list.")
        else:
            self.end_title.configure(text=f"You got {n - len(missed)} of {n}")
            self.end_text.configure(text=f"{len(missed)} card{'s' if len(missed) != 1 else ''} to go over again. "
                                         "Reviewing them now helps them stick.")
        for w in self.end_row.winfo_children():
            w.destroy()
        if missed:
            Btn(self.end_row, f"🔁 Review {len(missed)} missed", lambda: self.start(missed, reviewing=True),
                width=200).pack(side="left", padx=6)
        Btn(self.end_row, "🔀 Shuffle all again", lambda: self.start(self.full), "secondary" if missed else "primary",
            width=180).pack(side="left", padx=6)
        Btn(self.end_row, "Done", self.on_close, "ghost", width=90).pack(side="left", padx=6)

    def _key(self, fn):
        """Keyboard shortcuts only while the flashcards are on screen and no text field has focus."""
        if not self.winfo_exists() or not self.winfo_ismapped() or not self.is_active():
            return None
        focus = self.focus_get()
        if focus is not None and focus.winfo_class() in ("Entry", "Text"):
            return None
        fn()
        return "break"


def join_broken_lines(lines: list[str]) -> list[str]:
    """PDF text breaks sentences at the edge of the slide ("Automata, Computation" / "and Complexity").
    Join a line onto the one before when that one clearly hadn't finished."""
    out: list[str] = []
    for line in lines:
        if out and not BULLET_RE.match(line):
            prev = out[-1]
            unfinished = prev.endswith((",", "-", "(", "/", "&")) or prev.split()[-1].lower() in (
                "and", "or", "of", "the", "a", "an", "to", "in", "for", "with", "by", "on")
            labelled = re.match(r"^\S{1,12}:", line)  # "a: goes to…", "Step 2: …" start a new point
            continues = not labelled and (line[:1].islower() or line.split()[0].lower() in ("and", "or"))
            if (unfinished or continues) and not prev.endswith((".", ":", "?", "!")):
                out[-1] = f"{prev.rstrip('-') if prev.endswith('-') else prev + ' '}{line}".replace("  ", " ")
                continue
        out.append(line)
    return out


def tk_bind(widget, seq, fn):
    """Plain Tk bind on a CTk widget and every Tk widget it is built from."""
    stack = [widget]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        tk.Misc.bind(w, seq, fn, add="+")
