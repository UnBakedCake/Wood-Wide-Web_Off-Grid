"""One deck: summary, key terms, slides, questions and sharing (SUM-*, QGN-*, TTS-*, NET-03/12/13)."""
from __future__ import annotations

import re
import threading
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from ... import config
from ...services import pages
from ...services.prep import clean_for_model
from ...services.study import REF_RE
from ...services.textkit import BULLET_RE
from .. import theme as T
from ..widgets import (AudioBar, Btn, Card, Label, Option, Progress, Segmented, Switch, Textbox, confirm,
                       keyboardify, segmented_set, tip)

TABS = ["Summary", "Key terms", "Slides", "Questions", "Share"]
LENGTHS = {"Short": "short", "Medium": "medium", "Detailed": "detailed"}
SOURCE_TYPES = {"pptx": "PowerPoint", "pdf": "PDF", "docx": "Word", "pack": "Study pack"}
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
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))
        Btn(top, "✨ Find key terms", lambda: self.gen_terms(False)).pack(side="left")
        Btn(top, "↻ Regenerate", lambda: self.gen_terms(True), "ghost").pack(side="left", padx=8)
        self.terms_box = Textbox(f, height=380)
        self.terms_box.pack(fill="both", expand=True, pady=6)
        self.terms_box._textbox.tag_configure("term", font=T.font("h3"))
        AudioBar(f, self.app, lambda: self.terms_box.get("1.0", "end"), label="Read terms").pack(anchor="w")
        self._show_terms(self.core.repo.get_key_terms(self.deck_id))

    def _show_terms(self, terms):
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
        self.slides_note = Label(f, "", "small", wrap=760)
        self.slides_note.pack(anchor="w")
        if self.page_status == "missing":
            self.slides_note.configure(text="The original PDF has moved, so its pages can't be drawn — showing its "
                                            "text instead. Import the PDF again to see the pages.")
        self.slides_list = ctk.CTkScrollableFrame(f, fg_color="transparent")
        self.slides_list.pack(fill="both", expand=True, pady=6)
        self.slides_list.grid_columnconfigure(0, weight=1)
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x")
        labels = [c["slide_or_page"] for c in self.chunks] or ["—"]
        self.slide_pick = Option(row, labels, command=self.goto_slide, width=220)
        self.slide_pick.pack(side="left")
        AudioBar(row, self.app, self._one_slide_text, label="Read this slide").pack(side="left", padx=8)
        AudioBar(row, self.app, self._all_notes_text, on_sentence=self._reading_slide,
                 label="Read all").pack(side="right")
        if self.page_status == "ready":
            self.page_paths = self.core.pages.render(self.deck_id)  # cached: just lists the files
        elif self.page_status == "can_render":
            self.slides_note.configure(text="Drawing the PDF's pages… you can scroll and read while this runs.")
            self.app.run(f"pages-{self.deck_id}", self.core.pages.render, self.deck_id, progress=True,
                         on_done=self._pages_ready, on_error=self._pages_failed)
        self._render_slides()

    def _pages_ready(self, paths):
        if not self.winfo_exists():
            return
        self.page_paths, self.page_status = paths, "ready"
        self.slides_note.configure(text="")
        self._render_slides()

    def _pages_failed(self, msg):
        if self.winfo_exists():
            self.slides_note.configure(text="The PDF's pages couldn't be drawn, so here is its text.")
            if self.view_seg is not None:
                self.view_seg.pack_forget()
                self.view_seg = None
            self._render_slides()

    def _showing_pages(self) -> bool:
        return self.view_seg is not None and self.view_seg.get() == "Pages"

    def _render_slides(self, _result=None):
        for w in self.slides_list.winfo_children():
            w.destroy()
        self.slide_cards.clear()
        sums = self.core.repo.list_summaries(self.deck_id)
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
        card = Card(self.slides_list)
        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(head, text=c["slide_or_page"], font=T.font("small"), fg_color=T.SURFACE_2, corner_radius=10,
                     text_color=T.TEXT, padx=10, height=T.px(24)).pack(side="left")
        text = self._clean_text.get(c["slide_or_page"], c["text"]) or ""
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        title = lines[0] if len(lines) > 1 and len(lines[0].split()) <= 12 else ""
        body = lines[1:] if title else lines
        if title:
            Label(head, title, "h3", wrap=width - 120).pack(side="left", padx=10)

        page = pages.page_number(c["slide_or_page"])
        if self._showing_pages():
            path = self.page_paths.get(page)
            if path is not None:
                img = Image.open(path)
                w = min(width, round(T.px(380) * img.width / img.height))  # a whole page fits on screen
                pic = ctk.CTkImage(light_image=img, dark_image=img, size=(w, round(w * img.height / img.width)))
                ctk.CTkLabel(card, text="", image=pic).pack(padx=14, pady=(4, 8))
            else:
                Label(card, "Drawing this page…", "small").pack(anchor="w", padx=16, pady=8)
        elif body or not title:
            text = "\n".join(f"•  {BULLET_RE.sub('', l)}" for l in body) or "(no slide text)"
            Label(card, text, "body", wrap=width).pack(anchor="w", padx=18, pady=(2, 8))
        if in_short:
            Label(card, f"✨ In short: {in_short}", "body", color=accent_colour(), wrap=width).pack(
                anchor="w", padx=18, pady=(0, 8))
        if c.get("notes"):
            box = ctk.CTkFrame(card, fg_color=T.SURFACE_2, corner_radius=10)
            box.pack(fill="x", padx=14, pady=(0, 12))
            Label(box, "🗒 Speaker notes", "small").pack(anchor="w", padx=12, pady=(8, 0))
            Label(box, c["notes"], "body", wrap=width - 20).pack(anchor="w", padx=12, pady=(0, 10))
        else:
            ctk.CTkFrame(card, fg_color="transparent", height=4).pack()
        return card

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
        if c and c["slide_or_page"] in self.slide_cards:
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
        Label(c2, "On the Wood Wide Web (local network only)", "h3").pack(anchor="w", padx=18, pady=(14, 2))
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
                        ask_save_path(".json", "Wood Wide Web study pack", f"{self.deck['title']}{config.PACK_EXT}"),
                        "Study pack saved to {}")

    def save_png(self):
        """NET-13: the tree is the save file."""
        self._save_pack(self.core.packs.save_png,
                        ask_save_path(".png", "PNG", f"{self.deck['title']} — tree.png"),
                        "Saved. Anyone with Wood Wide Web can open this picture to get the deck: {}", 7000)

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
