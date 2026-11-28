"""Talks to Ollama on localhost only (NFR-02). Never used on the UI thread."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Iterator, Optional

from .. import config

log = logging.getLogger(__name__)

try:  # the ollama package is optional at runtime (NFR-11)
    import ollama  # type: ignore
except Exception:  # noqa: BLE001
    ollama = None


class AIUnavailable(Exception):
    pass


class BadOutput(ValueError):
    """The model produced something unusable (bad JSON, a repetition loop, a timeout). Callers retry."""


# Keep a small model from running away: cap the length and discourage repeating itself.
GEN_OPTIONS = {"num_ctx": 4096, "repeat_penalty": 1.15, "repeat_last_n": 128}


class AIClient:
    def __init__(self, model: str = config.DEFAULT_MODEL, host: str = config.OLLAMA_HOST):
        self.model = model
        self.host = host
        self._status_cache: tuple[float, dict] = (0.0, {})
        self._lock = threading.Lock()
        self._client = None
        if ollama is not None:
            try:
                self._client = ollama.Client(host=host, timeout=120)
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
    def _generate(self, prompt: str, system: str, temperature: float, max_tokens: int, num_ctx: int, **kw):
        """One call to Ollama. A model that can't be reached raises AIUnavailable; anything else
        (a repetition loop, a timeout, an Ollama error) raises BadOutput, which callers retry."""
        self._require()
        try:
            return self._client.generate(
                model=self.model, prompt=prompt, system=system, keep_alive=config.OLLAMA_KEEP_ALIVE,
                options={**GEN_OPTIONS, "temperature": temperature, "num_predict": max_tokens, "num_ctx": num_ctx},
                **kw)
        except Exception as exc:  # noqa: BLE001
            raise self._wrap(exc) from exc

    def _wrap(self, exc: Exception) -> Exception:
        if self._is_connection_error(exc):
            self.invalidate()
            return AIUnavailable("The local AI stopped responding.")
        log.info("Model call failed, will retry: %s", exc)
        return BadOutput(f"Model error: {exc}")

    def stream(self, prompt: str, system: str = "", temperature: float = 0.3,
               cancel: Optional[threading.Event] = None, max_tokens: int = 900,
               num_ctx: int = 4096) -> Iterator[str]:
        """Yield the reply as it is written (SUM-04). Stops early if cancel is set."""
        parts = self._generate(prompt, system, temperature, max_tokens, num_ctx, stream=True)
        try:
            for part in parts:
                if cancel is not None and cancel.is_set():
                    break
                yield part.response
        except Exception as exc:  # noqa: BLE001 - errors can also arrive mid-stream
            raise self._wrap(exc) from exc

    def complete(self, prompt: str, system: str = "", temperature: float = 0.3) -> str:
        return "".join(self.stream(prompt, system, temperature))

    def json(self, prompt: str, system: str = "", temperature: float = 0.4, max_tokens: int = 1600,
             num_ctx: int = 4096) -> Any:
        """Ask for JSON output (QGN-03). Raises BadOutput if the reply can't be parsed."""
        resp = self._generate(prompt, system, temperature, max_tokens, num_ctx, format="json", stream=False)
        try:
            return parse_json(resp.response)
        except ValueError as exc:
            raise BadOutput(str(exc)) from exc

    @staticmethod
    def _is_connection_error(exc: Exception) -> bool:
        """Ollama not reachable at all (vs. a bad answer from a running model)."""
        name = type(exc).__name__
        return name in ("ConnectError", "ConnectionError", "ConnectionRefusedError", "RemoteProtocolError")

    def model_size_b(self) -> float:
        """Parameter count in billions from the model tag (e.g. 'qwen2.5:7b' -> 7); 3 if unknown."""
        m = re.search(r"(\d+(?:\.\d+)?)b\b", self.model.lower())
        return float(m.group(1)) if m else 3.0

    def ensure_running(self, wait: float = 8.0) -> bool:
        """If Ollama is installed but not running, start `ollama serve` in the background so the AI
        is ready without the user doing anything. It only listens on localhost. Returns True if the
        server is up afterwards."""
        if self.status(max_age=0)["running"]:
            return True
        exe = find_ollama()
        if not exe:
            return False
        kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | \
                getattr(subprocess, "DETACHED_PROCESS", 0)
        else:
            kwargs["start_new_session"] = True  # keeps running after the app closes, like the Ollama app
        try:
            subprocess.Popen([exe, "serve"], **kwargs)
        except OSError:
            return False
        end = time.time() + wait
        while time.time() < end:
            time.sleep(0.5)
            if self.status(max_age=0)["running"]:
                return True
        return False

    def unload(self) -> None:
        """Free the model's memory now (NFR-17)."""
        if self._client is None:
            return
        try:
            self._client.generate(model=self.model, prompt="", keep_alive=0)
        except Exception:  # noqa: BLE001
            pass


def parse_json(text: str) -> Any:
    """JSON from a model reply, even when it is wrapped in a code fence or in chatter."""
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


def find_ollama() -> Optional[str]:
    """The ollama executable, on PATH or where its installers put it."""
    exe = shutil.which("ollama")
    if exe:
        return exe
    candidates = ["/opt/homebrew/bin/ollama", "/usr/local/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, "Programs", "Ollama", "ollama.exe"))
    return next((c for c in candidates if os.path.exists(c)), None)
