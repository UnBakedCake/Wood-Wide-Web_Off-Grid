"""Nearby: the Wood Wild Web on your local network (NET-01..13)."""
from __future__ import annotations

import math
import random
import tkinter as tk

import customtkinter as ctk

from ...services import economy as eco
from ...tree.render import Scene, render_to_canvas
from ...workers import FriendlyError
from .. import theme as T
from ..treeview import TreeView
from ..widgets import Btn, Card, Dialog, Label, Option, Switch, keyboardify


class NearbyScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.net = app.core.network
        self.net.on_peers_changed = self._peers_changed
        self.peer_trees: dict[str, dict] = {}
        self.grid_columnconfigure(0, weight=2)
        self.grid_columnconfigure(1, weight=3)
        self.grid_rowconfigure(1, weight=1)


        left = ctk.CTkScrollableFrame(self, fg_color="transparent")
        left.grid(row=1, column=0, sticky="nsew", padx=(14, 6), pady=16)
        c = Card(left)
        c.pack(fill="x", padx=6, pady=6)
        self.share_var = ctk.BooleanVar(value=self.net.sharing_enabled())
        Switch(c, "Visible to classmates on this network", command=self._toggle,
               variable=self.share_var).pack(anchor="w", padx=16, pady=(14, 4))
        self.status_l = Label(c, "", "small", wrap=290)
        self.status_l.pack(anchor="w", padx=16, pady=(0, 6))
        Label(c, "Only study packs cross the network, and only to devices on it. No internet, no relay "
                 "server. Nobody can see you while this is off.", "small", wrap=290).pack(anchor="w", padx=16,
                                                                                         pady=(0, 14))
        c2 = Card(left)
        c2.pack(fill="x", padx=6, pady=6)
        Label(c2, "Connect by IP address", "h3").pack(anchor="w", padx=16, pady=(12, 2))
        Label(c2, "If discovery is blocked (e.g. eduroam), type the address shown on the other laptop.", "small",
              wrap=290).pack(anchor="w", padx=16)
        r = ctk.CTkFrame(c2, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=(6, 14))
        self.ip_entry = ctk.CTkEntry(r, placeholder_text="192.168.1.20", font=T.font("body"))
        self.ip_entry.pack(side="left", fill="x", expand=True, padx=4)
        self.ip_entry.bind("<Return>", lambda e: self.connect())
        Btn(r, "Connect", self.connect, width=90).pack(side="left")

        Label(left, "Classmates nearby", "h3").pack(anchor="w", padx=10, pady=(12, 2))
        self.peers_frame = ctk.CTkFrame(left, fg_color="transparent")
        self.peers_frame.pack(fill="x", padx=4)

        c3 = Card(left)
        c3.pack(fill="x", padx=6, pady=(12, 6))
        Label(c3, "Decks you let classmates pull", "h3").pack(anchor="w", padx=16, pady=(12, 4))
        self.offer_frame = ctk.CTkFrame(c3, fg_color="transparent")
        self.offer_frame.pack(fill="x", padx=12, pady=(0, 12))

        c4 = Card(left)
        c4.pack(fill="x", padx=6, pady=6)
        Label(c4, "Group quiz", "h3").pack(anchor="w", padx=16, pady=(12, 2))
        Label(c4, "Host a quiz: everyone nearby answers the same question at the same time, with a shared "
                  "team score.", "small", wrap=290).pack(anchor="w", padx=16)
        r2 = ctk.CTkFrame(c4, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(6, 14))
        self.group_deck = Option(r2, ["—"], width=210)
        self.group_deck.pack(side="left", padx=4)
        Btn(r2, "Host", self.host_group, width=70).pack(side="left")

        Btn(left, "🎁 Open a study pack file (.www.json / .png)…",
            lambda: (app.show("library"), app.screens["library"].open_pack()), "ghost").pack(fill="x", padx=8,
                                                                                            pady=8)

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=1, column=1, sticky="nsew", padx=(6, 20), pady=16)
        top = ctk.CTkFrame(right, fg_color="transparent")
        top.pack(fill="x")
        Label(top, "🍄 The forest", "h3").pack(side="left")
        Btn(top, "↻ Refresh trees", self.refresh_now, "ghost").pack(side="right")
        self.forest = tk.Canvas(right, highlightthickness=0, bd=0, bg="#dfeedd")
        self.forest.pack(fill="both", expand=True, pady=6)
        self.forest.bind("<Configure>", lambda e: self.draw_forest())
        self.forest_l = Label(right, "Your tree, and the trees of classmates nearby, linked by fungal threads.",
                              "small", wrap=560)
        self.forest_l.pack(anchor="w")

    # --------------------------------------------------------------- state
    def on_show(self):
        self._status()
        self._peers_changed()
        self._offers()
        decks = [d for d in self.app.core.repo.list_decks() if d["question_count"]]
        self._group_map = {f"{d['title']} ({d['question_count']})": d["id"] for d in decks}
        vals = list(self._group_map) or ["No decks with questions"]
        self.group_deck.configure(values=vals)
        self.group_deck.set(vals[0])
        self.draw_forest()

    def _status(self):
        if self.net.sharing_enabled() and not self.net.server:
            msg = ("⚠ You've lost the network, so classmates can't see you.\nSharing starts again by itself "
                   "when you're back on Wi-Fi or a hotspot.")
        elif self.net.server:
            msg = f"🟢 Sharing on · your address: {self.net.ip}:{self.net.port}"
            if self.net.discovery_error:
                msg += f"\nDiscovery problem: {self.net.discovery_error}"
            else:
                msg += "\nLooking for classmates with mDNS (_woodwildweb._tcp)…"
        else:
            msg = "⚪ Sharing is off — you're invisible on the network."
        self.status_l.configure(text=msg)

    def _toggle(self):
        on = bool(self.share_var.get())
        try:
            self.net.set_sharing(on)
        except FriendlyError as exc:
            self.share_var.set(False)
            self.net.set_sharing(False)  # also stops the background checks
            self.app.toast.show(str(exc).replace(" Sharing will start by itself when you join",
                                                 " Join"), "error")
        self._status()
        self._peers_changed()

    def connect(self):
        addr = self.ip_entry.get().strip()
        if not addr:
            return
        if not self.net.server:
            self.app.toast.show("Turn sharing on first, so your classmate can reply.", "info")
            return
        self.app.run("connect", self.net.connect_manual, addr,
                     on_done=lambda p: self.app.toast.show(f"Connected to {p['name']}.", "ok"))

    def _peers_changed(self):
        if not self.winfo_exists():
            return
        self._status()
        for w in self.peers_frame.winfo_children():
            w.destroy()
        peers = self.net.peer_list()
        if not peers:
            Label(self.peers_frame, "Nobody found yet. Both laptops need sharing on and the same network "
                                    "(a phone hotspot works well).", "small", wrap=290).pack(anchor="w", padx=8)
        for p in peers:
            c = Card(self.peers_frame)
            c.pack(fill="x", padx=2, pady=4)
            Label(c, f"🌳 {p['name']}", "h3").pack(anchor="w", padx=14, pady=(10, 0))
            Label(c, f"{p['stage']} · {p['address']}" + (" · manual" if p.get("manual") else ""), "small").pack(
                anchor="w", padx=14)
            r = ctk.CTkFrame(c, fg_color="transparent")
            r.pack(fill="x", padx=10, pady=(4, 10))
            Btn(r, "View tree", lambda p=p: self.view_tree(p), "ghost", width=90).pack(side="left", padx=2)
            Btn(r, "Their decks", lambda p=p: self.browse(p), "secondary", width=100).pack(side="left", padx=2)
            Btn(r, "Send a deck", lambda p=p: self.send_deck(p), width=100).pack(side="left", padx=2)
        keyboardify(self.peers_frame)
        self.refresh_forest()

    def _offers(self):
        for w in self.offer_frame.winfo_children():
            w.destroy()
        offered = self.net.offered_decks()
        decks = self.app.core.repo.list_decks()
        if not decks:
            Label(self.offer_frame, "No decks yet.", "small").pack(anchor="w", padx=4)
        for d in decks:
            var = ctk.BooleanVar(value=d["id"] in offered)
            ctk.CTkCheckBox(self.offer_frame, text=d["title"], variable=var, font=T.font("body"),
                            text_color=T.TEXT, fg_color=T.PRIMARY, hover_color=T.PRIMARY_HOVER,
                            command=lambda d=d, v=var: self.net.set_offered(d["id"], bool(v.get()))).pack(
                anchor="w", padx=4, pady=2)
        keyboardify(self.offer_frame)

    # -------------------------------------------------------------- actions
    def view_tree(self, peer):
        """NET-07: only seed, growth, health and accessories are sent; drawn here."""
        def done(tree):
            self.peer_trees[peer["key"]] = {**tree, "who": peer["name"]}
            d = Dialog(self, f"{peer['name']}'s tree")
            Label(d.body, f"🌳 {tree['name'] or peer['name'] + 's tree'}", "h2").pack(anchor="w")
            Label(d.body, f"{eco.stage_name(tree['growth_points'])} · {tree['growth_points']} growth · "
                          f"{tree['health']}", "small").pack(anchor="w", pady=(0, 8))
            tv = TreeView(d.body, height=360)
            tv.pack(fill="both", expand=True)
            tv.configure(width=520)
            tv.set_scene(Scene(tree["seed"], tree["growth_points"], tree["health"],
                               eco.stage_index(tree["growth_points"]), tree["equipped"], tree["subject_growth"]))
            Btn(d.body, "Close", lambda: d.close(None), width=100).pack(anchor="e", pady=(10, 0))
            d.show()
            self.draw_forest()
        self.app.run("peer-tree", self.net.peer_tree, peer, on_done=done)

    def browse(self, peer):
        def done(decks):
            d = Dialog(self, f"{peer['name']}'s decks")
            Label(d.body, f"Decks {peer['name']} is sharing", "h3").pack(anchor="w", pady=(0, 6))
            if not decks:
                Label(d.body, "They haven't offered any decks yet.", wrap=380).pack(anchor="w")
            for dk in decks:
                r = ctk.CTkFrame(d.body, fg_color="transparent")
                r.pack(fill="x", pady=3)
                Label(r, f"{dk['title']} · {dk['subject']} · {dk['questions']} q", wrap=300).pack(side="left")
                Btn(r, "Pull", lambda dk=dk: (d.close(None), self.pull(peer, dk)), width=70).pack(side="right")
            Btn(d.body, "Close", lambda: d.close(None), "ghost", width=90).pack(anchor="e", pady=(10, 0))
            d.show()
        self.app.run("peer-decks", self.net.peer_decks, peer, on_done=done)

    def pull(self, peer, dk):
        def done(pack):
            accept_pack_dialog(self.app, pack, self.app.core.packs.describe(pack),
                               f"{peer['name']} ({peer['address']})")
        self.app.run("pull", self.net.pull_pack, peer, dk["id"], on_done=done)

    def send_deck(self, peer):
        decks = self.app.core.repo.list_decks()
        if not decks:
            self.app.toast.show("Import a deck first.", "info")
            return
        d = Dialog(self, f"Send to {peer['name']}")
        Label(d.body, f"Send a study pack to {peer['name']}", "h3").pack(anchor="w")
        Label(d.body, "They'll see who sent it and must accept it before it's imported.", "small",
              wrap=380).pack(anchor="w", pady=(0, 8))
        m = {x["title"]: x["id"] for x in decks}
        pick = Option(d.body, list(m), width=380)
        pick.pack(anchor="w")
        inc = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(d.body, text="Include source file", variable=inc, font=T.font("body"), text_color=T.TEXT,
                        fg_color=T.PRIMARY).pack(anchor="w", pady=8)
        r = ctk.CTkFrame(d.body, fg_color="transparent")
        r.pack(fill="x", pady=(6, 0))
        Btn(r, "Cancel", lambda: d.close(None), "ghost", width=90).pack(side="right")
        Btn(r, "Send", lambda: d.close((m[pick.get()], inc.get())), width=90).pack(side="right", padx=6)
        res = d.show()
        if not res:
            return
        deck_id, include = res
        src = self.app.core.repo.get_setting(f"source_path:{deck_id}") if include else None

        def work():
            return self.net.send_pack(peer, self.app.core.packs.build(deck_id, src))
        self.app.run("send", work, on_done=lambda msg: self.app.toast.show(msg, "ok"))

    def host_group(self):
        peers = self.net.peer_list()
        if not self.net.server:
            self.app.toast.show("Turn sharing on first.", "info")
            return
        if not peers:
            self.app.toast.show("No classmates found to invite yet.", "info")
            return
        deck_id = getattr(self, "_group_map", {}).get(self.group_deck.get())
        if not deck_id:
            self.app.toast.show("Pick a deck with questions.", "info")
            return
        qs = self.app.core.repo.questions_for_quiz([deck_id])
        random.shuffle(qs)
        qs = [{k: q[k] for k in ("stem", "options", "correct_index", "explanation")} for q in qs[:10]]
        title = self.app.core.repo.get_deck(deck_id)["title"]

        def done(invited):
            self.app.toast.show(f"Invited {', '.join(invited) or 'nobody (they may have sharing off)'}.", "ok")
            GroupQuizWindow(self.app, host=True)
        self.app.run("group", self.net.host_group_quiz, title, qs, peers, on_done=done)

    # --------------------------------------------------------------- forest
    def refresh_now(self):
        """Refresh trees: ask every classmate whether they're still there, then redraw from scratch."""
        self.forest_l.configure(text="Checking who's still nearby…")

        def done(_r=None):
            self.forest_l.configure(text="Your tree, and the trees of classmates nearby, linked by fungal threads.")
            self._peers_changed()
        self.app.workers.submit(self.net.check_now, on_done=done, on_error=lambda _m: done())

    def refresh_forest(self):
        peers = self.net.peer_list()
        keys = {p["key"] for p in peers}
        # drop trees of anyone who has left straight away, before fetching the rest
        self.peer_trees = {k: t for k, t in self.peer_trees.items() if k in keys}
        self.draw_forest()
        if not peers:
            return

        def work():
            out = {}
            for p in peers:
                try:
                    out[p["key"]] = {**self.net.peer_tree(p), "who": p["name"]}
                except Exception:  # noqa: BLE001
                    pass
            return out

        def done(trees):
            current = {p["key"] for p in self.net.peer_list()}  # someone may have left meanwhile
            self.peer_trees = {k: t for k, t in trees.items() if k in current}
            self.draw_forest()
        self.app.workers.submit(work, on_done=done)

    def draw_forest(self):
        """NET-08: your tree beside nearby trees, linked by fungal threads."""
        c = self.forest
        c.delete("all")
        w, h = max(100, c.winfo_width()), max(100, c.winfo_height())
        st = self.app.core.economy.state()
        trees = [{"seed": st.seed, "growth_points": st.growth_points, "health": st.health,
                  "equipped": st.equipped, "subject_growth": st.subject_growth, "who": f"{st.name} (you)"}]
        current = {p["key"] for p in self.net.peer_list()}  # only classmates who are still here
        trees += [t for k, t in self.peer_trees.items() if k in current][:5]
        n = len(trees)
        sky_h = h * 0.78
        for i in range(12):
            c.create_rectangle(0, i * sky_h / 12, w, (i + 1) * sky_h / 12 + 1,
                               fill=_mix("#9fd3f0", "#e6f4fb", i / 11), outline="")
        c.create_rectangle(0, sky_h, w, h, fill="#5b4a36", outline="")
        slot = w / n
        roots = []
        for i, t in enumerate(trees):
            eq = [e for e in t["equipped"] if not e.startswith("bg_")]
            scene = Scene(t["seed"], t["growth_points"], t["health"], eco.stage_index(t["growth_points"]), eq,
                          t.get("subject_growth", {}), show_background=False, show_ground=False)
            tw, th = slot, sky_h * 1.0
            ox = i * slot
            s = min(tw / 1000, th / 760)
            px = ox + (tw - 1000 * s) / 2
            py = sky_h - 640 * s
            render_to_canvas(c, scene, int(1000 * s), int(760 * s), tag=f"t{i}", ox=px, oy=py, clear=False)
            roots.append((px + 500 * s, sky_h + 6))
            c.create_text(ox + slot / 2, h - 14, text=t["who"], fill="#f6f1e7",
                          font=(T.font("small").cget("family"), T.font("small").cget("size")))
        rng = random.Random(7)
        for i in range(len(roots)):
            for j in range(i + 1, len(roots)):
                (x1, y1), (x2, y2) = roots[i], roots[j]
                for k in range(3):
                    mid_y = sky_h + (h - sky_h) * rng.uniform(0.3, 0.75)
                    pts = [x1, y1]
                    for t in (0.25, 0.5, 0.75):
                        pts += [x1 + (x2 - x1) * t + rng.uniform(-12, 12),
                                mid_y + math.sin(t * math.pi * 2 + k) * 8]
                    pts += [x2, y2]
                    c.create_line(*pts, fill=rng.choice(["#f3e9d2", "#e8d9b5", "#fff6dc"]), width=1.6, smooth=True)
        if n == 1:
            c.create_text(w / 2, sky_h * 0.12, text="Turn sharing on to find other trees nearby",
                          fill="#2a2620", font=(T.font("body").cget("family"), T.font("body").cget("size")))


def _mix(a, b, t):
    ra, ga, ba = int(a[1:3], 16), int(a[3:5], 16), int(a[5:7], 16)
    rb, gb, bb = int(b[1:3], 16), int(b[3:5], 16), int(b[5:7], 16)
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


# ------------------------------------------------------------------ dialogs
def accept_pack_dialog(app, pack, desc, origin):
    """NET-04: show who sent it and what it is; nothing is imported until accepted."""
    d = Dialog(app, "Incoming study pack")
    Label(d.body, "🎁 A study pack has arrived", "h2").pack(anchor="w")
    Label(d.body, f"From: {origin}", "body").pack(anchor="w", pady=(6, 0))
    Label(d.body, f"“{desc['title']}” · {desc['subject']}", "h3", wrap=420).pack(anchor="w", pady=(4, 2))
    bits = [f"{desc['questions']} questions", f"{desc['key_terms']} key terms", f"{desc['slides']} slides/pages",
            "a summary" if desc["has_summary"] else "no summary"]
    if desc.get("source_file"):
        bits.append(f"source file {desc['source_file']}")
    Label(d.body, "Contains " + ", ".join(bits) + ".", "small", wrap=420).pack(anchor="w")
    Label(d.body, "It has been checked: plain data only, under 5 MB, nothing that can run.", "small",
          wrap=420).pack(anchor="w", pady=(2, 8))
    tree = desc.get("tree")
    if tree:
        tv = TreeView(d.body, height=220)
        tv.pack(fill="x")
        tv.set_scene(Scene(tree["seed"], tree["growth_points"], tree["health"], eco.stage_index(tree["growth_points"]),
                           tree["equipped"], tree.get("subject_growth", {})))
        Label(d.body, f"{desc['sender']}'s tree: {eco.stage_name(tree['growth_points'])}", "small").pack(anchor="w")
    r = ctk.CTkFrame(d.body, fg_color="transparent")
    r.pack(fill="x", pady=(12, 0))
    Btn(r, "Decline", lambda: d.close(False), "ghost", width=100).pack(side="right")
    ok = Btn(r, "Accept & import", lambda: d.close(True), width=150)
    ok.pack(side="right", padx=6)
    d.focus_target = ok._canvas
    if d.show():
        deck_id = app.core.packs.import_pack(pack)
        app.toast.show(f"Imported “{desc['title']}” from {desc['sender']}.", "ok")
        lib = app.screen("library")
        app.show("library")
        lib.open_deck(deck_id)
    else:
        app.toast.show("Declined. Nothing was imported.")


def group_invite_dialog(app, invite, addr):
    ok = Dialog(app, "Group quiz invite")
    Label(ok.body, "🍄 Group quiz invite", "h2").pack(anchor="w")
    Label(ok.body, f"{invite['host']} ({addr}) is hosting “{invite['title']}” with {invite['total']} questions.",
          wrap=400).pack(anchor="w", pady=8)
    r = ctk.CTkFrame(ok.body, fg_color="transparent")
    r.pack(fill="x")
    Btn(r, "No thanks", lambda: ok.close(False), "ghost", width=100).pack(side="right")
    b = Btn(r, "Join", lambda: ok.close(True), width=100)
    b.pack(side="right", padx=6)
    ok.focus_target = b._canvas
    if ok.show():
        GroupQuizWindow(app, host=False, address=addr, port=invite["port"])


class GroupQuizWindow(ctk.CTkToplevel):
    """NET-11: shared live quiz. The host reveals and advances; everyone polls the host."""

    def __init__(self, app, host: bool, address: str = "", port: int = 0):
        super().__init__(app)
        self.app, self.host = app, host
        self.net = app.core.network
        self.address = address or self.net.ip
        self.port = port or self.net.port
        self.title("Group quiz")
        self.geometry("720x560")
        self.configure(fg_color=T.BG)
        self.state_ = None
        self.my_answer = None
        self.title_l = Label(self, "Connecting…", "h2", wrap=660)
        self.title_l.pack(anchor="w", padx=22, pady=(18, 4))
        self.stem = Label(self, "", "h3", wrap=660)
        self.stem.pack(anchor="w", padx=22, pady=6)
        self.opts = []
        for i in range(4):
            b = Btn(self, "", lambda i=i: self.answer(i), "ghost", anchor="w")
            b.pack(fill="x", padx=22, pady=3)
            self.opts.append(b)
        self.info = Label(self, "", "body", wrap=660)
        self.info.pack(anchor="w", padx=22, pady=8)
        self.scores = Label(self, "", "small", wrap=660)
        self.scores.pack(anchor="w", padx=22)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=22, pady=12, side="bottom")
        if host:
            Btn(row, "Reveal answer", self.reveal, "secondary").pack(side="left")
            Btn(row, "Next question", self.next_q).pack(side="left", padx=6)
        Btn(row, "Leave", self.destroy, "ghost").pack(side="right")
        self.bind("<Key>", self._key)
        keyboardify(self)
        self._last_index = -1
        self.poll()

    def _key(self, e):
        if e.keysym in ("1", "2", "3", "4"):
            self.answer(int(e.keysym) - 1)

    def poll(self):
        if not self.winfo_exists():
            return
        if self.host and self.net.group_host:
            self.render(self.net.group_host.state())
        else:
            self.app.workers.submit(self.net.group_state, self.address, self.port, on_done=self.render,
                                    on_error=lambda m: self.info.configure(text=m))
        self.after(1000, self.poll)

    def render(self, st):
        if not self.winfo_exists() or not st:
            return
        self.state_ = st
        if not st.get("active"):
            self.title_l.configure(text=f"Group quiz finished — team score {st.get('team_score', 0)}")
            return
        if st["index"] != self._last_index:
            self._last_index = st["index"]
            self.my_answer = None
        self.title_l.configure(text=f"{st['title']} · question {st['index'] + 1} of {st['total']}")
        self.stem.configure(text=st["stem"])
        for i, b in enumerate(self.opts):
            mark = ""
            if st.get("revealed") and st.get("correct_index") == i:
                mark = "✔ "
            elif self.my_answer == i:
                mark = "➜ " if not st.get("revealed") else "✘ "
            b.configure(text=f"{mark}{i + 1}. {st['options'][i]}")
        if st.get("revealed"):
            self.info.configure(text=f"Answer: {st['options'][st['correct_index']]}. {st.get('explanation', '')}")
        else:
            self.info.configure(text=f"Answered so far: {', '.join(st['answered']) or 'nobody yet'}")
        self.scores.configure(text=f"🤝 Team score: {st['team_score']}  ·  " +
                              ", ".join(f"{k}: {v}" for k, v in st["scores"].items()))

    def answer(self, i):
        st = self.state_
        if not st or st.get("revealed") or self.my_answer is not None:
            return
        self.my_answer = i
        if self.host:
            self.net.group_host.answer(self.net.display_name(), st["index"], i)
        else:
            self.app.workers.submit(self.net.group_answer, self.address, self.port, st["index"], i)
        self.render(st)

    def reveal(self):
        if self.net.group_host:
            self.net.group_host.reveal()

    def next_q(self):
        if self.net.group_host and not self.net.group_host.next():
            self.app.toast.show(f"Group quiz over! Team score {self.net.group_host.state()['team_score']}.", "ok")
