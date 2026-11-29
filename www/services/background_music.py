"""Looping background music. Uses pygame's mixer when it works; otherwise a command-line player
(afplay on macOS, mpv or ffplay on Linux) looped in a background thread, so the music still plays
when pygame was installed without its audio module."""
from pathlib import Path
import atexit
import logging
import shutil
import signal
import subprocess
import sys
import threading

from . import volume as user_volume

log = logging.getLogger(__name__)

try:  # optional: without a working mixer we fall back to a command-line player
    import pygame
    import pygame.mixer
except ImportError as exc:
    pygame = None
    log.warning("pygame's mixer is not available (%s); trying a command-line player for music", exc)

_music_started = False
_proc: subprocess.Popen | None = None  # the fallback player, while it plays
_stop = threading.Event()  # the current track's stop signal; each track gets its own


def _player(path: Path, volume: float) -> list[str] | None:
    """A command that plays the file once at this volume, or None if there is no player."""
    if sys.platform == "darwin" and shutil.which("afplay"):
        return ["afplay", "-v", f"{volume:.2f}", str(path)]
    if shutil.which("mpv"):
        return ["mpv", "--no-video", "--really-quiet", f"--volume={volume * 100:.0f}", str(path)]
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", f"{volume * 100:.0f}",
                str(path)]
    return None


def _loop(cmd: list[str], stopped: threading.Event) -> None:
    """Play the track again and again until its stop signal is set."""
    global _proc
    while not stopped.is_set():
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            log.warning("Music player failed: %s", exc)
            return
        _proc = proc
        if stopped.is_set():  # stop() came while the player was starting
            proc.terminate()
        proc.wait()


def _play_with_pygame(path: Path, volume: float) -> bool:
    if pygame is None:
        return False
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(str(path))
        pygame.mixer.music.set_volume(volume)
        pygame.mixer.music.play(-1)
        return True
    except Exception as exc:  # pygame.error, or no audio device
        log.warning("pygame could not play background music (%s); trying a command-line player", exc)
        return False


_track: tuple[Path, float] | None = None  # what's playing and its own volume, to follow the user's level


def _apply_user_volume() -> None:
    """Settings → Sound & music changed: pygame adjusts live; a command-line player restarts."""
    if not _music_started or _track is None:
        return
    path, base = _track
    if pygame and pygame.mixer.get_init() and pygame.mixer.music.get_busy():
        pygame.mixer.music.set_volume(base * user_volume.get("music"))
    else:
        play(path, base)


user_volume.on_change(_apply_user_volume)


def play(path: Path, volume: float = 0.3) -> bool:
    global _music_started, _stop, _track
    path = Path(path)
    if not path.exists():
        log.error("Background music file does not exist: %s", path)
        return False
    stop()
    _track = (path, volume)
    volume = volume * user_volume.get("music")  # the track's own level × the user's music volume
    if volume <= 0:
        _music_started = True  # "playing", silently: turning the volume up starts it
        return True
    if _play_with_pygame(path, volume):
        _music_started = True
        log.info("Now playing: %s", path)
        return True
    cmd = _player(path, volume)
    if cmd is None:
        log.warning("No way to play background music: install pygame-ce, or afplay/mpv/ffplay")
        return False
    _stop = threading.Event()
    threading.Thread(target=_loop, args=(cmd, _stop), daemon=True, name="music").start()
    _music_started = True
    log.info("Now playing with %s: %s", cmd[0], path)
    return True


def stop() -> None:
    global _music_started
    _music_started = False
    if pygame and pygame.mixer.get_init():
        pygame.mixer.music.stop()
    _stop.set()
    proc = _proc
    if proc and proc.poll() is None:
        proc.terminate()


atexit.register(stop)  # never leave a player running after the app has gone


def _signal(sig) -> None:
    if _proc and _proc.poll() is None and sys.platform != "win32":
        _proc.send_signal(sig)


def pause() -> None:
    if pygame and pygame.mixer.get_init():
        pygame.mixer.music.pause()
    _signal(signal.SIGSTOP)


def resume() -> None:
    if pygame and pygame.mixer.get_init():
        pygame.mixer.music.unpause()
    _signal(signal.SIGCONT)
