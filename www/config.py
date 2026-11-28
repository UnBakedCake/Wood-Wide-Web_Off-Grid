"""Paths and constants. Every file the app writes lives under DATA_DIR (NFR-03, NFR-04)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _default_data_dir() -> Path:
    override = os.environ.get("WWW_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "WoodWideWeb"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", Path.home())) / "WoodWideWeb"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "WoodWideWeb"


DATA_DIR = _default_data_dir()
DB_PATH = DATA_DIR / "woodwideweb.sqlite3"
AUDIO_CACHE = DATA_DIR / "audio_cache"
VOICES_DIR = DATA_DIR / "voices"
SOURCES_DIR = DATA_DIR / "sources"  # copies of received source files (NET-12)
PAGE_CACHE = DATA_DIR / "page_cache"  # pictures of PDF pages for the Slides tab

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"

OLLAMA_HOST = "http://127.0.0.1:11434"
# The local models the app offers (Ollama tag -> name shown in the app). Setup downloads both.
MODELS = {
    "qwen2.5:7b": "Qwen 2.5 7B",  # best quality on 16 GB laptops
    "gemma3:4b": "Gemma 3 4B",    # Google's Gemma: lighter and faster, fits 8 GB laptops
}
DEFAULT_MODEL = "qwen2.5:7b"
OLLAMA_KEEP_ALIVE = "5m"  # NFR-17: model unloads after 5 minutes idle

SERVICE_TYPE = "_woodwideweb._tcp.local."
DEFAULT_PORT = 47474
MAX_PACK_BYTES = 5 * 1024 * 1024  # NET-05
PACK_EXT = ".www.json"  # study pack files; plain .json packs still open

WATER_DRAIN_PER_DAY = 20.0  # HLT-02
WATER_PER_ANSWER = 1.0  # HLT-03
WATER_PER_QUIZ = 4.0

VOICES = {
    "en_GB-alba-medium": "British English (Alba)",
    "en_US-lessac-medium": "American English (Lessac)",
}
DEFAULT_VOICE = "en_GB-alba-medium"


def ensure_dirs() -> None:
    for d in (DATA_DIR, AUDIO_CACHE, VOICES_DIR, SOURCES_DIR):
        d.mkdir(parents=True, exist_ok=True)
