"""Shop: water and cosmetics priced in acorns (ECO-04..10)."""
from __future__ import annotations

import customtkinter as ctk

from ...services import economy as eco
from ...workers import FriendlyError
from .. import theme as T
from ..treeview import TreeView
from ..widgets import Btn, Card, Label, Progress, keyboardify

CATEGORIES = [("water", "💧 Water"), ("accessory", "🎀 Accessories"), ("creature", "🦉 Creatures"),
              ("ground", "🪴 Pots & ground"), ("palette", "🍃 Leaf colours"), ("background", "🌄 Backgrounds")]
SLOT_LABEL = {"branch": "branch", "ground": "ground", "sky": "sky", "pot": "ground", "palette": "leaves",
              "background": "background", "consumable": "use now"}


class ShopScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=24, pady=(18, 6))
        Label(head, "Shop", "h1").pack(side="left")
        self.bal = Label(head, "", "h2")
        self.bal.pack(side="right")
        self.list = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.list.grid(row=1, column=0, sticky="nsew", padx=(14, 6), pady=(0, 16))
        self.list.grid_columnconfigure((0, 1), weight=1, uniform="c")
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=1, column=1, sticky="nsew", padx=(6, 20), pady=(0, 16))
        self.preview = TreeView(right, height=380)
        self.preview.pack(fill="both", expand=True)
        self.water_l = Label(right, "", "body")
        self.water_l.pack(anchor="w", pady=(8, 0))
        self.water_bar = Progress(right, progress_color=T.WATER)
        self.water_bar.pack(fill="x")

    def on_show(self):
        self.refresh()

    def refresh(self):
        st = self.app.refresh_status()
        self.bal.configure(text=f"🌰 {st.balance} acorns")
        self.water_l.configure(text=f"💧 Water {st.water:.0f}/100 · {eco.HEALTH_ICONS[st.health]} {st.health}")
        self.water_bar.set(st.water / 100)
        self.preview.set_scene(self.app.tree_scene(st))
        for w in self.list.winfo_children():
            w.destroy()
        items = self.app.core.economy.shop()
        row = 0
        for cat, title in CATEGORIES:
            group = [i for i in items if i["category"] == cat]
            if not group:
                continue
            Label(self.list, title, "h3").grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(14, 4))
            row += 1
            for k, item in enumerate(group):
                self._card(item, st.balance).grid(row=row + k // 2, column=k % 2, sticky="nsew", padx=6, pady=5)
            row += (len(group) + 1) // 2
        keyboardify(self.list)

    def _card(self, item, balance):
        c = Card(self.list)
        c.grid_columnconfigure(0, weight=1)
        Label(c, item["name"], "h3").grid(row=0, column=0, sticky="w", padx=14, pady=(10, 0))
        price = "Free" if item["price"] == 0 else f"🌰 {item['price']}"
        Label(c, price, "h3", color=T.ACCENT).grid(row=0, column=1, sticky="e", padx=14, pady=(10, 0))
        Label(c, f"{item['description']} · slot: {SLOT_LABEL[item['slot']]}", "small", wrap=210).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=14)
        if item["locked"]:
            Label(c, f"🔒 Unlocks at {item['unlock_name']}", "small").grid(row=2, column=0, columnspan=2,
                                                                         sticky="w", padx=14, pady=(4, 12))
            return c
        if item["slot"] == "consumable":
            b = Btn(c, f"Buy & water", lambda: self.buy(item), width=130)
            if balance < item["price"]:
                b.configure(state="disabled", text=f"Need {item['price'] - balance} more 🌰")
        elif not item["owned"]:
            b = Btn(c, "Buy", lambda: self.buy(item), width=130)
            if balance < item["price"]:
                b.configure(state="disabled", text=f"Need {item['price'] - balance} more 🌰")
        elif item["equipped"]:
            b = Btn(c, "✔ Equipped — remove", lambda: self.equip(item, False), "ghost", width=170)
        else:
            b = Btn(c, "Equip", lambda: self.equip(item, True), "secondary", width=130)
        b.grid(row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(6, 12))
        return c

    def buy(self, item):
        before = self.app.core.economy.state()
        try:
            msg = self.app.core.economy.buy(item["id"])
        except FriendlyError as exc:
            self.app.toast.show(str(exc), "error")
            return
        self.app.toast.show(msg, "ok")
        self.refresh()
        after = self.app.core.economy.state()
        if item["slot"] == "consumable" and before.health != after.health:
            self.app.toast.show(f"{msg} Your tree is {after.health.lower()} again!", "ok")

    def equip(self, item, on):
        try:
            self.app.core.economy.equip(item["id"], on)
        except FriendlyError as exc:
            self.app.toast.show(str(exc), "error")
        self.refresh()
