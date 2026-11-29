"""Wood Wild Web — run with:  python main.py"""
from __future__ import annotations

import logging
import sys


def main() -> None:
    from www import config  
    config.ensure_dirs()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(config.DATA_DIR / "www.log", encoding="utf-8")],
    )
    from www.services import background_music

    background_music.play(
    config.ASSETS_DIR / "music" / "background.mp3",
    volume=0.25
)
    for noisy in ("httpx", "httpcore", "zeroconf"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    from www.ui.app import App
    app = App()
    try:
        app.mainloop()
    finally:
        background_music.stop()


if __name__ == "__main__":
    sys.exit(main())
