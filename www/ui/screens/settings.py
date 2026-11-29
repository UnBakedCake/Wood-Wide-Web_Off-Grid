"""Settings, AI status and data ownership (SET-*, PRF-04..07, HLT-08/09)."""
from __future__ import annotations

import subprocess
import sys

import customtkinter as ctk

from ... import config
from ...services import volume
from ...services.profile import ProfileService
from ...tree.render import tree_filename, tree_title
from .. import theme as T
from ..restore import restore_backup
from ..widgets import Btn, Card, Label, Option, Segmented, Switch, ask_text, confirm, segmented_set, tip


class SettingsScreen(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG, corner_radius=0)
        self.app = app
        self.core = app.core
        s = ctk.CTkScrollableFrame(self, fg_color="transparent")
        s.pack(fill="both", expand=True, padx=14, pady=10)
        s.grid_columnconfigure((0, 1), weight=1, uniform="s")

        self._appearance_card(s)
        self._ai_card(s)
        self._voice_card(s)
        self._tree_card(s)
        self._sound_card(s)
        self._data_card(s)
        self._about_card(s)

    def _appearance_card(self, s):
        """Theme, text size, dyslexia font and tree colours."""
        a = self._card(s, 1, 0, "🎨 Appearance & reading")
        Label(a, "Theme", "body").pack(anchor="w", padx=16)
        seg = Segmented(a, ["Light", "Dark", "System"], command=self.set_appearance)
        seg.pack(anchor="w", padx=16, pady=(2, 10))
        segmented_set(seg, self.app.setting("appearance", "Light"))
        Label(a, "Text size", "body").pack(anchor="w", padx=16)
        ts = Segmented(a, list(T.SIZES), command=self.set_text_size)
        ts.pack(anchor="w", padx=16, pady=(2, 10))
        segmented_set(ts, self.app.setting("text_size", "Normal"))
        self.dys = ctk.BooleanVar(value=self.app.setting("dyslexic_font", "0") == "1")
        Switch(a, "Dyslexia-friendly font", command=self.set_dyslexic, variable=self.dys).pack(anchor="w", padx=16,
                                                                                              pady=4)
        fam = T.dyslexic_family(self)
        Label(a, f"Uses {fam}" + ("" if fam.startswith("OpenDyslexic") else
                                  " (run the setup script to bundle OpenDyslexic)"), "small").pack(anchor="w", padx=16)
        self.seasons = ctk.BooleanVar(value=self.app.setting("seasons", "1") == "1")
        Switch(a, "Seasonal leaf colours", command=lambda: self._bool("seasons", self.seasons),
               variable=self.seasons).pack(anchor="w", padx=16, pady=(8, 4))
        self.subj = ctk.BooleanVar(value=self.app.setting("subject_colours", "1") == "1")
        Switch(a, "Colour branches by subject", command=lambda: self._bool("subject_colours", self.subj),
               variable=self.subj).pack(anchor="w", padx=16, pady=(4, 16))

    def _ai_card(self, s):
        """Model choice, low-spec mode and auto-start."""
        ai = self._card(s, 1, 1, "🧠 Local AI")
        self.ai_status = Label(ai, "Checking…", "body", wrap=380)
        self.ai_status.pack(anchor="w", padx=16)
        Label(ai, "Model", "body").pack(anchor="w", padx=16, pady=(8, 0))
        r = ctk.CTkFrame(ai, fg_color="transparent")
        r.pack(fill="x", padx=12)
        self.model_menu = Option(r, list(config.MODELS.values()), command=self.set_model, width=240)
        self.model_menu.set(config.MODELS.get(self.core.ai.model, self.core.ai.model))
        self.model_menu.pack(side="left", padx=4)
        Btn(r, "↻ Refresh", self.refresh_ai, "ghost", width=90).pack(side="left")
        self.low = ctk.BooleanVar(value=self.app.setting("low_spec", "0") == "1")
        Switch(ai, "Low-spec mode (no AI; offline generator only)", command=self.set_low,
               variable=self.low).pack(anchor="w", padx=16, pady=(12, 2))
        Label(ai, "For older or 8 GB laptops. Summaries pick key sentences and questions are made from key terms.",
              "small", wrap=380).pack(anchor="w", padx=16)
        self.autostart = ctk.BooleanVar(value=self.app.setting("auto_start_ai", "1") == "1")
        Switch(ai, "Start the local AI automatically when the app opens",
               command=lambda: self._bool("auto_start_ai", self.autostart), variable=self.autostart).pack(
            anchor="w", padx=16, pady=(10, 2))
        Btn(ai, "Free AI memory now", self.unload, "ghost").pack(anchor="w", padx=16, pady=(10, 4))
        Label(ai, "The model also unloads itself after 5 minutes idle.", "small").pack(anchor="w", padx=16,
                                                                                    pady=(0, 16))

    def _voice_card(self, s):
        """Piper voice and reading speed."""
        v = self._card(s, 2, 0, "🔊 Voice (Piper, offline)")
        self.voice_status = Label(v, "", "small", wrap=380)
        self.voice_status.pack(anchor="w", padx=16)
        names = list(config.VOICES.values())
        self.voice_menu = Option(v, names, command=self.set_voice, width=300)
        self.voice_menu.pack(anchor="w", padx=16, pady=6)
        self.voice_menu.set(config.VOICES.get(self.core.tts.voice, names[0]))
        self.speed_l = Label(v, "", "body")
        self.speed_l.pack(anchor="w", padx=16)
        self.speed = ctk.CTkSlider(v, from_=0.75, to=1.5, number_of_steps=15, command=self.set_speed,
                                   button_color=T.BROWN, progress_color=T.PRIMARY)
        self.speed.set(self.core.tts.speed)
        self.speed.pack(fill="x", padx=16, pady=4)
        self._speed_label()
        Btn(v, "▶ Test voice", lambda: self.app.speak("Hello! I'm reading your notes, right here on your laptop."),
            "secondary").pack(anchor="w", padx=16, pady=(6, 4))
        Btn(v, "Clear audio cache", self.clear_audio, "ghost").pack(anchor="w", padx=16, pady=(0, 16))

    def _tree_card(self, s):
        """Names, holiday mode and the demo clock."""
        t = self._card(s, 2, 1, "🌳 Tree & profile")
        Btn(t, "Rename tree", self.rename_tree, "ghost").pack(anchor="w", padx=16, pady=3)
        Btn(t, "Change display name", self.rename_me, "ghost").pack(anchor="w", padx=16, pady=3)
        Label(t, "Holiday mode pauses water drain while you're away.", "small", wrap=380).pack(anchor="w", padx=16,
                                                                                              pady=(10, 0))
        hr = ctk.CTkFrame(t, fg_color="transparent")
        hr.pack(fill="x", padx=12, pady=4)
        self.holiday_menu = Option(hr, ["3 days", "7 days", "14 days", "30 days"], width=110)
        self.holiday_menu.pack(side="left", padx=4)
        Btn(hr, "Start holiday", self.start_holiday, "secondary", width=120).pack(side="left", padx=4)
        Btn(hr, "End", self.end_holiday, "ghost", width=60).pack(side="left")
        Label(t, "Demo: fast-forward time (also on the Tree screen).", "small").pack(anchor="w", padx=16,
                                                                                  pady=(10, 0))
        fr = ctk.CTkFrame(t, fg_color="transparent")
        fr.pack(fill="x", padx=12, pady=(4, 16))
        for d in (1, 3, 7):
            Btn(fr, f"+{d} d", lambda d=d: self.ff(d), "ghost", width=60).pack(side="left", padx=2)
        Btn(fr, "Reset", self.reset_clock, "ghost", width=70).pack(side="left", padx=2)

    def _sound_card(self, s):
        """Volume for everything, and separately for music, sound effects and the reading voice."""
        c = self._card(s, 3, 0, "🎵 Sound & music", span=2)
        self.mute_var = ctk.BooleanVar(value=volume.muted())
        Switch(c, "Mute all sound", command=lambda: self._set_mute(), variable=self.mute_var).pack(
            anchor="w", padx=16, pady=(0, 4))
        grid = ctk.CTkFrame(c, fg_color="transparent")
        grid.pack(fill="x", padx=8, pady=(4, 14))
        grid.grid_columnconfigure((0, 1), weight=1, uniform="v")
        self.vol_labels: dict[str, ctk.CTkLabel] = {}
        rows = [
            ("master", "🔈 Overall volume", "Turns everything up or down together.", None),
            ("music", "🎵 Background music", "The woodland music that plays while you study.", None),
            ("effects", "🔔 Sound effects", "Quiz reactions, the lumberjack and other short sounds.",
             ("▶ Test", self._test_effect)),
            ("voice", "🗣 Reading voice", "Read-aloud for summaries, slides and questions.",
             ("▶ Test", self._test_voice)),
        ]
        for i, (kind, title, hint, test) in enumerate(rows):
            cell = ctk.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=i // 2, column=i % 2, sticky="ew", padx=8, pady=6)
            head = ctk.CTkFrame(cell, fg_color="transparent")
            head.pack(fill="x")
            Label(head, title, "body").pack(side="left")
            self.vol_labels[kind] = Label(head, "", "body", color=T.MUTED)
            self.vol_labels[kind].pack(side="left", padx=8)
            if test:
                Btn(head, test[0], test[1], "ghost", width=70).pack(side="right")
            row = ctk.CTkFrame(cell, fg_color="transparent")
            row.pack(fill="x")
            sl = ctk.CTkSlider(row, from_=0, to=1, number_of_steps=20, button_color=T.BROWN,
                               progress_color=T.PRIMARY, command=lambda v, k=kind: self._set_volume(k, v))
            sl.set(volume.level(kind))
            sl.pack(side="left", fill="x", expand=True, pady=4)
            Label(cell, hint, "small", wrap=360).pack(anchor="w")
            self._vol_label(kind)

    def _vol_label(self, kind):
        pct = round(volume.level(kind) * 100)
        self.vol_labels[kind].configure(text="off" if pct == 0 else f"{pct}%")

    def _set_volume(self, kind, v):
        volume.set_level(kind, round(float(v) * 20) / 20)
        self._vol_label(kind)

    def _set_mute(self):
        volume.set_muted(bool(self.mute_var.get()))
        self.app.toast.show("All sound is muted." if volume.muted() else "Sound is back on.")

    def _test_effect(self):
        if volume.get("effects") <= 0:
            self.app.toast.show("Sound effects are muted or at 0%. Turn them up to hear the test.", "info")
            return
        from ...services import sfx
        sfx.play(config.ASSETS_DIR / "easter" / "so_close.mp3")

    def _test_voice(self):
        if volume.get("voice") <= 0:
            self.app.toast.show("The reading voice is muted or at 0%. Turn it up to hear the test.", "info")
            return
        self.app.speak("This is how loud I'll read your notes.")

    def _data_card(self, s):
        """Where the data lives, backup, restore and delete."""
        d = self._card(s, 4, 0, "🔒 Where is my data?", span=2)
        self.data_l = Label(d, "", "body", wrap=820)
        self.data_l.pack(anchor="w", padx=16)
        Label(d, "Everything lives in this one folder: one SQLite database and a cache of audio. Nothing is "
                 "uploaded — no analytics, no telemetry, no update checks, no accounts.", "small",
              wrap=820).pack(anchor="w", padx=16, pady=(4, 8))
        dr = ctk.CTkFrame(d, fg_color="transparent")
        dr.pack(fill="x", padx=12, pady=(0, 16))
        Btn(dr, "📂 Show folder", self.open_folder, "ghost").pack(side="left", padx=4)
        Btn(dr, "💾 Export backup…", self.export_backup, "secondary").pack(side="left", padx=4)
        tip(Btn(dr, "🌳 Save backup as tree picture…", self.export_backup_picture, "secondary"),
            "A picture of your tree with your whole library hidden inside it. Restore from it on any laptop. "
            "Keep it private, and send it as a file: chat apps that shrink pictures break the hidden backup."
            ).pack(side="left", padx=4)
        tip(Btn(dr, "📥 Restore backup…", self.import_backup, "ghost"),
            "Restore from a .wwwbackup file or a tree picture made here.").pack(side="left", padx=4)
        Btn(dr, "🗑 Delete all my data", self.delete_all, "danger").pack(side="right", padx=4)

    def _about_card(self, s):
        about = self._card(s, 5, 0, "🌍 About", span=2)
        Label(about, "Wood Wild Web works with Wi-Fi turned off. The only connections it ever makes are to the local "
                     "AI on this laptop (localhost) and, if you turn sharing on, to classmates on your own network. "
                     "Models: Qwen 2.5 7B and Gemma 3 4B, run locally by Ollama.Voice: Piper (rhasspy). Font: OpenDyslexic (SIL OFL). "
                     "See README and CREDITS.", "small", wrap=820).pack(anchor="w", padx=16, pady=(0, 16))

    def _card(self, s, row, col, title, span=1):
        c = Card(s)
        c.grid(row=row, column=col, columnspan=span, sticky="nsew", padx=8, pady=8)
        Label(c, title, "h3").pack(anchor="w", padx=16, pady=(14, 6))
        return c

    def on_show(self):
        info = self.core.profile.data_info()
        self.data_l.configure(text=f"📁 {info['folder']}\nTotal {info['total']} · database {info['database']} · "
                                   f"audio cache {info['audio']} · voices {info['voices']}")
        tts = self.core.tts.status()
        eng = {"piper": "✔ Piper is ready (fully offline).",
               "say": "Piper voice not installed — using the macOS offline voice instead. Run setup to add Piper.",
               "sapi": "Piper voice not installed — using the Windows offline voice instead. Run setup.ps1 to add Piper.",
               "none": "⚠ No offline voice found. Run the setup script."}[tts["engine"]]
        inst = ", ".join(config.VOICES[v] for v in tts["installed_voices"]) or "none"
        self.voice_status.configure(text=f"{eng}\nInstalled Piper voices: {inst}")
        self.refresh_ai()

    # ---------------------------------------------------------------- handlers
    def _bool(self, key, var):
        self.core.repo.set_setting(key, "1" if var.get() else "0")

    def set_appearance(self, v):
        self.core.repo.set_setting("appearance", v)
        ctk.set_appearance_mode(v)
        self.app.apply_text_settings()

    def set_text_size(self, v):
        self.core.repo.set_setting("text_size", v)
        self.app.apply_text_settings()

    def set_dyslexic(self):
        self._bool("dyslexic_font", self.dys)
        self.app.apply_text_settings()

    def refresh_ai(self):
        def done(st):
            if st["running"]:
                name = config.MODELS.get(self.core.ai.model, self.core.ai.model)
                self.model_menu.set(name)
                loaded = ", ".join(config.MODELS.get(m, m) for m in st["loaded"]) or "none (loads on first use)"
                ok = (f"✔ {name} is installed" if st["model_installed"]
                      else f"⚠ {name} isn't downloaded yet. Run the setup script again to add it.")
                self.ai_status.configure(text=f"🟢 The local AI is running on this laptop.\n{ok}"
                                              f"\nLoaded in memory: {loaded}")
            else:
                self.ai_status.configure(text="⚪ The local AI isn't running. Everything still works: quizzes use "
                                              "saved questions and new ones come from the offline generator. "
                                              "Turn on auto-start below, or start the Ollama app, to use the AI.")
        self.app.workers.submit(lambda: self.core.ai.status(max_age=0), on_done=done)

    def set_model(self, name):
        m = next((tag for tag, n in config.MODELS.items() if n == name), name)
        self.core.ai.model = m
        self.core.ai.invalidate()
        self.core.repo.set_setting("model", m)
        self.app.toast.show(f"Using {name} for new summaries and questions.", "ok")
        self.refresh_ai()

    def set_low(self):
        self._bool("low_spec", self.low)

    def unload(self):
        self.app.workers.submit(self.core.ai.unload, on_done=lambda _r: self.app.toast.show("AI memory freed."))

    def set_voice(self, name):
        key = next(k for k, v in config.VOICES.items() if v == name)
        self.core.tts.voice = key
        self.core.repo.set_setting("voice", key)

    def _speed_label(self):
        self.speed_l.configure(text=f"Speed {self.core.tts.speed:.2f}×")

    def set_speed(self, v):
        v = round(float(v) * 20) / 20
        self.core.tts.speed = v
        self.core.repo.set_setting("speed", v)
        self._speed_label()

    def clear_audio(self):
        self.core.tts.clear_cache()
        self.on_show()

    def rename_tree(self):
        n = ask_text(self, "Rename tree", "New name for your tree:", self.core.economy.state().name)
        if n and n.strip():
            self.core.repo.rename_tree(n.strip()[:40])
            self.app.refresh_status()

    def rename_me(self):
        n = ask_text(self, "Display name", "Name shown to classmates nearby:", self.app.setting("display_name", ""))
        if n and n.strip():
            self.core.repo.set_setting("display_name", n.strip()[:40])
            if self.core.network.server:
                self.core.network.refresh_advert()

    def start_holiday(self):
        days = int(self.holiday_menu.get().split()[0])
        self.core.economy.set_holiday(days)
        self.app.toast.show(f"Holiday mode on for {days} days — your tree won't get thirsty.", "ok")

    def end_holiday(self):
        self.core.economy.set_holiday(0)
        self.app.toast.show("Holiday mode off.")

    def ff(self, d):
        self.core.economy.fast_forward(d)
        self.app.refresh_status()
        self.app.toast.show(f"Jumped {d} day(s) ahead.")

    def reset_clock(self):
        self.core.economy.reset_clock()
        self.app.refresh_status()

    def open_folder(self):
        if sys.platform.startswith("win"):
            import os
            os.startfile(str(config.DATA_DIR))  # type: ignore[attr-defined]
            return
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(config.DATA_DIR)])

    def export_backup(self):
        path = ctk.filedialog.asksaveasfilename(defaultextension=".wwwbackup",
                                                filetypes=[("Wood Wild Web backup", "*.wwwbackup")],
                                                initialfile="WoodWildWeb backup.wwwbackup")
        if path:
            self.app.run("backup", self.core.profile.export_backup, path,
                         on_done=lambda p: self.app.toast.show(f"Backup saved to {p}", "ok"))

    def export_backup_picture(self):
        """The tree picture is the save file: the whole backup is hidden in its pixels."""
        person = self.app.setting("display_name", "")
        path = ctk.filedialog.asksaveasfilename(
            defaultextension=".png", filetypes=[("PNG picture", "*.png")],
            initialfile=tree_filename(person).replace(".png", " (backup).png"))
        if not path:
            return
        scene = self.app.tree_scene()
        self.app.run("backup-picture", self.core.profile.export_backup_picture, path, scene, tree_title(person),
                     on_done=lambda p: self.app.toast.show(
                         f"Backup hidden in your tree picture: {p}. Keep it private — it holds your whole "
                         "library.", "ok", 8000))

    def import_backup(self):
        restore_backup(self.app, self)

    def delete_all(self):
        if not confirm(self, "Delete all your data?", "This permanently removes your decks, questions, tree, acorns, "
                                                       "settings and cached audio from this device. It can't be "
                                                       "undone. (Export a backup first if you might want it back.)",
                       ok="Delete everything", danger=True):
            return
        self.app.core.close()
        ProfileService.delete_all_data()
        self.app.restart()
