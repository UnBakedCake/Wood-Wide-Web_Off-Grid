"""Fire-and-forget sound effects (.wav). Played with the same offline players as the text-to-speech:
afplay on macOS, winsound on Windows, aplay (or paplay) on Linux. A missing player or file is never
an error: the effect is simply silent."""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform.startswith("win")
_proc: Optional[subprocess.Popen] = None


def play(path: Path | str) -> bool:
    """Start playing a .wav without waiting for it, replacing any effect still playing.
    Returns whether playback started."""
    global _proc
    stop()
    path = Path(path)
    if not path.exists():
        log.warning("Sound effect missing: %s", path)
        return False
    try:
        if IS_WINDOWS:
            import winsound  # type: ignore[import-not-found]
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        player = shutil.which("afplay") or shutil.which("aplay") or shutil.which("paplay")
        if not player:
            return False
        _proc = subprocess.Popen([player, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Sound effect failed: %s", exc)
        return False


def stop() -> None:
    """Cut off the effect if it is still playing."""
    global _proc
    if IS_WINDOWS:
        try:
            import winsound  # type: ignore[import-not-found]
            winsound.PlaySound(None, 0)
        except Exception:  # noqa: BLE001
            pass
        return
    if _proc is not None and _proc.poll() is None:
        _proc.kill()
    _proc = None
