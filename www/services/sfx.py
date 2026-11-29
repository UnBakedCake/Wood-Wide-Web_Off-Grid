
"""Fire-and-forget sound effects supporting MP3 and WAV playback."""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import volume as user_volume

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform.startswith("win")
_proc: Optional[subprocess.Popen] = None

# Keep references to the current sound and playback channel
_current_sound = None
_current_channel = None


_mixer_broken = False  # set once pygame's mixer has failed, so it isn't retried (and logged) every sound


def _init_mixer() -> bool:
    global _mixer_broken
    if _mixer_broken:
        return False
    try:
        import pygame

        if not pygame.mixer.get_init():
            pygame.mixer.init()

        return True

    except Exception as exc:
        log.warning("Could not initialise audio mixer, using a command-line player instead: %s", exc)
        _mixer_broken = True
        return False


def length_ms(path: Path | str) -> Optional[int]:
    """How long a sound lasts, in milliseconds, or None if it can't be told."""
    if _init_mixer():
        try:
            import pygame
            return int(pygame.mixer.Sound(str(path)).get_length() * 1000)
        except Exception as exc:
            log.warning("Could not read the length of %s: %s", path, exc)
    if shutil.which("afinfo"):  # macOS, without pygame's mixer
        try:
            out = subprocess.run(["afinfo", str(path)], capture_output=True, text=True, timeout=5).stdout
            for line in out.splitlines():
                if "estimated duration" in line:
                    return int(float(line.split(":")[1].split()[0]) * 1000)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            log.warning("afinfo could not read %s: %s", path, exc)
    return None


def play(path: Path | str) -> bool:
    """Play an MP3 or WAV sound effect without interrupting background music."""
    global _current_sound, _current_channel, _proc

    stop()
    path = Path(path)

    if not path.exists():
        log.warning("Sound effect missing: %s", path)
        return False
    level = user_volume.get("effects")  # Settings → Sound & music
    if level <= 0:
        return True  # muted: nothing to play, and nothing went wrong

    # Use Sound rather than mixer.music so background music continues.
    if _init_mixer():
        try:
            import pygame

            _current_sound = pygame.mixer.Sound(str(path))
            _current_sound.set_volume(level)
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
                cmd = [player, str(path)]
                if player.endswith("afplay"):  # the one fallback player with a simple volume option
                    cmd = [player, "-v", f"{level:.2f}", str(path)]
                _proc = subprocess.Popen(
                    cmd,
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