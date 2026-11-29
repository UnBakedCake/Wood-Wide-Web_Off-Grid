"""One consistent set of line icons (Lucide, ISC licence) instead of emoji, which every platform draws
in a different style and size. Icons are rendered from assets/icons/lucide.ttf with Pillow, in the
theme's light and dark colours, so nothing is installed system-wide.

Text that starts with an emoji ("✨ Summarise") gets that emoji swapped for its icon automatically by
widgets.Btn and widgets.Label; see EMOJI below."""
from __future__ import annotations

import functools
import json
import logging
from typing import Optional

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

from .. import config
from . import theme as T

log = logging.getLogger(__name__)

ICON_DIR = config.ASSETS_DIR / "icons"

# emoji or symbol at the start of a label -> Lucide icon name
EMOJI = {
    "✔": "check", "✘": "x", "🌰": "nut", "🌳": "tree-deciduous", "✨": "sparkles", "↻": "refresh-cw",
    "❓": "circle-help", "⚠": "triangle-alert", "🍄": "users", "💧": "droplet", "📚": "library",
    "📄": "file-text", "🎁": "package", "🌱": "sprout", "🔒": "lock", "⏸": "pause", "📈": "chart-line",
    "🚩": "flag", "🔥": "flame", "🛒": "shopping-basket", "⚙︎": "settings", "⚙": "settings",
    "📅": "calendar", "🔁": "repeat", "🔊": "volume-2", "🏷": "tag", "💾": "save", "📁": "folder",
    "🎯": "target", "🎲": "dices", "⏹": "square", "⏳": "hourglass", "👋": "hand", "🎉": "party-popper",
    "⬇": "download", "🎧": "headphones", "🔑": "key-round", "🗒": "sticky-note", "📊": "presentation",
    "📕": "book", "📝": "file-pen", "🕑": "clock", "🖼": "image", "⏩": "fast-forward", "🏖": "tree-palm",
    "➜": "arrow-right", "🤝": "handshake", "🎨": "palette", "🧠": "brain", "📂": "folder-open",
    "📥": "upload", "🗑": "trash-2", "🌍": "globe", "🎀": "ribbon", "🦉": "bird", "🪴": "flower-2",
    "🍃": "leaf", "🌄": "mountain-snow", "🥀": "leaf", "💤": "moon", "←": "arrow-left", "▲": "chevron-up",
    "▼": "chevron-down", "▶": "play", "🟢": "circle", "🟡": "circle", "🔴": "circle", "⚪": "circle",
    "ℹ︎": "info", "ℹ": "info", "📋": "clipboard-list", "✏": "pencil", "➕": "plus",
}
_LEADING = sorted(EMOJI, key=len, reverse=True)
_VARIATION = "︎️"


def split_icon(text: str) -> tuple[Optional[str], str]:
    """'✨ Summarise' -> ('sparkles', 'Summarise'); text without a leading emoji -> (None, text)."""
    if not isinstance(text, str):
        return None, text
    stripped = text.lstrip()
    for e in _LEADING:
        if stripped.startswith(e):
            rest = stripped[len(e):].lstrip(_VARIATION).lstrip()
            return EMOJI[e], rest
    return None, text


@functools.lru_cache(maxsize=1)
def _codepoints() -> dict[str, int]:
    try:
        return json.loads((ICON_DIR / "codepoints.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.info("Icon font not available (%s); falling back to text only", exc)
        return {}


@functools.lru_cache(maxsize=16)
def _font(px: int):
    return ImageFont.truetype(str(ICON_DIR / "lucide.ttf"), px)


@functools.lru_cache(maxsize=512)
def _render(name: str, px: int, colour: str) -> Optional[Image.Image]:
    cp = _codepoints().get(name)
    if cp is None:
        return None
    big = px * 2  # draw at double size so icons stay sharp on Retina screens
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = _font(big)
    glyph = chr(cp)
    x0, y0, x1, y1 = d.textbbox((0, 0), glyph, font=font)
    d.text(((big - (x1 - x0)) / 2 - x0, (big - (y1 - y0)) / 2 - y0), glyph, font=font, fill=colour)
    return img


def _pair(colour) -> tuple[str, str]:
    if isinstance(colour, (tuple, list)):
        return colour[0], colour[1]
    return colour, colour


def icon(name: str, size: int = 18, colour=T.TEXT) -> Optional[ctk.CTkImage]:
    """A CTkImage of a Lucide icon in the given (light, dark) colour, or None if it isn't available."""
    light, dark = _pair(colour)
    a, b = _render(name, size, light), _render(name, size, dark)
    if a is None or b is None:
        return None
    return ctk.CTkImage(light_image=a, dark_image=b, size=(size, size))


def size_for(font) -> int:
    """Icon size that sits well next to text in the given CTkFont."""
    try:
        return max(12, int(abs(font.cget("size")) * 1.15))
    except Exception:  # noqa: BLE001
        return 18
