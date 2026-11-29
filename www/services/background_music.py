
from pathlib import Path
import logging
import pygame

log = logging.getLogger(__name__)

_music_started = False


def play(path: Path, volume: float = 0.3):
    global _music_started

    path = Path(path)

    if not path.exists():
        log.error("Background music file does not exist: %s", path)
        return False

    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()

        pygame.mixer.music.load(str(path))
        pygame.mixer.music.set_volume(volume)
        pygame.mixer.music.play(-1)

        _music_started = True
        log.info("Now playing: %s", path)
        return True

    except pygame.error:
        log.exception("Failed to play background music: %s", path)
        return False


def stop():
    if pygame.mixer.get_init():
        pygame.mixer.music.stop()


def pause():
    if pygame.mixer.get_init():
        pygame.mixer.music.pause()


def resume():
    if pygame.mixer.get_init():
        pygame.mixer.music.unpause()
