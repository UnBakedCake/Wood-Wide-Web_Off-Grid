"""First run: plant a seed, name the tree, choose a display name (PRF-01). No account,
email or password is ever asked for (NFR-05)."""
from __future__ import annotations

import random

import customtkinter as ctk

from ..tree.render import Scene
from . import theme as T
from .restore import restore_backup
from .treeview import TreeView
from .widgets import Btn, Card, Label


class Onboarding(ctk.CTkFrame):
    def __init__(self, master, on_done):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = master
        self.on_done = on_done
        self.seed = random.SystemRandom().randrange(1, 2**31 - 1)
        self.grid_columnconfigure((0, 1), weight=1, uniform="o")
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(48, 20), pady=40)
        Label(left, "Welcome to Wood Wild Web", "h1").pack(anchor="w")
        Label(left, "Turn your own lecture files into summaries, audio and quizzes — all on this laptop. "
                    "No internet, no account, no cloud. Every right answer grows your tree.",
              wrap=460).pack(anchor="w", pady=(8, 24))
        card = Card(left)
        card.pack(fill="x")
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=22, pady=20)
        Label(inner, "Name your tree", "h3").pack(anchor="w")
        self.tree_name = ctk.CTkEntry(inner, font=T.font("body"), placeholder_text="e.g. Oakley")
        self.tree_name.pack(fill="x", pady=(4, 14))
        Label(inner, "Your display name", "h3").pack(anchor="w")
        Label(inner, "Only shown to classmates on your own network if you turn sharing on.", "small",
              wrap=420).pack(anchor="w")
        self.display = ctk.CTkEntry(inner, font=T.font("body"), placeholder_text="e.g. Sam")
        self.display.pack(fill="x", pady=(4, 18))
        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x")
        Btn(row, "🎲  Try another seed", self.reroll, "ghost").pack(side="left")
        Btn(row, "🌱  Plant my seed", self.plant).pack(side="right")
        self.err = Label(inner, "", "small", color=T.WRONG_FG)
        self.err.pack(anchor="w", pady=(8, 0))
        restore = Card(left)
        restore.pack(fill="x", pady=(14, 0))
        row2 = ctk.CTkFrame(restore, fg_color="transparent")
        row2.pack(fill="x", padx=22, pady=14)
        texts = ctk.CTkFrame(row2, fg_color="transparent")
        texts.pack(side="left", fill="x", expand=True)
        Label(texts, "Used Wood Wild Web before?", "h3").pack(anchor="w")
        Label(texts, "Bring back your tree, decks and progress from a backup file or a saved tree picture.",
              "small", wrap=300).pack(anchor="w")
        Btn(row2, "📥  Restore from backup…", lambda: restore_backup(self.app, self), "secondary").pack(
            side="right", padx=(10, 0))
        Label(left, "🔒 Your notes, AI model and progress stay in one folder on this device.", "small",
              wrap=460).pack(anchor="w", pady=(18, 0))

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(20, 48), pady=40)
        Label(right, "A preview of how your tree could grow", "h3").pack(anchor="w", pady=(0, 8))
        self.preview = TreeView(right, height=460)
        self.preview.pack(fill="both", expand=True)
        Label(right, "Every tree has its own random seed, so no two look the same.", "small").pack(anchor="w",
                                                                                                  pady=6)
        self._show_preview()
        self.tree_name.bind("<Return>", lambda e: self.display.focus_set())
        self.display.bind("<Return>", lambda e: self.plant())
        self.after(200, self.tree_name.focus_set)

    def _show_preview(self):
        self.preview.set_scene(Scene(self.seed, 320, "Healthy", 4, ["bg_day", "ground_grass", "pal_forest"]))

    def reroll(self):
        self.seed = random.SystemRandom().randrange(1, 2**31 - 1)
        self._show_preview()

    def plant(self):
        name = self.tree_name.get().strip()
        who = self.display.get().strip()
        if not name or not who:
            self.err.configure(text="⚠ Please give your tree a name and choose a display name.")
            return
        self.app.core.economy.plant(name[:40], who[:40], seed=self.seed)
        self.on_done()
