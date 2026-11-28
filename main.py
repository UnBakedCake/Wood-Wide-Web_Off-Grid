"""Wood Wide Web — run with:  python main.py"""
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
    for noisy in ("httpx", "httpcore", "zeroconf"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    from www.ui.app import App
    app = App()
    app.mainloop()


if __name__ == "__main__":
    sys.exit(main())
