"""Home: the tree large, with acorns, water and health (UI-02). Includes the demo
fast-forward control (HLT-08) and PNG export (TREE-11)."""
from __future__ import annotations

import datetime as dt

import customtkinter as ctk

from ...services import economy as eco
from ...tree.render import render_png
from .. import theme as T
from ..treeview import TreeView
from ..widgets import Btn, Card, Label, Progress


class HomeScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.tree = TreeView(self, height=560)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(20, 10), pady=20)

        side = ctk.CTkScrollableFrame(self, fg_color="transparent", width=T.px(300))
        side.grid(row=0, column=1, sticky="ns", padx=(10, 20), pady=20)
        self.name_l = Label(side, "", "h1")
        self.name_l.pack(anchor="w")
        self.stage_l = Label(side, "", "h3", color=T.MUTED)
        self.stage_l.pack(anchor="w")

        c1 = Card(side)
        c1.pack(fill="x", pady=(14, 8))
        self.acorns_l = Label(c1, "", "big")
        self.acorns_l.pack(anchor="w", padx=16, pady=(12, 0))
        Label(c1, "acorns to spend in the shop", "small").pack(anchor="w", padx=16, pady=(0, 12))

        c2 = Card(side)
        c2.pack(fill="x", pady=8)
        self.health_l = Label(c2, "", "h2")
        self.health_l.pack(anchor="w", padx=16, pady=(12, 2))
        self.water_l = Label(c2, "", "body")
        self.water_l.pack(anchor="w", padx=16)
        self.water_bar = Progress(c2, progress_color=T.WATER)
        self.water_bar.pack(fill="x", padx=16, pady=(4, 6))
        self.health_hint = Label(c2, "", "small", wrap=250)
        self.health_hint.pack(anchor="w", padx=16, pady=(0, 12))

        c3 = Card(side)
        c3.pack(fill="x", pady=8)
        Label(c3, "Growth", "h3").pack(anchor="w", padx=16, pady=(12, 0))
        self.growth_l = Label(c3, "", "body", wrap=250)
        self.growth_l.pack(anchor="w", padx=16)
        self.growth_bar = Progress(c3)
        self.growth_bar.pack(fill="x", padx=16, pady=(4, 12))
        self.subjects_l = Label(c3, "", "small", wrap=250)
        self.subjects_l.pack(anchor="w", padx=16, pady=(0, 12))

        row = ctk.CTkFrame(side, fg_color="transparent")
        row.pack(fill="x", pady=(8, 4))
        Btn(row, "❓ Start a quiz", lambda: app.show("quiz")).pack(fill="x", pady=3)
        Btn(row, "💧 Water & shop", lambda: app.show("shop"), "secondary").pack(fill="x", pady=3)
        Btn(row, "🖼 Export tree as PNG", self.export_png, "ghost").pack(fill="x", pady=3)

        demo = Card(side)
        demo.pack(fill="x", pady=(14, 8))
        Label(demo, "⏩ Demo time controls", "h3").pack(anchor="w", padx=16, pady=(12, 0))
        Label(demo, "Fast-forward the app's clock to show the tree getting thirsty.", "small",
              wrap=250).pack(anchor="w", padx=16)
        r = ctk.CTkFrame(demo, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=8)
        Btn(r, "+1 day", lambda: self.ff(1), "ghost", width=70).pack(side="left", padx=2)
        Btn(r, "+2 days", lambda: self.ff(2), "ghost", width=70).pack(side="left", padx=2)
        Btn(r, "+5 days", lambda: self.ff(5), "ghost", width=70).pack(side="left", padx=2)
        Btn(demo, "Reset clock to now", self.reset_clock, "ghost").pack(fill="x", padx=14, pady=(0, 6))
        self.clock_l = Label(demo, "", "small")
        self.clock_l.pack(anchor="w", padx=16, pady=(0, 12))

    def on_show(self):
        self.refresh()

    def refresh(self, animate_from=None):
        st = self.app.refresh_status()
        scene = self.app.tree_scene(st)
        if animate_from is not None:
            self.tree.grow(scene, animate_from)
        else:
            self.tree.set_scene(scene)
        self.name_l.configure(text=st.name)
        self.stage_l.configure(text=f"{st.stage_name} · {st.growth_points} growth points")
        self.acorns_l.configure(text=f"🌰 {st.balance}")
        self.health_l.configure(text=f"{eco.HEALTH_ICONS[st.health]}  {st.health}")
        self.water_l.configure(text=f"💧 Water {st.water:.0f} / 100")
        self.water_bar.set(st.water / 100)
        hints = {
            eco.HEALTHY: "Happy and green. Studying a little each day keeps it that way.",
            eco.THIRSTY: "A bit thirsty. Answer a few questions or buy water.",
            eco.WILTING: "Wilting — leaves are browning and falling. A quiz or some water will help.",
            eco.DORMANT: "Dormant, but never dead. Water it and it recovers fully, growth intact.",
        }
        holiday = ""
        if st.holiday_until and st.holiday_until > self.app.core.repo.now():
            holiday = f"\n🏖 Holiday mode until {dt.datetime.fromtimestamp(st.holiday_until):%d %b}."
        self.health_hint.configure(text=hints[st.health] + holiday)
        nxt = eco.next_stage(st.growth_points)
        if nxt:
            lo = eco.STAGES[st.stage][1]
            hi = eco.STAGES[st.stage + 1][1]
            self.growth_bar.set((st.growth_points - lo) / max(1, hi - lo))
            self.growth_l.configure(text=f"{nxt[1]} points to {nxt[0]} "
                                         f"(about {max(1, -(-nxt[1] // eco.GROWTH_PER_CORRECT))} right answers).")
        else:
            self.growth_bar.set(1)
            self.growth_l.configure(text="Fully grown — an Ancient tree!")
        sg = sorted(st.subject_growth.items(), key=lambda kv: -kv[1])
        if len(sg) > 1 and self.app.setting("subject_colours", "1") == "1":
            from ...tree.render import SUBJECT_COLOURS
            self.subjects_l.configure(text="Branches by subject: " + ", ".join(
                f"{s} ({p})" for s, p in sg[:6]))
        else:
            self.subjects_l.configure(text="")
        off = float(self.app.setting("time_offset", "0"))
        self.clock_l.configure(text=f"App clock is {off / 86400:+.1f} days from real time." if off else
                               "App clock matches real time.")
        if st.health in (eco.WILTING, eco.DORMANT):
            self.after(400, lambda: self.tree.falling_leaves(5))

    def ff(self, days):
        before = self.app.core.economy.state().health
        self.app.core.economy.fast_forward(days)
        self.refresh()
        after = self.app.core.economy.state()
        self.app.toast.show(f"Jumped {days} day{'s' if days > 1 else ''} ahead. Water is now {after.water:.0f}."
                            + (f" The tree is now {after.health.lower()}." if after.health != before else ""))

    def reset_clock(self):
        self.app.core.economy.reset_clock()
        self.refresh()

    def export_png(self):
        path = ctk.filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG image", "*.png")],
                                                initialfile=f"{self.app.core.economy.state().name}.png")
        if not path:
            return
        scene = self.app.tree_scene()

        def work():
            render_png(scene, 1600, caption=scene.name).save(path)
            return path
        self.app.run("png", work, on_done=lambda p: self.app.toast.show(f"Saved your tree to {p}", "ok"))
