
"""Fire-and-forget sound effects supporting MP3 and WAV playback."""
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

# Keep references to the current sound and playback channel
_current_sound = None
_current_channel = None


def _init_mixer() -> bool:
    try:
        import pygame

        if not pygame.mixer.get_init():
            pygame.mixer.init()

        return True

    except Exception as exc:
        log.warning("Could not initialise audio mixer: %s", exc)
        return False


def play(path: Path | str) -> bool:
    """Play an MP3 or WAV sound effect without interrupting background music."""
    global _current_sound, _current_channel, _proc

    stop()
    path = Path(path)

    if not path.exists():
        log.warning("Sound effect missing: %s", path)
        return False

    # Use Sound rather than mixer.music so background music continues.
    if _init_mixer():
        try:
            import pygame

            _current_sound = pygame.mixer.Sound(str(path))
            _current_channel = _current_sound.play()

            if _current_channel is not None:
                return True

        except Exception as exc:
            log.warning("Pygame playback failed: %s", exc)

    # Fallback for WAV files on Windows
    if IS_WINDOWS and path.suffix.lower() == ".wav":
        try:
            import winsound

            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC
            )
            return True

        except Exception as exc:
            log.warning("WAV playback failed: %s", exc)

    # Fallback audio players on Linux/macOS
    if not IS_WINDOWS:
        player = (
            shutil.which("afplay")
            or shutil.which("mpv")
            or shutil.which("ffplay")
            or shutil.which("aplay")
            or shutil.which("paplay")
        )

        if player:
            try:
                _proc = subprocess.Popen(
                    [player, str(path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                return True

            except Exception as exc:
                log.warning("External playback failed: %s", exc)

    return False


def stop() -> None:
    """Stop the current sound effect without stopping background music."""
    global _current_sound, _current_channel, _proc

    # Stop the exact pygame channel used by the current sound effect
    if _current_channel is not None:
        _current_channel.stop()

    _current_channel = None
    _current_sound = None

    # Stop Windows WAV fallback, if used
    if IS_WINDOWS:
        try:
            import winsound
            winsound.PlaySound(None, 0)
        except Exception:
            pass

    # Stop external audio player, if used
    if _proc is not None:
        if _proc.poll() is None:
            _proc.kill()
        _proc = None