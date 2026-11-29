"""Home: the tree large, with its name and how it's doing (UI-02). The demo fast-forward control
(HLT-08) opens from an arrow at the bottom; PNG export (TREE-11)."""
from __future__ import annotations

import datetime as dt

import customtkinter as ctk

from ...services import economy as eco
from ...workers import FriendlyError
from ...tree.render import tree_filename, tree_title
from .. import theme as T
from ..treeview import TreeView
from ..widgets import Btn, Card, Label, tip

HEALTH_HINTS = {
    eco.HEALTHY: "Happy and green. Studying a little each day keeps it that way.",
    eco.THIRSTY: "A bit thirsty. Answer a few questions or buy water in the Shop.",
    eco.WILTING: "Wilting — leaves are browning and falling. A quiz or some water will help.",
    eco.DORMANT: "Dormant, but never dead. Water it and it recovers fully, growth intact.",
}


class HomeScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 8))
        names = ctk.CTkFrame(head, fg_color="transparent")
        names.pack(side="left")
        self.name_l = Label(names, "", "h1")
        self.name_l.pack(anchor="w")
        self.status_l = Label(names, "", "body", color=T.MUTED, wrap=720)
        self.status_l.pack(anchor="w")
        tip(Btn(head, "🖼 Save picture", self.export_png, "ghost"),
            "Save your tree as a PNG with your whole library hidden inside it, so the picture is also your "
            "backup (Settings → Restore backup). Keep it private.").pack(
            side="right")
        tip(Btn(head, "❓ Start a quiz", lambda: app.show("quiz")),
            "Right answers grow your tree and earn acorns.").pack(side="right", padx=8)

        self.tree = TreeView(self, height=560)
        self.tree.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 4))
        self._build_demo()

    # ------------------------------------------------------------ demo
    def _build_demo(self):
        """Demo time controls, folded away behind an arrow at the bottom of the tree."""
        self.demo_open = False
        self.demo_b = tip(Btn(self, "▲  Demo", self.toggle_demo, "ghost", width=130),
                          "Demo and testing tools: fast-forward the clock, add acorns, grow the tree.")
        self.demo_b.grid(row=2, column=0, pady=(0, 10))
        self.demo = Card(self.tree, corner_radius=0, border_width=2)  # square: it sits on the drawing
        Label(self.demo, "⏩ Demo time controls", "h3").pack(anchor="w", padx=16, pady=(12, 0))
        Label(self.demo, "Jump the app's clock forward to show water draining and the tree wilting.",
              "small", wrap=380).pack(anchor="w", padx=16)
        r = ctk.CTkFrame(self.demo, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=8)
        for days in (1, 2, 5):
            Btn(r, f"+{days} day{'s' if days > 1 else ''}", lambda d=days: self.ff(d), "ghost",
                width=80).pack(side="left", padx=2)
        Btn(r, "Reset clock", self.reset_clock, "ghost", width=100).pack(side="left", padx=2)
        self.clock_l = Label(self.demo, "", "small")
        self.clock_l.pack(anchor="w", padx=16, pady=(0, 4))

        ctk.CTkFrame(self.demo, fg_color=T.BORDER, height=1).pack(fill="x", padx=16, pady=(4, 0))
        Label(self.demo, "🧪 Test cheats", "h3").pack(anchor="w", padx=16, pady=(10, 0))
        Label(self.demo, "For testing the shop and the tree's stages. Free acorns show in your history as "
                         "“Demo: free acorns”.", "small", wrap=380).pack(anchor="w", padx=16)
        r2 = ctk.CTkFrame(self.demo, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(8, 2))
        for n in (100, 1000):
            tip(Btn(r2, f"+{n:,} acorns", lambda n=n: self.cheat_acorns(n), "secondary", width=120),
                f"Add {n:,} acorns to spend in the Shop.").pack(side="left", padx=2)
        r3 = ctk.CTkFrame(self.demo, fg_color="transparent")
        r3.pack(fill="x", padx=12, pady=(4, 14))
        self.grow_b = tip(Btn(r3, "🌱 Grow to next stage", self.cheat_grow, width=180),
                          "Jump straight to the next stage: Seed → Sprout → Sapling → … → Ancient tree.")
        self.grow_b.pack(side="left", padx=2)
        tip(Btn(r3, "Back to seed", self.cheat_reset, "ghost", width=110),
            "Shrink the tree back to a seed to watch it grow again. Decorations come off, but you keep "
            "them and your acorns.").pack(side="left", padx=2)
        tip(Btn(r3, "🥀 Wilt tree", self.cheat_wilt, "danger", width=120),
            "Drain the water so the tree wilts now. Water it in the Shop, or answer questions, to revive it.").pack(
            side="left", padx=2)

    def toggle_demo(self):
        self.demo_open = not self.demo_open
        if self.demo_open:
            self.demo.place(relx=0.0, rely=1.0, x=8, y=-8, anchor="sw")  # in the corner: the tree stays in view
            self.demo.lift()
            self.demo_b.configure(text="▼  Hide demo")
        else:
            self.demo.place_forget()
            self.demo_b.configure(text="▲  Demo")

    # ---------------------------------------------------------- refresh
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
        nxt = eco.next_stage(st.growth_points)
        if nxt:
            growth = (f"{nxt[1]} points to {nxt[0]} "
                      f"(about {max(1, -(-nxt[1] // eco.GROWTH_PER_CORRECT))} right answers)")
        else:
            growth = "fully grown — an Ancient tree!"
        status = f"{st.stage_name} · {growth}.  {HEALTH_HINTS[st.health]}"
        if st.holiday_until and st.holiday_until > self.app.core.repo.now():
            status += f"  Holiday mode until {dt.datetime.fromtimestamp(st.holiday_until):%d %b}."
        if scene.season == "winter":  # so snow isn't mistaken for a dry, unhealthy tree
            on_clock = " on the app's clock" if float(self.app.setting("time_offset", "0")) else ""
            status += f"  It's winter{on_clock}, so there's snow on the ground."
        self.status_l.configure(text=status)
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

    # ------------------------------------------------------------ cheats
    def cheat_acorns(self, n):
        bal = self.app.core.economy.cheat_acorns(n)
        self.refresh()
        self.app.toast.show(f"+{n:,} acorns. You now have {bal:,}.", "ok")

    def cheat_grow(self):
        before = self.app.core.economy.state().growth_points
        try:
            stage = self.app.core.economy.cheat_grow()
        except FriendlyError as exc:
            self.app.toast.show(str(exc), "info")
            return
        self.refresh(animate_from=before)
        self.app.toast.show(f"Your tree is now a {stage}!", "ok")

    def cheat_reset(self):
        removed = self.app.core.economy.cheat_reset_growth()
        self.refresh()
        took = f" {removed} decoration{'s' if removed != 1 else ''} taken off — put them back on in the Shop." \
            if removed else ""
        self.app.toast.show(f"Back to a seed.{took} You keep your items and acorns.", "info", 5000)

    def cheat_wilt(self):
        health = self.app.core.economy.cheat_wilt()
        self.refresh()
        self.app.toast.show(f"Your tree is {health.lower()}. Water it in the Shop or answer questions to revive it.",
                            "info", 5000)

    def reset_clock(self):
        self.app.core.economy.reset_clock()
        self.refresh()

    def export_png(self):
        person = self.app.setting("display_name", "")
        path = ctk.filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG image", "*.png")],
                                                initialfile=tree_filename(person))
        if not path:
            return
        scene = self.app.tree_scene()
        # the picture is the save file: the whole backup is hidden in its pixels
        self.app.run("png", self.app.core.profile.export_backup_picture, path, scene, tree_title(person),
                     on_done=lambda p: self.app.toast.show(
                         f"Saved your tree to {p}. It also holds your whole library as a backup, so keep it "
                         "private.", "ok", 8000))
