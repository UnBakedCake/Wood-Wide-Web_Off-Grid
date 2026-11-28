"""One deck: summary, key terms, slides, questions and sharing (SUM-*, QGN-*, TTS-*, NET-03/12/13)."""
from __future__ import annotations

import re
import threading
from pathlib import Path

import customtkinter as ctk

from ...services.study import REF_RE
from .. import theme as T
from ..widgets import (AudioBar, Btn, Card, Label, Option, Progress, Segmented, Switch, Textbox, confirm,
                       keyboardify, segmented_set)

TABS = ["Summary", "Key terms", "Slides", "Questions", "Share"]
LENGTHS = {"Short": "short", "Medium": "medium", "Detailed": "detailed"}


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
        Btn(head, "❓ Quiz this deck", self._quiz).pack(side="right")
        src = {"pptx": "PowerPoint", "pdf": "PDF", "docx": "Word", "pack": "Study pack"}.get(self.deck["source_type"])
        Label(self, f"🏷 {self.deck['subject']}  ·  {src}: {self.deck['source_name'] or ''}", "small").pack(
            anchor="w", padx=28)

        self.tabbar = Segmented(self, TABS, command=self.select)
        self.tabbar.pack(anchor="w", padx=24, pady=(10, 6))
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
            builder = {"Summary": self._build_summary, "Key terms": self._build_terms, "Slides": self._build_slides,
                       "Questions": self._build_questions, "Share": self._build_share}[name]
            f = ctk.CTkFrame(self.body, fg_color="transparent")
            f.grid(row=0, column=0, sticky="nsew")
            self.tabs[name] = f
            builder(f)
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
        self.regen_b = Btn(top, "↻ Regenerate", lambda: self.generate_summary(True), "ghost")
        self.regen_b.pack(side="left")
        Btn(top, "⬇ Export text", self.export_summary, "ghost").pack(side="right")
        Btn(top, "🎧 Export audio", self.export_audio, "ghost").pack(side="right", padx=6)
        self.sum_status = Label(f, "", "small")
        self.sum_status.pack(anchor="w")
        self.sum_box = Textbox(f, height=360)
        self.sum_box.pack(fill="both", expand=True, pady=6)
        tb = self.sum_box._textbox
        tb.configure(spacing3=T.px(8), spacing1=T.px(2))  # breathing room between bullets
        tb.tag_configure("reading", background=T.resolve(T.SURFACE_2), underline=True)
        tb.tag_configure("link", foreground=T.resolve(T.PRIMARY) if T.resolve(T.BG) != "#1B211D" else "#8fd19e",
                         underline=True)
        tb.tag_bind("link", "<Enter>", lambda e: tb.configure(cursor="hand2"))
        tb.tag_bind("link", "<Leave>", lambda e: tb.configure(cursor=""))
        bottom = ctk.CTkFrame(f, fg_color="transparent")
        bottom.pack(fill="x")
        self.sum_audio = AudioBar(bottom, self.app, self._summary_text, on_sentence=self._highlight,
                                  label="Read summary")
        self.sum_audio.pack(side="left")
        self.jump = Option(bottom, ["Jump to source…"], command=self._jump, width=200)
        self.jump.pack(side="right")
        self._show_summary()

    def _length(self):
        return LENGTHS[self.len_seg.get() or "Short"]

    def _summary_text(self):
        return self.sum_box.get("1.0", "end").strip()

    def _set_summary(self, text, final=True):
        tb = self.sum_box._textbox
        self.sum_box.configure(state="normal")
        self.sum_box.delete("1.0", "end")
        self.sum_box.insert("1.0", text)
        refs = []
        if final:
            for m in REF_RE.finditer(text):  # SUM-08: bullets link back to their slide/page
                start = f"1.0+{m.start()}c"
                end = f"1.0+{m.end()}c"
                tag = f"ref{m.start()}"
                tb.tag_add("link", start, end)
                tb.tag_add(tag, start, end)
                ref = m.group(1).split(",")[0].strip()
                tb.tag_bind(tag, "<Button-1>", lambda e, r=ref: self.goto_slide(r))
                for r in m.group(1).split(","):
                    if r.strip() not in refs:
                        refs.append(r.strip())
        self.jump.configure(values=["Jump to source…"] + refs)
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
        else:
            self._set_summary("No summary yet. Press “Summarise” — it runs on this laptop and takes a few seconds.")
            self.sum_status.configure(text="")
            self.gen_b.configure(state="normal")

    def generate_summary(self, regenerate):
        length = self._length()
        if regenerate and self.core.repo.get_summary(self.deck_id, f"deck:{length}"):
            if not confirm(self, "Regenerate summary?", "This replaces the saved summary with a new one.",
                           ok="Regenerate"):
                return
        self._set_summary("", final=False)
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
                self.sum_status.configure(text="⚠ The local AI got stuck on this lecture, so this summary was made by "
                                               "the offline summariser. Try Regenerate to ask the AI again.")
                return
            self.sum_status.configure(text={"ai": "✔ Summary written by the local AI and saved.",
                                            "fallback": ("✔ " + ("New version" if regenerate else "Summary") + " saved — key sentences picked "
                                                         "from your slides by the offline summariser. Start Ollama "
                                                         "for AI-written summaries.")}
                                      .get(res["engine"], "✔ Saved summary."))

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

    def _highlight(self, i, sentence):
        """TTS-08: highlight the sentence being read."""
        tb = self.sum_box._textbox
        tb.tag_remove("reading", "1.0", "end")
        if i < 0 or not sentence:
            return
        key = sentence[: min(40, len(sentence))]
        idx = tb.search(key, "1.0", "end")
        if idx:
            tb.tag_add("reading", idx, f"{idx}+{len(sentence)}c")
            tb.see(idx)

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
        path = ctk.filedialog.asksaveasfilename(defaultextension=".wav", filetypes=[("WAV audio", "*.wav")],
                                                initialfile=f"{self.deck['title']} summary.wav")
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
        self.app.run(f"terms-{self.deck_id}", self.core.study.key_terms, self.deck_id, regenerate,
                     on_done=self._show_terms)
        self.app.jobs.get(f"terms-{self.deck_id}", {}).update(msg="Finding key terms…")

    # ================================================================ Slides
    def _build_slides(self, f):
        chunks = self.core.repo.get_chunks(self.deck_id)
        self.chunks = chunks
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", pady=(4, 8))
        Btn(top, "✨ Summarise each slide", self.gen_parts).pack(side="left")
        Label(top, f"{len(chunks)} slides/pages", "small").pack(side="left", padx=10)
        self.slides_box = Textbox(f, height=360)
        self.slides_box.pack(fill="both", expand=True, pady=6)
        tb = self.slides_box._textbox
        tb.tag_configure("head", font=T.font("h3"), spacing1=10)
        tb.tag_configure("notes", foreground=T.resolve(T.MUTED), lmargin1=18, lmargin2=18)
        tb.tag_configure("part", foreground=T.resolve(T.PRIMARY) if ctk.get_appearance_mode() == "Light"
                         else "#9fdcae", lmargin1=18, lmargin2=18)
        tb.tag_configure("reading", background=T.resolve(T.SURFACE_2))
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x")
        labels = [c["slide_or_page"] for c in chunks] or ["—"]
        self.slide_pick = Option(row, labels, width=220)
        self.slide_pick.pack(side="left")
        AudioBar(row, self.app, self._one_slide_text, label="Read this slide").pack(side="left", padx=8)
        AudioBar(row, self.app, self._all_notes_text, on_sentence=self._slide_highlight,
                 label="Read all").pack(side="right")
        self._render_slides(self.core.repo.list_summaries(self.deck_id))

    def _render_slides(self, sums):
        tb = self.slides_box
        tb.configure(state="normal")
        tb.delete("1.0", "end")
        for c in self.chunks:
            lab = c["slide_or_page"]
            tb._textbox.mark_set(f"s::{lab}", "end-1c")
            tb._textbox.mark_gravity(f"s::{lab}", "left")
            tb.insert("end", f"{lab}\n", "head")
            part = sums.get(f"part:{lab}")
            if part:
                tb.insert("end", f"In short: {part}\n", "part")
            tb.insert("end", (c["text"] or "(no slide text)") + "\n")
            if c["notes"]:
                tb.insert("end", f"🗒 Speaker notes: {c['notes']}\n", "notes")
        tb.configure(state="disabled")

    def _one_slide_text(self):
        lab = self.slide_pick.get()
        c = next((c for c in self.chunks if c["slide_or_page"] == lab), None)
        return f"{lab}. {c['text']} {c['notes']}" if c else ""

    def _all_notes_text(self):
        return "\n".join(f"{c['slide_or_page']}. {c['text']}\n{c['notes']}" for c in self.chunks)

    def _slide_highlight(self, i, s):
        tb = self.slides_box._textbox
        tb.tag_remove("reading", "1.0", "end")
        if i >= 0 and s:
            idx = tb.search(s[:40], "1.0", "end")
            if idx:
                tb.tag_add("reading", idx, f"{idx}+{len(s)}c")
                tb.see(idx)

    def goto_slide(self, label):
        self.select("Slides")
        label = label.strip()
        mark = f"s::{label}"
        tb = self.slides_box._textbox
        if mark not in tb.mark_names():
            base = re.sub(r"\s*\(part \d+\)", "", label)
            cand = [m for m in tb.mark_names() if m.startswith("s::") and m[3:].startswith(base)]
            if not cand:
                return
            mark = cand[0]
        tb.see("end")
        tb.see(mark)
        try:
            self.slide_pick.set(mark[3:])
        except Exception:  # noqa: BLE001
            pass

    def gen_parts(self):
        self.app.run(f"parts-{self.deck_id}", self.core.study.part_summaries, self.deck_id, progress=True,
                     on_done=lambda _r: self._render_slides(self.core.repo.list_summaries(self.deck_id)))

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
        self.flag_b = Btn(top, "↻ Replace flagged", self.replace_flagged, "ghost")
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
        diff = {"easy": "🟢 easy", "medium": "🟡 medium", "hard": "🔴 hard"}.get(q["difficulty"], q["difficulty"])
        gen = {"ai": "AI", "fallback": "offline", "pack": "shared"}.get(q["generator"], q["generator"])
        flag = "🚩 FLAGGED (hidden from quizzes) · " if q["flagged"] else ""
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
            segmented_set(self.count_seg, str(n)) if str(n) in ("5", "10", "20") else None
            self.count_seg.set(str(n))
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
        Btn(row, "💾 Save study pack (.json)", self.save_json, "secondary").pack(side="left", padx=4)
        Btn(row, "🌳 Save as tree picture (.png)", self.save_png, "secondary").pack(side="left", padx=4)

        c2 = Card(f)
        c2.pack(fill="x", pady=6)
        Label(c2, "On the Wood Wide Web (local network only)", "h3").pack(anchor="w", padx=18, pady=(14, 2))
        self.offer_var = ctk.BooleanVar(value=self.deck_id in net.offered_decks())
        Switch(c2, "Let nearby classmates pull this deck", command=self._offer, variable=self.offer_var).pack(
            anchor="w", padx=18, pady=8)
        row2 = ctk.CTkFrame(c2, fg_color="transparent")
        row2.pack(fill="x", padx=14, pady=(0, 14))
        self.peer_pick = Option(row2, ["No classmates found yet"], width=260)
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

    def save_json(self):
        path = ctk.filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Study pack", "*.json")],
                                                initialfile=f"{self.deck['title']}.json")
        if path:
            def work():
                return self.core.packs.save_json(self.core.packs.build(self.deck_id, self._src()), path)
            self.app.run("pack", work, on_done=lambda p: self.app.toast.show(f"Study pack saved to {p}", "ok"))

    def save_png(self):
        """NET-13: the tree is the save file."""
        path = ctk.filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")],
                                                initialfile=f"{self.deck['title']} — tree.png")
        if path:
            def work():
                return self.core.packs.save_png(self.core.packs.build(self.deck_id, self._src()), path)
            self.app.run("pack-png", work, on_done=lambda p: self.app.toast.show(
                f"Saved. Anyone with Wood Wide Web can open this picture to get the deck: {p}", "ok", 7000))

    def _offer(self):
        self.core.network.set_offered(self.deck_id, bool(self.offer_var.get()))

    def _refresh_peers(self):
        self.peers = self.core.network.peer_list()
        names = [f"{p['name']} · {p['stage']} ({p['address']})" for p in self.peers] or ["No classmates found yet"]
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
