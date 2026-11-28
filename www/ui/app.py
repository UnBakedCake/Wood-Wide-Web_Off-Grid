"""Main window: sidebar, top bar and screens (UI-01, UI-02, ECO-03, SET-01, SET-03)."""
from __future__ import annotations

import logging
import os
import sys
import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from .. import APP_NAME, config
from ..services import Core
from ..services import economy as eco
from ..services.network import NetworkService, network_connected
from ..tree.render import Scene
from ..workers import Workers
from . import theme as T
from .widgets import Btn, Label, Toast, confirm, keyboardify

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
        """Text size / font changes apply across the app (SET-07, SET-08). Fonts update live;
        screens are rebuilt so wrap widths follow the new size."""
        self._apply_appearance_settings()
        cur = self.current
        for s in self.screens.values():
            s.destroy()
        self.screens.clear()
        self.current = None
        self.show(cur or "settings")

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
        self.show("tree")
        self.refresh_status()
        if self.setting("low_spec", "0") != "1" and self.setting("auto_start_ai", "1") == "1":
            # start the local AI if it's installed but not running, then refresh the status badge
            self.workers.submit(self.core.ai.ensure_running, on_done=lambda ok: ok and self._status_loop(once=True))
        self._status_loop()

    def _build_sidebar(self):
        sb = ctk.CTkFrame(self, fg_color=T.SIDEBAR, corner_radius=0, width=200)
        sb.grid(row=0, column=0, rowspan=2, sticky="nsw")
        sb.grid_propagate(False)
        ctk.CTkLabel(sb, text="🌳 Wood\nWide Web", font=T.font("h2"), text_color=T.ON_DARK,
                     justify="left").pack(anchor="w", padx=18, pady=(22, 18))
        self.nav_buttons = {}
        for i, (key, label) in enumerate(NAV, start=1):
            b = ctk.CTkButton(sb, text=label, anchor="w", font=T.font("h3"), fg_color="transparent",
                              hover_color=T.SIDEBAR_HOVER, text_color=T.ON_DARK, corner_radius=8,
                              height=max(38, T.px(40)), border_color=T.FOCUS, border_width=0,
                              command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[key] = b
        mod = "⌘" if sys.platform == "darwin" else "Ctrl+"
        ctk.CTkLabel(sb, text=f"Shortcuts: {mod}1–{mod}7 switch\nscreens · {mod}O import",
                     font=T.font("small"), text_color="#D8E4D0", justify="left").pack(side="bottom", anchor="w",
                                                                                       padx=18, pady=16)
        keyboardify(sb)

    def _build_topbar(self):
        top = ctk.CTkFrame(self, fg_color=T.SURFACE, corner_radius=0, height=58, border_width=0)
        top.grid(row=0, column=1, sticky="ew")
        top.grid_propagate(False)
        self.top_acorns = Label(top, "🌰 0 acorns", "h3")
        self.top_acorns.pack(side="left", padx=(20, 14))
        self.top_water = Label(top, "💧 Water 0/100", "body")
        self.top_water.pack(side="left", padx=8)
        self.top_health = Label(top, "", "body")
        self.top_health.pack(side="left", padx=8)
        self.top_job = Label(top, "", "small")
        self.top_job.pack(side="left", padx=12)
        self.top_job_bar = ctk.CTkProgressBar(top, width=120, progress_color=T.PRIMARY, fg_color=T.SURFACE_2)
        self.top_offline = Label(top, "", "small")
        self.top_offline.pack(side="right", padx=(8, 20))
        self.top_ai = Label(top, "AI: checking…", "small")
        self.top_ai.pack(side="right", padx=8)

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
        self.top_acorns.configure(text=f"🌰 {st.balance} acorns")
        self.top_water.configure(text=f"💧 Water {st.water:.0f}/100")
        self.top_health.configure(text=f"{eco.HEALTH_ICONS[st.health]} {st.health} · {st.stage_name}")
        return st

    def _status_loop(self, once: bool = False):
        """Light-weight check of AI and network every 20 s (SET-01, SET-03)."""
        def check():
            return self.core.ai.status(max_age=0), network_connected()

        def done(res):
            st, online = res
            low = self.setting("low_spec", "0") == "1"
            if low:
                txt = "🧠 Low-spec mode: offline generator"
            elif st["running"] and st["model_installed"]:
                loaded = " (loaded)" if any(m.startswith(st["model"].split(":")[0]) for m in st["loaded"]) else ""
                txt = f"🧠 AI ready: {st['model']}{loaded}"
            elif st["running"]:
                txt = f"🧠 AI on, but {st['model']} isn't installed"
            else:
                txt = "🧠 AI off — offline generator in use"
            self.top_ai.configure(text=txt)
            self.ai_status = st
            self.top_offline.configure(
                text=("✈ No internet needed · " + ("on a network" if online else "offline")))
        # NFR-17: no background checks while the app sits unfocused
        try:
            focused = self.focus_displayof() is not None
        except (KeyError, tk.TclError):
            focused = True
        if focused or once or not getattr(self, "ai_status", None):
            self.workers.submit(check, on_done=done)
        if not once:
            self.after(20000, self._status_loop)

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
            self.top_job_bar.pack(side="left", padx=4, after=self.top_job)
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
