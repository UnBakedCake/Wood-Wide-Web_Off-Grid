"""The user's volume levels (Settings → Sound & music): a master level, separate levels for the
background music, sound effects and the reading voice, and a mute switch. Saved as settings; the
audio services ask get() each time they play, and music follows changes straight away."""
from __future__ import annotations

from typing import Callable

KINDS = ("master", "music", "effects", "voice")
_levels = {k: 1.0 for k in KINDS}
_muted = False
_repo = None
_listeners: list[Callable[[], None]] = []


def load(repo) -> None:
    """Read the saved levels (call once the database is open)."""
    global _repo, _muted
    _repo = repo
    for k in KINDS:
        try:
            _levels[k] = min(1.0, max(0.0, float(repo.get_setting(f"volume_{k}", "1"))))
        except (TypeError, ValueError):
            _levels[k] = 1.0
    _muted = repo.get_setting("volume_muted", "0") == "1"
    _notify()


def level(kind: str) -> float:
    """The slider's own value, 0-1, ignoring master and mute."""
    return _levels[kind]


def muted() -> bool:
    return _muted


def get(kind: str) -> float:
    """How loud this kind of sound should play: 0 when muted, else master × its own level."""
    if _muted:
        return 0.0
    return _levels["master"] * (1.0 if kind == "master" else _levels[kind])


def set_level(kind: str, value: float) -> None:
    _levels[kind] = min(1.0, max(0.0, float(value)))
    if _repo is not None:
        _repo.set_setting(f"volume_{kind}", f"{_levels[kind]:.2f}")
    _notify()


def set_muted(on: bool) -> None:
    global _muted
    _muted = bool(on)
    if _repo is not None:
        _repo.set_setting("volume_muted", "1" if _muted else "0")
    _notify()


def on_change(fn: Callable[[], None]) -> None:
    _listeners.append(fn)


def _notify() -> None:
    for fn in list(_listeners):
        try:
            fn()
        except Exception:  # noqa: BLE001 - a sound problem must never break the settings screen
            pass
