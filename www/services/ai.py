"""Talks to Ollama on localhost only (NFR-02). Never used on the UI thread."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any, Callable, Iterator, Optional

from .. import config

log = logging.getLogger(__name__)

try:  # the ollama package is optional at runtime (NFR-11)
    import ollama  # type: ignore
except Exception:  # noqa: BLE001
    ollama = None


class AIUnavailable(Exception):
    pass


class AIClient:
    def __init__(self, model: str = config.DEFAULT_MODEL, host: str = config.OLLAMA_HOST):
        self.model = model
        self.host = host
        self._status_cache: tuple[float, dict] = (0.0, {})
        self._lock = threading.Lock()
        self._client = None
        if ollama is not None:
            try:
                self._client = ollama.Client(host=host, timeout=180)
            except Exception:  # noqa: BLE001
                self._client = None

    # ----------------------------------------------------------------- status
    def status(self, max_age: float = 5.0) -> dict:
        """{'running': bool, 'models': [...], 'loaded': [...], 'model': str, 'model_installed': bool}"""
        with self._lock:
            ts, cached = self._status_cache
            if cached and time.time() - ts < max_age:
                return dict(cached, model=self.model, model_installed=self.model in cached.get("models", []))
        st = {"running": False, "models": [], "loaded": []}
        if self._client is not None:
            try:
                st["models"] = sorted(m.model for m in self._client.list().models)
                st["running"] = True
                try:
                    st["loaded"] = [m.model for m in self._client.ps().models]
                except Exception:  # noqa: BLE001
                    pass
            except Exception:  # noqa: BLE001
                st["running"] = False
        with self._lock:
            self._status_cache = (time.time(), st)
        return dict(st, model=self.model, model_installed=self.model in st["models"])

    def invalidate(self) -> None:
        with self._lock:
            self._status_cache = (0.0, {})

    def available(self) -> bool:
        st = self.status()
        return st["running"] and st["model_installed"]

    def _require(self) -> None:
        if not self.available():
            raise AIUnavailable("The local AI (Ollama) isn't running or the model isn't installed.")

    # ------------------------------------------------------------- generation
    def stream(self, prompt: str, system: str = "", temperature: float = 0.3,
               cancel: Optional[threading.Event] = None) -> Iterator[str]:
        self._require()
        for part in self._client.generate(
            model=self.model, prompt=prompt, system=system, stream=True,
            keep_alive=config.OLLAMA_KEEP_ALIVE, options={"temperature": temperature, "num_ctx": 4096},
        ):
            if cancel is not None and cancel.is_set():
                break
            yield part.response

    def complete(self, prompt: str, system: str = "", temperature: float = 0.3) -> str:
        return "".join(self.stream(prompt, system, temperature))

    def json(self, prompt: str, system: str = "", temperature: float = 0.4) -> Any:
        """Ask for JSON output (QGN-03). Raises ValueError on unparseable output."""
        self._require()
        resp = self._client.generate(
            model=self.model, prompt=prompt, system=system, format="json", stream=False,
            keep_alive=config.OLLAMA_KEEP_ALIVE, options={"temperature": temperature, "num_ctx": 4096},
        )
        return parse_json(resp.response)

    def unload(self) -> None:
        """Free the model's memory now (NFR-17)."""
        if self._client is None:
            return
        try:
            self._client.generate(model=self.model, prompt="", keep_alive=0)
        except Exception:  # noqa: BLE001
            pass


def parse_json(text: str) -> Any:
    text = (text or "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        a, b = text.find(open_c), text.rfind(close_c)
        if a != -1 and b > a:
            try:
                return json.loads(text[a:b + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("Model did not return valid JSON")
