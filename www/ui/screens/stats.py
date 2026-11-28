"""Stats: questions answered, accuracy, study days, acorns, tree age and a chart (PRF-02, PRF-03)."""
from __future__ import annotations

import datetime as dt
import tkinter as tk

import customtkinter as ctk

from .. import theme as T
from ..widgets import Card, Label


class StatsScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True, padx=14, pady=10)
        Label(self.scroll, "Stats", "h1").pack(anchor="w", padx=10, pady=(8, 8))
        self.tiles = ctk.CTkFrame(self.scroll, fg_color="transparent")
        self.tiles.pack(fill="x", padx=4)
        chart_card = Card(self.scroll)
        chart_card.pack(fill="x", padx=10, pady=10)
        Label(chart_card, "Questions answered per day, with accuracy", "h3").pack(anchor="w", padx=16, pady=(12, 0))
        self.legend = Label(chart_card, "▇ answered (bars)   ● accuracy % (line)", "small")
        self.legend.pack(anchor="w", padx=16)
        self.chart = tk.Canvas(chart_card, height=240, highlightthickness=0, bd=0)
        self.chart.pack(fill="x", padx=14, pady=(6, 14))
        self.chart.bind("<Configure>", lambda e: self._draw_chart())
        Label(self.scroll, "By deck", "h3").pack(anchor="w", padx=12, pady=(8, 4))
        self.decks = ctk.CTkFrame(self.scroll, fg_color="transparent")
        self.decks.pack(fill="x", padx=8)
        Label(self.scroll, "Acorn ledger (latest)", "h3").pack(anchor="w", padx=12, pady=(14, 4))
        self.ledger = Label(self.scroll, "", "small", wrap=800)
        self.ledger.pack(anchor="w", padx=14, pady=(0, 20))
        self.data = None

    def on_show(self):
        self.data = self.app.core.profile.stats()
        s = self.data
        for w in self.tiles.winfo_children():
            w.destroy()
        acc = f"{s['accuracy'] * 100:.0f}%" if s["accuracy"] is not None else "—"
        tiles = [("❓", s["answered"], "questions answered"), ("🎯", acc, "overall accuracy"),
                 ("📅", s["study_days"], "study days"), ("🌰", s["acorns_earned"], "acorns earned"),
                 ("🌳", f"{s['tree_age_days']} d", "tree age"), ("📚", s["decks"], "decks")]
        for i, (icon, val, lab) in enumerate(tiles):
            c = Card(self.tiles)
            c.grid(row=0, column=i, padx=6, pady=4, sticky="nsew")
            self.tiles.grid_columnconfigure(i, weight=1)
            Label(c, f"{icon} {val}", "h2").pack(anchor="w", padx=14, pady=(12, 0))
            Label(c, lab, "small").pack(anchor="w", padx=14, pady=(0, 12))
        for w in self.decks.winfo_children():
            w.destroy()
        if not s["per_deck"]:
            Label(self.decks, "No decks yet.", "small").pack(anchor="w", padx=6)
        for d in s["per_deck"]:
            acc = f"{d['accuracy'] * 100:.0f}%" if d["accuracy"] is not None else "—"
            row = Card(self.decks)
            row.pack(fill="x", pady=3)
            Label(row, d["title"], "body", wrap=520).pack(side="left", padx=14, pady=8)
            Label(row, f"{d['subject']} · {d['answered']} answered · accuracy {acc}", "small").pack(side="right",
                                                                                                padx=14)
        rows = self.app.core.repo.ledger(12)
        self.ledger.configure(text="\n".join(
            f"{dt.datetime.fromtimestamp(r['created_at']):%d %b %H:%M}   {r['delta']:+d}   {r['reason']}"
            for r in rows) or "No acorns yet.")
        self._draw_chart()

    def _draw_chart(self):
        c = self.chart
        c.delete("all")
        c.configure(bg=T.resolve(T.SURFACE))
        if not self.data:
            return
        days = self.data["per_day"][-14:]
        w, h = max(200, c.winfo_width()), 240
        txt = T.resolve(T.TEXT)
        muted = T.resolve(T.MUTED)
        fam = T.font("small").cget("family")
        size = T.font("small").cget("size")
        if not days:
            c.create_text(w / 2, h / 2, text="Answer some questions to see your progress here.", fill=muted,
                          font=(fam, size))
            return
        left, right, top, bottom = 40, 40, 14, 34
        maxn = max(d["answered"] for d in days) or 1
        bw = (w - left - right) / len(days)
        c.create_line(left, h - bottom, w - right, h - bottom, fill=muted)
        for k in (0, 50, 100):
            y = h - bottom - (h - top - bottom) * k / 100
            c.create_text(w - right + 6, y, text=f"{k}%", anchor="w", fill=muted, font=(fam, size))
        c.create_text(left - 6, top, text=str(maxn), anchor="e", fill=muted, font=(fam, size))
        pts = []
        for i, d in enumerate(days):
            cx = left + (i + 0.5) * bw
            half = min(bw * 0.3, 32)
            x0, x1 = cx - half, cx + half
            y = h - bottom - (h - top - bottom) * d["answered"] / maxn
            c.create_rectangle(x0, y, x1, h - bottom, fill="#8DB580", outline="#2F6B3A")
            c.create_text((x0 + x1) / 2, y - 8, text=str(d["answered"]), fill=txt, font=(fam, size))
            c.create_text((x0 + x1) / 2, h - bottom + 12, text=d["day"].strftime("%d %b"), fill=muted,
                          font=(fam, size))
            acc = d["correct"] / d["answered"] if d["answered"] else 0
            pts.append(((x0 + x1) / 2, h - bottom - (h - top - bottom) * acc))
        if len(pts) > 1:
            c.create_line(*[v for p in pts for v in p], fill="#B8860B", width=3)
        for x, y in pts:
            c.create_oval(x - 5, y - 5, x + 5, y + 5, fill="#B8860B", outline=txt)
