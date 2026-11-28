"""Woodland look (UI-03), text sizes (SET-07), dyslexia font (SET-08), light/dark (SET-06).

Colours are (light, dark) pairs. Body text meets WCAG AA 4.5:1 on its background (NFR-15)."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import customtkinter as ctk

from .. import config

log = logging.getLogger(__name__)

BG = ("#F6F1E7", "#1B211D")
SURFACE = ("#FFFDF8", "#252D27")
SURFACE_2 = ("#EDE5D6", "#2E3830")
SIDEBAR = ("#2F4A33", "#141B16")
SIDEBAR_HOVER = ("#3F6045", "#24302A")
SIDEBAR_ACTIVE = ("#557A4C", "#33503A")
TEXT = ("#2A2620", "#ECE7DC")
MUTED = ("#5B5347", "#B8B1A3")
ON_DARK = "#F6F1E7"
PRIMARY = ("#2F6B3A", "#2F6B3A")
PRIMARY_HOVER = ("#24552D", "#3C8049")
BROWN = ("#6B4A2B", "#80593A")
BROWN_HOVER = ("#583C22", "#94694A")
ACCENT = ("#B8860B", "#D9A73A")
FOCUS = ("#C77700", "#FFB84D")
BORDER = ("#D8CDB8", "#3A463D")
DANGER = ("#9B2C1C", "#B5402D")
DANGER_HOVER = ("#7E2416", "#C9523E")
CORRECT_BG = ("#DCEFD7", "#1F3A24")
CORRECT_FG = ("#1C4A24", "#C4E8C9")
WRONG_BG = ("#F7DFD5", "#47241D")
WRONG_FG = ("#7A2414", "#F6CDBF")
WATER = ("#2B6CB0", "#5BA3E6")

SIZES = {"Small": 0.85, "Normal": 1.0, "Large": 1.2, "Extra large": 1.4}
BASE = {"body": 14, "small": 12, "h1": 26, "h2": 20, "h3": 16, "big": 34, "button": 14, "mono": 13, "option": 15}

_fonts: dict[str, ctk.CTkFont] = {}
_state = {"scale": 1.0, "family": None}


def register_bundled_fonts() -> list[str]:
    """Make fonts in assets/fonts available to Tk without installing them (SET-08)."""
    found = []
    if not config.FONTS_DIR.exists():
        return found
    files = [p for p in config.FONTS_DIR.glob("*") if p.suffix.lower() in (".otf", ".ttf")]
    if not files:
        return found
    if sys.platform == "darwin":
        try:
            import ctypes
            import ctypes.util
            cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
            ct = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreText"))
            cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
            cf.CFURLCreateFromFileSystemRepresentation.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                                                   ctypes.c_long, ctypes.c_bool]
            ct.CTFontManagerRegisterFontsForURL.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
            ct.CTFontManagerRegisterFontsForURL.restype = ctypes.c_bool
            for f in files:
                b = str(f).encode()
                url = cf.CFURLCreateFromFileSystemRepresentation(None, b, len(b), False)
                if ct.CTFontManagerRegisterFontsForURL(url, 1, None):  # process scope
                    found.append(f.name)
        except Exception as exc:  # noqa: BLE001
            log.info("Font registration failed: %s", exc)
    elif sys.platform.startswith("win"):
        try:
            import ctypes
            FR_PRIVATE = 0x10  # visible to this process only; nothing is installed system-wide
            for f in files:
                if ctypes.windll.gdi32.AddFontResourceExW(str(f), FR_PRIVATE, 0):
                    found.append(f.name)
        except Exception as exc:  # noqa: BLE001
            log.info("Font registration failed: %s", exc)
    return found


def dyslexic_family(root) -> str:
    import tkinter.font as tkfont
    fams = set(tkfont.families(root))
    for f in ("OpenDyslexic", "OpenDyslexic3", "OpenDyslexicAlta", "Comic Sans MS", "Verdana"):
        if f in fams:
            return f
    return "Helvetica"


def init_fonts(scale: float = 1.0, family: str | None = None) -> None:
    _state["scale"], _state["family"] = scale, family
    for name, size in BASE.items():
        weight = "bold" if name in ("h1", "h2", "h3", "big", "button") else "normal"
        fam = family or ((("Consolas" if sys.platform.startswith("win") else "Menlo")) if name == "mono" else None)
        kwargs = {"size": round(size * scale), "weight": weight}
        if fam:
            kwargs["family"] = fam
        if name in _fonts:
            _fonts[name].configure(**kwargs)
        else:
            _fonts[name] = ctk.CTkFont(**kwargs)
    if family is None:
        default = ctk.CTkFont().cget("family")
        for name, f in _fonts.items():
            if name != "mono":
                f.configure(family=default)


def font(name: str = "body") -> ctk.CTkFont:
    return _fonts[name]


def scale() -> float:
    return _state["scale"]


def px(n: float) -> int:
    """Scale a wraplength or size with the text size setting."""
    return int(n * _state["scale"])


def resolve(color) -> str:
    if isinstance(color, (tuple, list)):
        return color[1] if ctk.get_appearance_mode() == "Dark" else color[0]
    return color
