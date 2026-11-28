"""Thread pool + result queue. Workers never touch Tk; results come back through a
queue that the UI polls with after() (UI-04, NFR-10)."""
from __future__ import annotations

import logging
import queue
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)


class FriendlyError(Exception):
    """An error whose message is safe to show to the user as-is (UI-05)."""


def friendly_message(exc: BaseException) -> str:
    if isinstance(exc, FriendlyError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "That file could not be found. It may have been moved or deleted."
    if isinstance(exc, PermissionError):
        return "Wood Wide Web was not allowed to open that file."
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return "Could not connect. Check the other device is nearby and sharing is on."
    return "Something went wrong, but your progress is safe. Please try again."


class Workers:
    def __init__(self, max_workers: int = 4):
        self.pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="www")
        self.results: "queue.Queue[Callable[[], None]]" = queue.Queue()

    def submit(
        self,
        fn: Callable[..., Any],
        *args: Any,
        on_done: Optional[Callable[[Any], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        **kwargs: Any,
    ):
        def run():
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:  # noqa: BLE001 - we report every failure kindly
                log.error("Background job failed:\n%s", traceback.format_exc())
                msg = friendly_message(exc)
                if on_error:
                    self.results.put(lambda: on_error(msg))
                return
            if on_done:
                self.results.put(lambda: on_done(result))

        return self.pool.submit(run)

    def post(self, callback: Callable[[], None]) -> None:
        """Called from a worker to run something on the UI thread."""
        self.results.put(callback)

    def drain(self, budget: int = 50) -> None:
        """Called on the UI thread by after(); runs at most `budget` callbacks."""
        for _ in range(budget):
            try:
                cb = self.results.get_nowait()
            except queue.Empty:
                return
            try:
                cb()
            except Exception:  # noqa: BLE001
                log.error("UI callback failed:\n%s", traceback.format_exc())

    def shutdown(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
