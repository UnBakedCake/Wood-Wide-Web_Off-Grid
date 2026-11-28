"""Shared widgets: keyboard-focusable buttons (UI-06), cards, dialogs, toasts, audio bar."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from . import icons
from . import theme as T


# ------------------------------------------------------------------ focus
def _focus_ring(widget, on: bool) -> None:
    try:
        if on:
            if not hasattr(widget, "_www_border"):
                widget._www_border = (widget.cget("border_width"), widget.cget("border_color"))
            widget.configure(border_width=3, border_color=T.FOCUS)
        elif hasattr(widget, "_www_border"):
            bw, bc = widget._www_border
            widget.configure(border_width=bw, border_color=bc)
    except (ValueError, tk.TclError):
        pass


def keyboardify(root) -> None:
    """Make every CTk control in `root` reachable with Tab and usable with Enter/Space (UI-06)."""
    stack = [root]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        if getattr(w, "_www_kb", False):
            continue
        target = getattr(w, "_canvas", None)
        action = None
        if isinstance(w, ctk.CTkButton):
            action = lambda e, w=w: (w.invoke() if w.cget("state") != "disabled" else None, "break")[1]
        elif isinstance(w, (ctk.CTkSwitch, ctk.CTkCheckBox)):
            action = lambda e, w=w: (w.toggle(), "break")[1]
        elif isinstance(w, ctk.CTkOptionMenu):
            action = lambda e, w=w: (w._open_dropdown_menu(), "break")[1]
        elif isinstance(w, ctk.CTkRadioButton):
            action = lambda e, w=w: (w.invoke(), "break")[1]
        elif isinstance(w, ctk.CTkSlider):
            if target is not None:
                target.configure(takefocus=1)

                def step(e, w=w, d=1):
                    lo, hi = w._from_, w._to
                    n = w._number_of_steps or 20
                    v = w.get() + d * (hi - lo) / n
                    w.set(max(lo, min(hi, v)))
                    if w._command:
                        w._command(w.get())
                    return "break"
                target.bind("<Right>", lambda e, s=step: s(e, d=1))
                target.bind("<Up>", lambda e, s=step: s(e, d=1))
                target.bind("<Left>", lambda e, s=step: s(e, d=-1))
                target.bind("<Down>", lambda e, s=step: s(e, d=-1))
                target.bind("<FocusIn>", lambda e, w=w: w.configure(button_color=T.FOCUS))
                target.bind("<FocusOut>", lambda e, w=w: w.configure(button_color=T.BROWN))
            w._www_kb = True
            continue
        if action is None or target is None:
            continue
        w._www_kb = True
        target.configure(takefocus=1)
        target.bind("<Return>", action)
        target.bind("<KP_Enter>", action)
        target.bind("<space>", action)
        target.bind("<FocusIn>", lambda e, w=w: _focus_ring(w, True))
        target.bind("<FocusOut>", lambda e, w=w: _focus_ring(w, False))


# ------------------------------------------------------------------ basics
class _IconText:
    """Mixin for CTkButton/CTkLabel: a leading emoji in the text ('✨ Summarise') is shown as the matching
    line icon instead, on creation and on every later configure(text=...). The icon takes the text's
    colour unless icon_color is given."""

    def _init_icon(self, kw: dict, icon_name: Optional[str], icon_color) -> dict:
        self._icon_color = icon_color
        self._fixed_icon = icon_name  # an icon given by name stays when the text changes
        self._auto_icon = False
        name, kw["text"] = icons.split_icon(kw.get("text", ""))
        self._set_icon(kw, icon_name or name, kw.get("text_color", T.TEXT), kw.get("font") or T.font("button"))
        return kw

    def _set_icon(self, kw: dict, name: Optional[str], text_colour, font) -> None:
        img = icons.icon(name, icons.size_for(font), self._icon_color or text_colour) if name else None
        if img is not None:
            kw.setdefault("image", img)
            kw.setdefault("compound", "left")
        elif "image" not in kw and self._auto_icon:
            kw["image"] = ""  # the new text has no icon: drop the old one ("" clears it in Tk)
        self._auto_icon = img is not None

    def _icon_args(self, kw: dict) -> dict:
        if "text" in kw:
            name, kw["text"] = icons.split_icon(kw["text"])
            self._set_icon(kw, name or self._fixed_icon, kw.get("text_color") or self.cget("text_color"),
                           kw.get("font") or self.cget("font"))
        return kw


class IconButton(_IconText, ctk.CTkButton):
    def __init__(self, master, icon: Optional[str] = None, icon_color=None, **kw):
        super().__init__(master, **self._init_icon(kw, icon, icon_color))

    def configure(self, require_redraw=False, **kw):
        return super().configure(require_redraw=require_redraw, **self._icon_args(kw))


class IconLabel(_IconText, ctk.CTkLabel):
    """Labels have no gap between image and text, so one is added when there's an icon."""

    def __init__(self, master, icon: Optional[str] = None, icon_color=None, **kw):
        super().__init__(master, **self._gap(self._init_icon(kw, icon, icon_color)))

    def configure(self, require_redraw=False, **kw):
        return super().configure(require_redraw=require_redraw, **self._gap(self._icon_args(kw)))

    def _gap(self, kw):
        if kw.get("text") and self._auto_icon:
            kw["text"] = "  " + kw["text"].lstrip()
        return kw


def Btn(master, text, command=None, kind="primary", width=None, icon: Optional[str] = None,
        **kw) -> ctk.CTkButton:
    colours = {
        "primary": (T.PRIMARY, T.PRIMARY_HOVER, T.ON_DARK),
        "secondary": (T.BROWN, T.BROWN_HOVER, T.ON_DARK),
        "ghost": (T.SURFACE_2, T.BORDER, T.TEXT),
        "danger": (T.DANGER, T.DANGER_HOVER, T.ON_DARK),
    }[kind]
    args = dict(text=text, command=command, fg_color=colours[0], hover_color=colours[1], text_color=colours[2],
                font=T.font("button"), corner_radius=8, height=max(32, T.px(34)), border_width=0,
                border_color=T.FOCUS)
    if width:
        args["width"] = width
    args.update(kw)
    return IconButton(master, icon=icon, **args)


def Label(master, text="", style="body", color=None, wrap=None, icon: Optional[str] = None, **kw) -> ctk.CTkLabel:
    args = dict(text=text, font=T.font(style), text_color=color or (T.MUTED if style == "small" else T.TEXT),
                justify="left", anchor="w")
    if wrap:
        args["wraplength"] = T.px(wrap)
    args.update(kw)
    return IconLabel(master, icon=icon, **args)


def Card(master, **kw) -> ctk.CTkFrame:
    args = dict(fg_color=T.SURFACE, corner_radius=14, border_width=1, border_color=T.BORDER)
    args.update(kw)
    return ctk.CTkFrame(master, **args)


def Option(master, values, command=None, width=180, variable=None) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(master, values=values or ["—"], command=command, width=width, variable=variable,
                             font=T.font("body"), dropdown_font=T.font("body"), fg_color=T.BROWN,
                             button_color=T.BROWN_HOVER, button_hover_color=T.BROWN_HOVER,
                             text_color=T.ON_DARK, height=max(32, T.px(32)))


def Segmented(master, values, command=None, variable=None) -> ctk.CTkSegmentedButton:
    seg = ctk.CTkSegmentedButton(master, values=values, command=command, variable=variable, font=T.font("body"),
                                 selected_color=T.PRIMARY, selected_hover_color=T.PRIMARY_HOVER,
                                 unselected_color=T.SURFACE_2, unselected_hover_color=T.BORDER,
                                 text_color=(T.TEXT[0], T.TEXT[1]), height=max(32, T.px(32)))
    # make each segment keyboard-usable
    for b in seg._buttons_dict.values():
        b.configure(text_color=T.TEXT)
    seg.after(10, lambda: _seg_colours(seg))
    return seg


def _seg_colours(seg):
    try:
        cur = seg.get()
        for v, b in seg._buttons_dict.items():
            b.configure(text_color=T.ON_DARK if v == cur else T.TEXT)
    except tk.TclError:
        pass


def segmented_set(seg, value):
    seg.set(value)
    _seg_colours(seg)


def Switch(master, text, command=None, variable=None) -> ctk.CTkSwitch:
    return ctk.CTkSwitch(master, text=text, command=command, variable=variable, font=T.font("body"),
                         text_color=T.TEXT, progress_color=T.PRIMARY, button_color=T.BROWN,
                         button_hover_color=T.BROWN_HOVER)


def Textbox(master, height=200, **kw) -> ctk.CTkTextbox:
    tb = ctk.CTkTextbox(master, height=height, font=T.font("body"), fg_color=T.SURFACE, text_color=T.TEXT,
                        border_width=1, border_color=T.BORDER, wrap="word", corner_radius=10, **kw)
    return tb


def Progress(master, **kw) -> ctk.CTkProgressBar:
    args = dict(progress_color=T.PRIMARY, fg_color=T.SURFACE_2)
    args.update(kw)
    return ctk.CTkProgressBar(master, **args)


# ----------------------------------------------------------------- dialogs
class Dialog(ctk.CTkToplevel):
    def __init__(self, master, title: str, width=460):
        super().__init__(master)
        self.title(title)
        self.configure(fg_color=T.BG)
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.result = None
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=22, pady=18)
        self.bind("<Escape>", lambda e: self.close(None))
        self.protocol("WM_DELETE_WINDOW", lambda: self.close(None))
        self.preferred_width = width  # note: never assign self._w — Tk uses it for the window name

    def show(self):
        keyboardify(self)
        self.update_idletasks()
        m = self.master.winfo_toplevel()
        x = m.winfo_rootx() + (m.winfo_width() - self.winfo_reqwidth()) // 2
        y = m.winfo_rooty() + (m.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.after(50, self._grab)
        self.wait_window()
        return self.result

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
            first = self._first_focus()
            if first is not None:
                first.focus_set()
        except tk.TclError:
            pass

    def _first_focus(self):
        return getattr(self, "focus_target", None)

    def close(self, result):
        self.result = result
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


def confirm(master, title: str, message: str, ok="OK", cancel="Cancel", danger=False) -> bool:
    d = Dialog(master, title)
    Label(d.body, title, "h3").pack(anchor="w")
    Label(d.body, message, wrap=400).pack(anchor="w", pady=(6, 16))
    row = ctk.CTkFrame(d.body, fg_color="transparent")
    row.pack(fill="x")
    Btn(row, cancel, lambda: d.close(False), "ghost", width=110).pack(side="right")
    okb = Btn(row, ok, lambda: d.close(True), "danger" if danger else "primary", width=110)
    okb.pack(side="right", padx=8)
    d.focus_target = okb._canvas
    d.bind("<Return>", lambda e: d.close(True))
    return bool(d.show())


def ask_text(master, title: str, prompt: str, initial: str = "", ok="Save") -> Optional[str]:
    d = Dialog(master, title)
    Label(d.body, prompt, wrap=400).pack(anchor="w", pady=(0, 8))
    e = ctk.CTkEntry(d.body, width=400, font=T.font("body"))
    e.insert(0, initial)
    e.pack(fill="x")
    row = ctk.CTkFrame(d.body, fg_color="transparent")
    row.pack(fill="x", pady=(14, 0))
    Btn(row, "Cancel", lambda: d.close(None), "ghost", width=110).pack(side="right")
    Btn(row, ok, lambda: d.close(e.get()), width=110).pack(side="right", padx=8)
    e.bind("<Return>", lambda ev: d.close(e.get()))
    d.focus_target = e
    d.after(80, lambda: (e.select_range(0, "end"), e.icursor("end")))
    return d.show()


def info(master, title: str, message: str) -> None:
    d = Dialog(master, title)
    Label(d.body, title, "h3").pack(anchor="w")
    Label(d.body, message, wrap=400).pack(anchor="w", pady=(6, 16))
    b = Btn(d.body, "OK", lambda: d.close(True), width=110)
    b.pack(anchor="e")
    d.focus_target = b._canvas
    d.bind("<Return>", lambda e: d.close(True))
    d.show()


class Tooltip:
    """A short explanation that appears when the pointer rests on a widget. Only one is ever on screen."""

    _showing = None  # the Tooltip whose window is open

    def __init__(self, widget, text: str, delay: int = 450):
        self.widget, self.text, self.delay = widget, text, delay
        self.win = None
        self._job = None
        stack = [widget]
        while stack:  # CustomTkinter widgets are built from several Tk widgets; bind them all
            w = stack.pop()
            stack.extend(w.winfo_children())
            for seq, fn in (("<Enter>", self._schedule), ("<Leave>", self.hide), ("<ButtonPress>", self.hide)):
                tk.Misc.bind(w, seq, fn, add="+")  # plain Tk bind: some CTk widgets refuse .bind()

    def _schedule(self, _e=None):
        self._cancel()
        self._job = self.widget.after(self.delay, self.show)

    def _cancel(self):
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None

    def show(self):
        if self.win is not None or not self.widget.winfo_exists():
            return
        if Tooltip._showing is not None and Tooltip._showing is not self:
            Tooltip._showing.hide()  # never stack two boxes on top of each other
        Tooltip._showing = self
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        self.win.attributes("-topmost", True)
        bg, fg = T.resolve(T.SIDEBAR), T.ON_DARK
        tk.Label(self.win, text=self.text, bg=bg, fg=fg, font=T.font("small"), justify="left",
                 wraplength=T.px(300), padx=10, pady=6).pack()
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.win.geometry(f"+{x}+{y}")

    def hide(self, _e=None):
        self._cancel()
        if Tooltip._showing is self:
            Tooltip._showing = None
        if self.win is not None:
            self.win.destroy()
            self.win = None


def tip(widget, text: str):
    """Attach a hover explanation to a widget and return the widget, so it can be chained."""
    Tooltip(widget, text)
    return widget


class Toast:
    """Friendly, non-blocking messages (UI-05). Never shows stack traces."""

    def __init__(self, root):
        self.root = root
        self.frame = None
        self._after = None

    def show(self, text: str, kind: str = "info", ms: int = 4200):
        icon = {"info": "ℹ︎", "ok": "✔", "error": "⚠", "acorn": "🌰"}.get(kind, "ℹ︎")
        colours = {"info": (T.SURFACE_2, T.TEXT), "ok": (T.CORRECT_BG, T.CORRECT_FG),
                   "error": (T.WRONG_BG, T.WRONG_FG), "acorn": (T.SURFACE_2, T.TEXT)}[kind]
        if self.frame is not None:
            self.frame.destroy()
        self.frame = ctk.CTkFrame(self.root, fg_color=colours[0], corner_radius=12, border_width=1,
                                  border_color=T.BORDER)
        Label(self.frame, f"{icon}  {text}", "body", color=colours[1], wrap=520).pack(padx=16, pady=10)
        self.frame.place(relx=0.5, rely=1.0, y=-24, anchor="s")
        self.frame.lift()
        if self._after:
            self.root.after_cancel(self._after)
        self._after = self.root.after(ms, self.hide)

    def hide(self):
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None


# ------------------------------------------------------------- audio bar
class AudioBar(ctk.CTkFrame):
    """Play / pause / stop and speed for read-aloud (TTS-03, TTS-04)."""

    def __init__(self, master, app, get_text: Callable[[], str], on_sentence=None, label="Read aloud"):
        super().__init__(master, fg_color="transparent")
        self.app, self.get_text, self.on_sentence = app, get_text, on_sentence
        self.play_b = Btn(self, f"▶  {label}", self.play, "secondary", width=150)
        self.play_b.pack(side="left")
        self.pause_b = Btn(self, "⏸  Pause", self.pause, "ghost", width=100)
        self.pause_b.pack(side="left", padx=6)
        self.stop_b = Btn(self, "⏹  Stop", self.stop, "ghost", width=90)
        self.stop_b.pack(side="left")
        self.status = Label(self, "", "small")
        self.status.pack(side="left", padx=10)

    def play(self):
        text = self.get_text()
        if not text.strip():
            self.app.toast.show("There's nothing to read yet.", "info")
            return
        self.app.speak(text, on_sentence=self._sentence, on_done=self._done)
        self.status.configure(text=f"Speaking · {self.app.core.tts.speed:.2f}×")

    def _sentence(self, i, s):
        if self.on_sentence:
            self.on_sentence(i, s)

    def _done(self):
        self.status.configure(text="")
        if self.on_sentence:
            self.on_sentence(-1, "")

    def pause(self):
        tts = self.app.core.tts
        if tts.paused:
            tts.resume()
            self.pause_b.configure(text="⏸  Pause")
            self.status.configure(text="Speaking")
        else:
            tts.pause()
            self.pause_b.configure(text="▶  Resume")
            self.status.configure(text="Paused")

    def stop(self):
        self.app.core.tts.stop()
        self.pause_b.configure(text="⏸  Pause")
        self._done()
