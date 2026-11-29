"""Quiz: one question at a time with instant feedback and a growing tree (QZ-*, TREE-03)."""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk

from ...services import economy as eco
from ...workers import FriendlyError
from .. import theme as T
from ..treeview import TreeView
from ... import config
from ...services import sfx
from ..widgets import Btn, Card, Label, Option, Segmented, confirm, keyboardify, segmented_set

KEYS = "ABCD"
MODES = {"One deck": "deck", "Review mistakes": "review", "Mixed": "mixed"}


class OptionButton(ctk.CTkFrame):
    """A wrapping, keyboard-focusable answer option."""

    def __init__(self, master, index, command):
        super().__init__(master, fg_color=T.SURFACE, corner_radius=12, border_width=2, border_color=T.BORDER)
        self.index, self.command = index, command
        self.grid_columnconfigure(1, weight=1)
        self.key = ctk.CTkLabel(self, text=f"{index + 1}·{KEYS[index]}", font=T.font("h3"), width=T.px(46),
                                text_color=T.MUTED)
        self.key.grid(row=0, column=0, padx=(12, 6), pady=10, sticky="n")
        self.text = ctk.CTkLabel(self, text="", font=T.font("option"), text_color=T.TEXT, justify="left",
                                 anchor="w", wraplength=T.px(560))
        self.text.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=10)
        self.mark = ctk.CTkLabel(self, text="", font=T.font("h3"), width=T.px(120), anchor="e")
        self.mark.grid(row=0, column=2, padx=12)
        self.enabled = True
        for w in (self, self.key, self.text, self.mark, self.text._label, self.key._label):
            w.bind("<Button-1>", lambda e: self.click())
        self.configure(cursor="hand2")
        self._canvas.configure(takefocus=1)
        self._canvas.bind("<Return>", lambda e: (self.click(), "break")[1])
        self._canvas.bind("<space>", lambda e: (self.click(), "break")[1])
        self._canvas.bind("<FocusIn>", lambda e: self.configure(border_color=T.FOCUS))
        self._canvas.bind("<FocusOut>", lambda e: self.configure(border_color=self._border))
        self._border = T.BORDER
        self._www_kb = True

    def click(self):
        if self.enabled:
            self.command(self.index)

    def set(self, text):
        self.text.configure(text=text, text_color=T.TEXT)
        self.mark.configure(text="")
        self._border = T.BORDER
        self.configure(fg_color=T.SURFACE, border_color=T.BORDER)
        self.enabled = True

    def show_result(self, state):
        """Feedback uses an icon and words as well as colour (QZ-04)."""
        self.enabled = False
        if state == "correct":
            self.configure(fg_color=T.CORRECT_BG, border_color=T.CORRECT_FG)
            self._border = T.CORRECT_FG
            self.text.configure(text_color=T.CORRECT_FG)
            self.mark.configure(text="✔ Correct", text_color=T.CORRECT_FG)
        elif state == "wrong":
            self.configure(fg_color=T.WRONG_BG, border_color=T.WRONG_FG)
            self._border = T.WRONG_FG
            self.text.configure(text_color=T.WRONG_FG)
            self.mark.configure(text="✘ Your answer", text_color=T.WRONG_FG)
        else:
            self.text.configure(text_color=T.MUTED)


class QuizScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.session = None
        self._skip_prompt = False
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=1)
        self.left = ctk.CTkFrame(self, fg_color="transparent")
        self.left.grid(row=0, column=0, sticky="nsew", padx=(24, 10), pady=18)
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 20), pady=18)
        self.tree = TreeView(right, height=420)
        self.tree.pack(fill="both", expand=True)
        self.tree_info = Label(right, "", "body")
        self.tree_info.pack(anchor="w", pady=(8, 0))
        self.session_info = Label(right, "", "small", wrap=380)
        self.session_info.pack(anchor="w")
        self.views: dict[str, ctk.CTkFrame] = {}
        self._build_setup()
        self._build_question()
        self._build_end()
        self._show_view("setup")

    def _show_view(self, name):
        for k, v in self.views.items():
            if k == name:
                v.pack(fill="both", expand=True)
            else:
                v.pack_forget()
        self.view = name

    def on_show(self):
        self._refresh_tree()
        if self.view == "setup":
            self._refresh_setup()
            self.after(150, self._prompt_if_no_questions)

    # ------------------------------------------------- no questions yet
    def _generating(self, deck_id) -> bool:
        return f"questions-{deck_id}" in self.app.jobs

    def _prompt_if_no_questions(self):
        """Opening the quiz with nothing to answer: offer to write questions first."""
        if self._skip_prompt or self.app.current != "quiz" or self.view != "setup":
            self._skip_prompt = False
            return
        decks = self.app.core.repo.list_decks()
        if any(d["question_count"] for d in decks) or any(self._generating(d["id"]) for d in decks):
            return
        if not decks:
            if confirm(self, "Import a lecture first",
                       "Quizzes are made from your lectures. Import a PowerPoint, PDF or Word file in the Library, "
                       "then come back here.", ok="Go to Library", cancel="Not now"):
                self.app.show("library")
            return
        self.offer_questions(max(decks, key=lambda d: d["id"])["id"])

    def offer_questions(self, deck_id, n: int = 10) -> bool:
        """Ask before writing questions for a deck that has none, then start the quiz when they're ready."""
        if self._generating(deck_id):
            self.app.toast.show("Questions for this deck are still being written — the quiz starts when they're "
                                "ready.", "info")
            return False
        title = self.app.core.repo.get_deck(deck_id)["title"]
        if not confirm(self, "Generate questions first?",
                       f"“{title}” doesn't have any questions yet. Write {n} now? It runs on this laptop, and you "
                       "can keep studying while it works — the quiz starts when they're ready.",
                       ok="Generate questions", cancel="Not now"):
            return False
        post = self.app.workers.post

        def progress(frac, msg):
            post(lambda: self.winfo_exists() and self.view == "setup" and self.setup_info.configure(
                text=f"✨ {msg}"))

        def done(res):
            self._refresh_setup()
            if self.app.current == "quiz" and self.view == "setup":
                self.start_for_deck(deck_id)
            else:
                self.app.toast.show(f"{res['count']} questions are ready for “{title}”. Open Quiz to start.", "ok")

        self.setup_info.configure(text="✨ Writing questions…")
        self.app.run(f"questions-{deck_id}", self.app.core.study.generate_questions, deck_id, n,
                     progress=progress, on_done=done)
        return True

    def _refresh_tree(self, animate_from=None):
        st = self.app.refresh_status()
        scene = self.app.tree_scene(st)
        if animate_from is not None:
            self.tree.grow(scene, animate_from)
        else:
            self.tree.set_scene(scene)
        nxt = eco.next_stage(st.growth_points)
        self.tree_info.configure(text=f"{eco.HEALTH_ICONS[st.health]} {st.name} · {st.stage_name}"
                                      + (f" · {nxt[1]} pts to {nxt[0]}" if nxt else ""))

    # ================================================================ setup
    def _build_setup(self):
        v = ctk.CTkFrame(self.left, fg_color="transparent")
        self.views["setup"] = v
        Label(v, "Questions are stored on your laptop, so quizzes are instant and work without the AI.",
              "small", wrap=620).pack(anchor="w", pady=(0, 12))
        c = Card(v)
        c.pack(fill="x")
        Label(c, "What to practise", "h3").pack(anchor="w", padx=18, pady=(14, 4))
        self.mode_seg = Segmented(c, list(MODES), command=lambda _v: self._refresh_setup())
        self.mode_seg.pack(anchor="w", padx=18)
        segmented_set(self.mode_seg, "One deck")
        self.pick_row = ctk.CTkFrame(c, fg_color="transparent")
        self.pick_row.pack(fill="x", padx=18, pady=10)
        self.deck_label = Label(self.pick_row, "Deck:", "body")
        self.deck_label.pack(side="left")
        self.deck_menu = Option(self.pick_row, ["—"], width=360)
        self.deck_menu.pack(side="left", padx=8)
        Label(c, "How many questions", "h3").pack(anchor="w", padx=18, pady=(6, 4))
        self.n_seg = Segmented(c, ["5", "10", "20"])
        self.n_seg.pack(anchor="w", padx=18)
        segmented_set(self.n_seg, "5")
        self.setup_info = Label(c, "", "small", wrap=600)
        self.setup_info.pack(anchor="w", padx=18, pady=(10, 4))
        Btn(c, "▶  Start quiz", self.start).pack(anchor="w", padx=18, pady=(6, 18))
        Label(v, "Keyboard: 1–4 or A–D to answer · Enter for next · R to read aloud", "small").pack(anchor="w",
                                                                                                   pady=10)

    def _refresh_setup(self):
        mode = MODES[self.mode_seg.get() or "One deck"]
        repo = self.app.core.repo
        all_decks = repo.list_decks()
        decks = [d for d in all_decks if d["question_count"]]
        self._deck_map = {f"{d['title']} ({d['question_count']} q)": d["id"] for d in decks}
        # decks without questions are listed too: picking one offers to write its questions
        self._empty_decks = {f"{d['title']} (no questions yet)": d["id"] for d in all_decks if not d["question_count"]}
        if mode == "mixed":
            self.deck_label.configure(text="Subject:")
            vals = ["All decks"] + sorted({d["subject"] for d in decks})
        elif mode == "review":
            self.deck_label.configure(text="From:")
            vals = ["All decks"] + list(self._deck_map)
        else:
            self.deck_label.configure(text="Deck:")
            vals = list(self._deck_map) + list(self._empty_decks) or ["No decks yet — import one in the Library"]
        cur = self.deck_menu.get()
        self.deck_menu.configure(values=vals)
        self.deck_menu.set(cur if cur in vals else vals[0])
        mistakes = len(repo.mistake_question_ids())
        due = repo.db.scalar("SELECT COUNT(*) FROM questions WHERE flagged=0 AND due_at<=?", (repo.now(),), 0)
        self.setup_info.configure(text=(f"📅 {due} question(s) due for review (spaced repetition). "
                                        f"{mistakes} previous mistake(s) to review.") if decks else
                                  "No questions yet. Pick a deck and press Start — you'll be offered to write "
                                  "some first.")

    def start_for_deck(self, deck_id):
        self._skip_prompt = True  # this deck gets its own prompt below if it has no questions
        segmented_set(self.mode_seg, "One deck")
        self._refresh_setup()
        for label, did in self._deck_map.items():
            if did == deck_id:
                self.deck_menu.set(label)
                self.start()
                return
        self.offer_questions(deck_id)

    def start(self):
        mode = MODES[self.mode_seg.get() or "One deck"]
        choice = self.deck_menu.get()
        n = int(self.n_seg.get() or 5)
        try:
            if mode == "deck":
                if choice in self._empty_decks:
                    self.offer_questions(self._empty_decks[choice])
                    return
                if choice not in self._deck_map:
                    raise FriendlyError("Import a lecture in the Library first, then generate its questions.")
                self.session = self.app.core.quiz.start("deck", self._deck_map[choice], n=n)
            elif mode == "review":
                self.session = self.app.core.quiz.start("review", self._deck_map.get(choice), n=n)
            else:
                self.session = self.app.core.quiz.start("mixed", subject=None if choice == "All decks" else choice,
                                                        n=n)
        except FriendlyError as exc:
            self.app.toast.show(str(exc), "info")
            return
        self._show_view("question")
        self._render_question()

    # ============================================================= question
    def _build_question(self):
        v = ctk.CTkFrame(self.left, fg_color="transparent")
        self.views["question"] = v
        top = ctk.CTkFrame(v, fg_color="transparent")
        top.pack(fill="x")
        self.q_progress = Label(top, "", "small")
        self.q_progress.pack(side="left")
        self.q_score = Label(top, "", "small")
        self.q_score.pack(side="right")
        self.q_bar = ctk.CTkProgressBar(v, progress_color=T.PRIMARY, fg_color=T.SURFACE_2)
        self.q_bar.pack(fill="x", pady=(4, 10))
        self.q_meta = Label(v, "", "small")
        self.q_meta.pack(anchor="w")
        self.q_stem = Label(v, "", "h2", wrap=640)
        self.q_stem.pack(anchor="w", pady=(4, 12), fill="x")
        self.opts = [OptionButton(v, i, self.answer) for i in range(4)]
        for o in self.opts:
            o.pack(fill="x", pady=4)
        self.feedback = Card(v)
        self.fb_title = Label(self.feedback, "", "h2")
        self.fb_title.pack(anchor="w", padx=16, pady=(12, 0))
        self.fb_text = Label(self.feedback, "", "body", wrap=620)
        self.fb_text.pack(anchor="w", padx=16, pady=(2, 4))
        self.fb_source = Btn(self.feedback, "", self._view_source, "ghost")
        self.fb_source.pack(anchor="w", padx=16, pady=(0, 12))
        row = ctk.CTkFrame(v, fg_color="transparent")
        row.pack(fill="x", pady=8, side="bottom")
        self.next_b = Btn(row, "Next  ⏎", self.next)
        self.next_b.pack(side="right")
        Btn(row, "🔊 Read aloud (R)", self.read_aloud, "secondary").pack(side="left")
        Btn(row, "🚩 Flag question", self.flag, "ghost").pack(side="left", padx=6)
        Btn(row, "End quiz", self.end, "ghost").pack(side="left")

    def _render_question(self):
        s = self.session
        p = s.current
        q = p.question
        self.q_progress.configure(text=f"{s.title} · Question {s.index + 1} of {s.total}")
        self.q_score.configure(text=f"✔ {s.correct_count} right · +{s.acorns} acorns · streak {s.streak}")
        self.q_bar.set(s.index / max(1, s.total))
        diff = q["difficulty"].capitalize()
        self.q_meta.configure(text=f"{diff} · Leitner box {q['leitner_box']}")
        self.q_stem.configure(text=q["stem"])
        for i, o in enumerate(self.opts):
            o.set(p.options[i])
        self.feedback.pack_forget()
        self.next_b.configure(state="disabled")
        self.session_info.configure(text="")
        self.opts[0]._canvas.focus_set()

    def answer(self, i):
        s = self.session
        if s is None or s.answered:
            return
        before = self.app.core.repo.get_tree()["growth_points"]
        res = s.answer(i)  # instant, no AI (NFR-09)
        for j, o in enumerate(self.opts):
            o.show_result("correct" if j == res.correct_display else ("wrong" if j == i else "dim"))
        if res.correct:
            extra = " · streak bonus +3!" if res.streak_bonus else ""
            self.fb_title.configure(text=f"✔ Correct!  +{res.acorns} acorns{extra}", text_color=T.CORRECT_FG)
            self.feedback.configure(fg_color=T.CORRECT_BG)
            self._refresh_tree(animate_from=before)
            self.after(300, lambda: self.tree.drop_acorns(res.acorns))
        else:
            self.fb_title.configure(text=f"✘ Not quite. The answer is: {res.correct_text}", text_color=T.WRONG_FG)
            self.feedback.configure(fg_color=T.WRONG_BG)

            # Calculate how many questions have been answered incorrectly
            incorrect_count = (s.index + 1) - s.correct_count

            # Calculate the thresholds based on total quiz questions
            first_threshold = s.total * 0.3
            second_threshold = s.total * 0.6

            if incorrect_count <= first_threshold:
                clip = config.ASSETS_DIR / "easter" / "better_luck_next_time.mp3"
            elif incorrect_count <= second_threshold:
                clip = config.ASSETS_DIR / "easter" / "so_close.mp3"
            else:
                clip = config.ASSETS_DIR / "easter" / "that_is_wrong.mp3"
            sfx.play(clip)

            self._refresh_tree()
        self.fb_text.configure(text=res.explanation)
        self.fb_source.configure(text=f"📄 Source: {res.source_ref or 'unknown'} — view it")
        self.feedback.pack(fill="x", pady=8, after=self.opts[-1])
        self.q_score.configure(text=f"✔ {s.correct_count} right · +{s.acorns} acorns · streak {s.streak}")
        self.next_b.configure(state="normal", text="Next  ⏎" if s.has_next() else "Finish  ⏎")
        self.next_b._canvas.focus_set()
        keyboardify(self.feedback)

    def next(self):
        s = self.session
        if s is None or not s.answered:
            return
        self.app.core.tts.stop()
        if s.has_next():
            s.next()
            self._render_question()
        else:
            self.end()

    def read_aloud(self):
        """QZ-11: read the question and options aloud."""
        s = self.session
        if not s or not s.current:
            return
        p = s.current
        text = p.question["stem"] + ". " + " ".join(f"Option {KEYS[i]}: {o}." for i, o in enumerate(p.options))
        if s.answered:
            text += f" The answer is {p.question['options'][p.question['correct_index']]}. {p.question['explanation']}"
        self.app.speak(text)

    def flag(self):
        s = self.session
        if s and s.current:
            self.app.core.repo.set_flag(s.current.question["id"], True)
            self.app.toast.show("Flagged — it's hidden from future quizzes. Replace it from the deck's Questions tab.")

    def _view_source(self):
        s = self.session
        if s and s.current:
            ref = s.current.question["source_ref"]
            lib = self.app.screen("library")
            self.app.show("library")
            lib.open_deck(s.current.question["deck_id"])
            lib.deck_view.goto_slide(ref)

    def on_key(self, event):
        """QZ-05: 1-4 or A-D to answer, Enter for next, R to read aloud."""
        if self.view != "question" or self.session is None:
            if self.view == "end" and event.keysym in ("Return", "KP_Enter"):
                self.back_to_setup()
            return
        k = event.keysym
        if event.state & 0x8 or event.state & 0x4:  # Command/Control held: leave shortcuts alone
            return
        if not self.session.answered:
            if k in ("1", "2", "3", "4"):
                self.answer(int(k) - 1)
                return "break"
            if k.upper() in KEYS and len(k) == 1:
                self.answer(KEYS.index(k.upper()))
                return "break"
        elif k in ("Return", "KP_Enter") and not isinstance(self.focus_get(), tk.Canvas):
            self.next()
            return "break"
        if k.lower() == "r" and len(k) == 1:
            self.read_aloud()

    # ================================================================= end
    def _build_end(self):
        v = ctk.CTkScrollableFrame(self.left, fg_color="transparent")
        self.views["end"] = v
        Label(v, "🎉 Quiz complete", "h1").pack(anchor="w")
        self.end_score = Label(v, "", "big")
        self.end_score.pack(anchor="w", pady=(6, 0))
        self.end_stats = Label(v, "", "body", wrap=620)
        self.end_stats.pack(anchor="w", pady=(4, 12))
        row = ctk.CTkFrame(v, fg_color="transparent")
        row.pack(fill="x", pady=(0, 10))
        Btn(row, "↻ Another quiz", self.back_to_setup).pack(side="left")
        Btn(row, "🔁 Review mistakes", self.review_now, "secondary").pack(side="left", padx=6)
        Btn(row, "🌳 See my tree", lambda: self.app.show("tree"), "ghost").pack(side="left")
        self.end_wrong_title = Label(v, "", "h3")
        self.end_wrong_title.pack(anchor="w", pady=(8, 4))
        self.end_wrong = ctk.CTkFrame(v, fg_color="transparent")
        self.end_wrong.pack(fill="x")

    def end(self):
        s = self.session
        if not s:
            return
        self.app.core.tts.stop()
        before_gp = self.app.core.repo.get_tree()["growth_points"]
        summary = s.finish()
        if summary.all_wrong:
            self._chop_down(summary)
            return
        self._show_view("end")
        pct = 100 * summary.correct / summary.total if summary.total else 0
        self.end_score.configure(text=f"{summary.correct} / {summary.total}  ({pct:.0f}%)")
        stage = (f"Your tree grew from {summary.stage_before} to {summary.stage_after}!"
                 if summary.stage_before != summary.stage_after else f"Your tree is a {summary.stage_after}.")
        self.end_stats.configure(text=f"🌰 {summary.acorns} acorns earned (including bonuses)\n"
                                      f"+{summary.growth} growth points  ·  +{summary.water_added:.0f} water from "
                                      f"studying\n{stage}")
        for w in self.end_wrong.winfo_children():
            w.destroy()
        if summary.wrong:
            self.end_wrong_title.configure(text=f"Questions to look at again ({len(summary.wrong)})")
            for w in summary.wrong:
                c = Card(self.end_wrong)
                c.pack(fill="x", pady=4)
                Label(c, w["stem"], "body", wrap=600).pack(anchor="w", padx=14, pady=(10, 2))
                Label(c, f"✘ You said: {w['your_answer']}", "small", color=T.WRONG_FG, wrap=600).pack(anchor="w",
                                                                                                    padx=14)
                Label(c, f"✔ Answer: {w['correct_answer']} — {w['explanation']} ({w['source_ref']})", "small",
                      color=T.CORRECT_FG, wrap=600).pack(anchor="w", padx=14, pady=(0, 10))
        else:
            self.end_wrong_title.configure(text="No mistakes — brilliant!" if summary.total else "")
        self._refresh_tree(animate_from=max(0, before_gp - summary.growth) if summary.growth else None)
        if summary.acorns:
            self.after(500, lambda: self.tree.drop_acorns(min(8, summary.acorns)))
        keyboardify(self.views["end"])
        self.session = None
        if self.app.core.network.server:
            self.app.core.network.refresh_advert()

    def _chop_down(self, summary):
        self._show_view("end")
        self.end_score.configure(text=f"0 / {summary.total}  (0%)")
        self.end_stats.configure(text="Not one right answer… you hear footsteps, and the swing of an axe.")
        self.end_wrong_title.configure(text="")
        for w in self.end_wrong.winfo_children():
            w.destroy()
        self.session = None
        before = self.app.tree_scene()
        self.app.core.economy.chop_down()
        after = self.app.tree_scene()

        def done():
            self._refresh_tree()
            self.end_stats.configure(text="Siobhan North chopped your tree down!\n"
                                          "It starts again from a seed. Your acorns and decorations are safe.\n"
                                          "The questions you missed are waiting in Review mistakes.")
            self.app.toast.show("Timber! Your tree was chopped down. Get a question right to start it growing "
                                "again.", "info", 6000)

        self.tree.chop_down(before, after, done)
        keyboardify(self.views["end"])
        if self.app.core.network.server:
            self.app.core.network.refresh_advert()

    def back_to_setup(self):
        self._show_view("setup")
        self._refresh_setup()

    def review_now(self):
        segmented_set(self.mode_seg, "Review mistakes")
        self._refresh_setup()
        self.deck_menu.set("All decks")
        self.start()
