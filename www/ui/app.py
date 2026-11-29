"""Main window: sidebar, top bar and screens (UI-01, UI-02, ECO-03, SET-01, SET-03)."""
from __future__ import annotations

import logging
import os
import sys
import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from .. import APP_NAME
from ..services import Core
from ..services import economy as eco
from ..services.network import NetworkService
from ..tree.render import Scene
from ..workers import Workers
from . import theme as T
from .help import SCREENS, TIPS, FirstVisitTip, show_help
from .widgets import IconButton, Label, Toast, keyboardify, tip

log = logging.getLogger(__name__)

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD  # IMP-12
    _DND = True
except Exception:  # noqa: BLE001
    TkinterDnD = None
    _DND = False

_Base = (ctk.CTk, TkinterDnD.DnDWrapper) if _DND else (ctk.CTk,)

NAV = [("tree", "🌳  Tree"), ("library", "📚  Library"), ("quiz", "❓  Quiz"), ("shop", "🛒  Shop"),
       ("nearby", "🍄  Nearby"), ("stats", "📈  Stats"), ("settings", "⚙︎  Settings")]


class App(*_Base):
    def __init__(self):
        T.register_bundled_fonts()
        super().__init__()
        self.dnd_ok = False
        if _DND:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd_ok = True
            except Exception as exc:  # noqa: BLE001
                log.info("Drag and drop unavailable: %s", exc)
        self.core = Core()
        self.workers = Workers()
        self.title(APP_NAME)
        self.geometry("1240x800")
        self.minsize(1100, 700)  # UI-07
        self._apply_appearance_settings(initial=True)
        self.configure(fg_color=T.BG)
        self.toast = Toast(self)
        self.screens: dict[str, ctk.CTkFrame] = {}
        self.current: Optional[str] = None
        self.jobs: dict[str, dict] = {}
        self.core.network = NetworkService(self.core.repo, self.core.economy, self.core.packs, self.workers.post)
        from ..services import volume
        volume.load(self.core.repo)  # saved music / effects / voice levels (Settings → Sound & music)
        self._poll()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if self.core.economy.has_tree():
            self.build_main()
        else:
            self.show_onboarding()

        # ------------------------------------------------------------ settings
    def setting(self, key, default=None):
        return self.core.repo.get_setting(key, default)

    def _apply_appearance_settings(self, initial=False):
        ctk.set_appearance_mode(self.setting("appearance", "Light"))
        size = T.SIZES.get(self.setting("text_size", "Normal"), 1.0)
        fam = T.dyslexic_family(self) if self.setting("dyslexic_font", "0") == "1" else None
        T.init_fonts(size, fam)

    def apply_text_settings(self):
        self._apply_appearance_settings()

        # Avoid scheduling multiple rebuilds if settings are changed rapidly.
        if getattr(self, "_text_settings_job", None):
            try:
                self.after_cancel(self._text_settings_job)
            except tk.TclError:
                pass

        self._text_settings_job = self.after_idle(
            self._rebuild_screens_for_text_settings
        )

    def _rebuild_screens_for_text_settings(self):
        self._text_settings_job = None

        cur = self.current

        for s in list(self.screens.values()):
            try:
                s.destroy()
            except tk.TclError:
                pass

        self.screens.clear()
        self.current = None

        if cur:
            self.show(cur)
    

    # --------------------------------------------------------------- shell
    def show_onboarding(self):
        from .onboarding import Onboarding
        self.onboarding = Onboarding(self, on_done=self._onboarded)
        self.onboarding.pack(fill="both", expand=True)
        keyboardify(self.onboarding)

    def _onboarded(self):
        self.onboarding.destroy()
        self.build_main()
        self.toast.show("Your seed is planted. Import a lecture to start growing it!", "ok", 6000)

    def build_main(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_sidebar()
        self._build_topbar()
        self.container = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0)
        self.container.grid(row=1, column=1, sticky="nsew")
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)
        self._bind_keys()
        if self.dnd_ok:
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>", self._on_drop)
        if self.core.network.sharing_enabled():
            try:
                self.core.network.start()
            except Exception as exc:  # noqa: BLE001
                self.toast.show(str(exc), "error")
        self.core.network.on_incoming_pack = self._incoming_pack
        self.core.network.on_group_invite = self._group_invite
        self.first_visit = FirstVisitTip(self)
        self.show("tree")
        if self.setting("low_spec", "0") != "1" and self.setting("auto_start_ai", "1") == "1":
            # start the local AI if it's installed but not running, so it's ready when needed
            self.workers.submit(self.core.ai.ensure_running)

    def _build_sidebar(self):
        sb = ctk.CTkFrame(self, fg_color=T.SIDEBAR, corner_radius=0, width=200)
        sb.grid(row=0, column=0, rowspan=2, sticky="nsw")
        sb.grid_propagate(False)
        Label(sb, "Wood\nWild Web", "h2", color=T.ON_DARK, icon="tree-deciduous").pack(anchor="w", padx=18,
                                                                                       pady=(22, 18))
        self.nav_buttons = {}
        for i, (key, label) in enumerate(NAV, start=1):
            b = IconButton(sb, text=label, anchor="w", font=T.font("h3"), fg_color="transparent",
                              hover_color=T.SIDEBAR_HOVER, text_color=T.ON_DARK, corner_radius=8,
                              height=max(38, T.px(40)), border_color=T.FOCUS, border_width=0,
                              command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=10, pady=2)
            tip(b, SCREENS[key][1])
            self.nav_buttons[key] = b
        mod = "⌘" if sys.platform == "darwin" else "Ctrl+"
        ctk.CTkLabel(sb, text=f"Shortcuts: {mod}1–{mod}7 switch\nscreens · {mod}O import",
                     font=T.font("small"), text_color="#D8E4D0", justify="left").pack(side="bottom", anchor="w",
                                                                                       padx=18, pady=16)
        keyboardify(sb)

    def _build_topbar(self):
        """The header: which screen you're on and what it's for, then your tree's acorns, water and
        health as chips, and a help button. Larger text and padding than the screens below it."""
        top = ctk.CTkFrame(self, fg_color=T.SURFACE, corner_radius=0, height=T.px(84))
        top.grid(row=0, column=1, sticky="ew")
        top.grid_propagate(False)
        titles = ctk.CTkFrame(top, fg_color="transparent")
        titles.pack(side="left", padx=(24, 12), fill="y")
        self.top_title = Label(titles, "", "h2")
        self.top_title.pack(anchor="w", pady=(T.px(14), 0))
        self.top_subtitle = Label(titles, "", "body", color=T.MUTED)
        self.top_subtitle.pack(anchor="w")

        help_b = ctk.CTkButton(top, text="?", width=T.px(40), height=T.px(40), corner_radius=T.px(20),
                               font=T.font("h2"), fg_color=T.SURFACE_2, hover_color=T.BORDER, text_color=T.TEXT,
                               command=lambda: show_help(self, self.current or "tree"))
        help_b.pack(side="right", padx=(8, 22))
        tip(help_b, TIPS["help"])
        self.top_health = self._chip(top, TIPS["health"])
        self.top_water = self._chip(top, TIPS["water"], "droplet", T.WATER)
        self.top_water_bar = ctk.CTkProgressBar(self.top_water.master, width=T.px(70), height=T.px(8),
                                                progress_color=T.WATER, fg_color=T.BORDER)
        self.top_water_bar.pack(side="left", padx=(0, 14))
        self.top_acorns = self._chip(top, TIPS["acorns"], "nut", T.BROWN)

        self.top_job_bar = ctk.CTkProgressBar(top, width=120, progress_color=T.PRIMARY, fg_color=T.SURFACE_2)
        self.top_job = Label(top, "", "body")
        self.top_job.pack(side="right", padx=12)
        line = ctk.CTkFrame(top, fg_color=T.BORDER, height=2, corner_radius=0)
        line.place(relx=0, rely=1.0, relwidth=1, anchor="sw")
        line.lift()

    def _chip(self, top, hint: str, icon=None, icon_color=None) -> ctk.CTkLabel:
        """A rounded status chip in the header, with a hover explanation."""
        chip = ctk.CTkFrame(top, fg_color=T.SURFACE_2, corner_radius=T.px(20), height=T.px(42))
        chip.pack(side="right", padx=5)
        label = Label(chip, "", "h3", icon=icon, icon_color=icon_color)
        label.pack(side="left", padx=14, pady=T.px(8))
        tip(chip, hint)  # also covers the label inside it: a second tip here showed two boxes at once
        return label

    def show(self, key: str):
        if key not in dict(NAV):
            return
        if key not in self.screens:
            self.screens[key] = self._make_screen(key)
            self.screens[key].grid(row=0, column=0, sticky="nsew")
            keyboardify(self.screens[key])
        for k, b in self.nav_buttons.items():
            b.configure(fg_color=T.SIDEBAR_ACTIVE if k == key else "transparent")
        self.screens[key].tkraise()
        self.current = key
        title, subtitle, _tip, _features = SCREENS[key]
        self.top_title.configure(text=title)
        self.top_subtitle.configure(text=subtitle)
        self.first_visit.maybe_show(key)
        on_show = getattr(self.screens[key], "on_show", None)
        if on_show:
            on_show()
        self.refresh_status()

    def _make_screen(self, key):
        from .screens import home, library, nearby, quiz, settings, shop, stats
        cls = {"tree": home.HomeScreen, "library": library.LibraryScreen, "quiz": quiz.QuizScreen,
               "shop": shop.ShopScreen, "nearby": nearby.NearbyScreen, "stats": stats.StatsScreen,
               "settings": settings.SettingsScreen}[key]
        return cls(self.container, self)

    def screen(self, key):
        if key not in self.screens:
            self.show(key)
        return self.screens[key]

    # ----------------------------------------------------------- keyboard
    def _bind_keys(self):
        mod = "Command" if sys.platform == "darwin" else "Control"
        for i, (key, _) in enumerate(NAV, start=1):
            self.bind_all(f"<{mod}-Key-{i}>", lambda e, k=key: self.show(k))
        self.bind_all(f"<{mod}-o>", lambda e: (self.show("library"), self.screens["library"].import_files()))
        self.bind_all("<Key>", self._on_key, add="+")

    def _on_key(self, event):
        """Route quiz shortcuts (QZ-05) to the quiz screen when it is visible."""
        if self.current != "quiz":
            return
        w = self.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        self.screens["quiz"].on_key(event)

    # ------------------------------------------------------------- status
    def tree_scene(self, state=None, **over) -> Scene:
        st = state or self.core.economy.state()
        seasons = self.setting("seasons", "1") == "1"
        return Scene(seed=st.seed, growth_points=st.growth_points, health=st.health, stage=st.stage,
                     equipped=st.equipped, subject_growth=st.subject_growth,
                     season=eco.season_for(self.core.repo.now()) if seasons else None,
                     show_subjects=self.setting("subject_colours", "1") == "1", name=st.name, **over)

    def refresh_status(self):
        if not hasattr(self, "top_acorns"):
            return
        st = self.core.economy.state()
        self.top_acorns.configure(text=str(st.balance))
        self.top_water.configure(text=f"{st.water:.0f}")
        self.top_water_bar.set(st.water / 100)
        self.top_health.configure(text=f"{eco.HEALTH_ICONS[st.health]} {st.health} · {st.stage_name}")
        return st

    def _poll(self):
        self.workers.drain()
        self.after(30, self._poll)  # NFR-10: worker results handed back via after()

    # ---------------------------------------------------------------- jobs
    def run(self, name: str, fn: Callable, *args, on_done=None, on_error=None, progress=False, **kwargs):
        """Run slow work on a worker thread (UI-04). With progress=True, fn receives a
        `progress(fraction, message)` callback that updates the top bar safely."""
        self.jobs[name] = {"p": 0.0, "msg": "Working…"}
        self._show_jobs()

        def prog(frac, msg=""):
            def upd():
                if name in self.jobs:
                    self.jobs[name] = {"p": frac, "msg": msg}
                    self._show_jobs()
            self.workers.post(upd)

        if progress:
            user_prog = progress if callable(progress) else None

            def both(frac, msg=""):
                prog(frac, msg)
                if user_prog:
                    user_prog(frac, msg)
            kwargs["progress"] = both

        def ok(res):
            self.jobs.pop(name, None)
            self._show_jobs()
            if on_done:
                on_done(res)

        def err(msg):
            self.jobs.pop(name, None)
            self._show_jobs()
            if on_error:
                on_error(msg)
            else:
                self.toast.show(msg, "error", 6000)

        return self.workers.submit(fn, *args, on_done=ok, on_error=err, **kwargs)

    def _show_jobs(self):
        if not self.jobs:
            self.top_job.configure(text="")
            self.top_job_bar.pack_forget()
            return
        name, j = next(iter(self.jobs.items()))
        more = f" (+{len(self.jobs) - 1} more)" if len(self.jobs) > 1 else ""
        self.top_job.configure(text=f"⏳ {j['msg']}{more}")
        if not self.top_job_bar.winfo_ismapped():
            self.top_job_bar.pack(side="right", padx=4, before=self.top_job)
        self.top_job_bar.set(max(0.02, min(1.0, j["p"])))

    # -------------------------------------------------------------- speech
    def speak(self, text: str, on_sentence=None, on_done=None):
        tts = self.core.tts
        if tts.engine() == "none":
            self.toast.show("No offline voice found. Run the setup script to download the Piper voice.", "error")
            return
        post = self.workers.post
        tts.speak(text,
                  on_sentence=(lambda i, s: post(lambda: on_sentence(i, s))) if on_sentence else None,
                  on_done=(lambda: post(on_done)) if on_done else None,
                  on_error=lambda m: post(lambda: self.toast.show(m, "error")))

    # ------------------------------------------------------------- imports
    def _on_drop(self, event):
        paths = list(self.tk.splitlist(event.data))
        self.show("library")
        self.screens["library"].import_paths(paths)

    # ------------------------------------------------------------- network
    def _incoming_pack(self, pack, desc, addr):
        from .screens.nearby import accept_pack_dialog
        accept_pack_dialog(self, pack, desc, f"{desc['sender']} ({addr})")

    def _group_invite(self, invite, addr):
        from .screens.nearby import group_invite_dialog
        group_invite_dialog(self, invite, addr)

    # --------------------------------------------------------------- reset
    def restart(self):
        """Used after restoring a backup or deleting all data."""
        self.on_close(exit_process=False)
        if sys.platform.startswith("win"):  # execv is unreliable on Windows: start a fresh process instead
            import subprocess
            subprocess.Popen([sys.executable] + sys.argv)
            os._exit(0)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    def on_close(self, exit_process=True):
        try:
            self.core.tts.stop()
            if self.setting("unload_on_exit", "1") == "1" and self.core.ai.status().get("running"):
                self.core.ai.unload()
        except Exception:  # noqa: BLE001
            pass
        self.workers.shutdown()
        self.core.close()
        try:
            self.destroy()
        except tk.TclError:
            pass
