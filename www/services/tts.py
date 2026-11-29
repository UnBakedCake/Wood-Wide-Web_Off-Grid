"""Offline text-to-speech with Piper; falls back to the system's own offline voice (macOS `say`,
Windows SAPI) if Piper or a voice is missing. Audio is cached as .wav and played with afplay on
macOS, winsound on Windows, aplay on Linux (TTS-*)."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import wave
from pathlib import Path
from typing import Callable, Optional

from .. import config
from . import volume as user_volume

log = logging.getLogger(__name__)


def at_volume(path: Path, level: float) -> Path:
    """The clip at this volume (0-1). The system players can't turn a .wav down, so a quieter
    copy is written next to it once and reused. Full volume, or a format we can't scale, plays as is."""
    if level >= 0.995:
        return path
    pct = max(0, round(level * 100))
    out = path.with_name(f"{path.stem}.v{pct}.wav")
    if out.exists():
        return out
    try:
        import array
        with wave.open(str(path), "rb") as w:
            params, raw = w.getparams(), w.readframes(w.getnframes())
        if params.sampwidth != 2:  # Piper and SAPI write 16-bit audio; leave anything else alone
            return path
        samples = array.array("h", raw)
        if sys.byteorder == "big":
            samples.byteswap()
        samples = array.array("h", (int(s * level) for s in samples))
        if sys.byteorder == "big":
            samples.byteswap()
        tmp = out.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setparams(params)
            w.writeframes(samples.tobytes())
        tmp.replace(out)
        return out
    except (OSError, wave.Error, EOFError) as exc:
        log.warning("Couldn't make a quieter copy of %s: %s", path, exc)
        return path

IS_WINDOWS = sys.platform.startswith("win")
SAPI_CULTURES = {"en_GB-alba-medium": "en-GB", "en_US-lessac-medium": "en-US"}
# Text is passed through an environment variable, never pasted into the script.
SAPI_SCRIPT = (
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "try { $s.SelectVoiceByHints('NotSet','NotSet',0,[Globalization.CultureInfo]$env:WWW_CULTURE) } catch {};"
    "$s.Rate = [int]$env:WWW_RATE;"
    "$s.SetOutputToWaveFile($env:WWW_OUT);"
    "$s.Speak($env:WWW_TEXT);"
    "$s.Dispose()"
)
SAY_VOICES = {"en_GB-alba-medium": "Daniel", "en_US-lessac-medium": "Samantha"}


def split_sentences(text: str) -> list[str]:
    """Split long text into sentences so playback starts quickly (TTS-07)."""
    text = re.sub(r"\[(?:Slide|Page|Section|Table)[^\]]*\]", "", text)
    text = text.replace("•", "\n")
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    out = []
    for p in parts:
        p = p.strip(" -*\t")
        if not p:
            continue
        while len(p) > 300:  # very long lines: cut at a comma or space
            cut = p.rfind(",", 0, 300)
            cut = cut if cut > 80 else p.rfind(" ", 0, 300)
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if p:
            out.append(p)
    return out


class TTSService:
    def __init__(self, cache_dir: Path = config.AUDIO_CACHE, voices_dir: Path = config.VOICES_DIR):
        self.cache_dir = cache_dir
        self.voices_dir = voices_dir
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._stop = threading.Event()
        self._paused = False
        self._job: Optional[threading.Thread] = None
        self.voice = config.DEFAULT_VOICE
        self.speed = 1.0

    # --------------------------------------------------------------- engines
    def piper_available(self, voice: Optional[str] = None) -> bool:
        try:
            import piper  # noqa: F401
        except Exception:  # noqa: BLE001
            return False
        return (self.voices_dir / f"{voice or self.voice}.onnx").exists()

    def say_available(self) -> bool:
        return sys.platform == "darwin" and shutil.which("say") is not None

    def sapi_available(self) -> bool:
        return IS_WINDOWS and shutil.which("powershell") is not None

    def player_available(self) -> bool:
        return IS_WINDOWS or shutil.which("afplay") is not None or shutil.which("aplay") is not None

    def _fallback_engine(self) -> str:
        if self.say_available():
            return "say"
        if self.sapi_available():
            return "sapi"
        return "none"

    def engine(self) -> str:
        if self.piper_available():
            return "piper"
        return self._fallback_engine()

    def installed_voices(self) -> list[str]:
        return [v for v in config.VOICES if (self.voices_dir / f"{v}.onnx").exists()]

    def status(self) -> dict:
        return {"engine": self.engine(), "voice": self.voice, "speed": self.speed,
                "installed_voices": self.installed_voices()}

    def _load_piper(self, voice: str):
        with self._lock:
            if voice not in self._voices:
                from piper import PiperVoice
                self._voices[voice] = PiperVoice.load(self.voices_dir / f"{voice}.onnx",
                                                      download_dir=self.voices_dir)
            return self._voices[voice]

    # ------------------------------------------------------------- synthesis
    def _cache_path(self, text: str, voice: str, speed: float, engine: str) -> Path:
        key = hashlib.sha1(f"{engine}|{voice}|{speed:.2f}|{text}".encode()).hexdigest()
        return self.cache_dir / f"{key}.wav"

    def synth(self, text: str, voice: Optional[str] = None, speed: Optional[float] = None) -> Path:
        """Synthesise one sentence to a cached .wav (TTS-06)."""
        voice = voice or self.voice
        speed = max(0.75, min(1.5, speed or self.speed))  # TTS-04
        engine = "piper" if self.piper_available(voice) else self._fallback_engine()
        if engine == "none":
            raise RuntimeError("No offline voice is installed.")
        path = self._cache_path(text, voice, speed, engine)
        if path.exists() and path.stat().st_size > 44:
            return path
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        if engine == "piper":
            from piper import SynthesisConfig
            v = self._load_piper(voice)
            with wave.open(str(tmp), "wb") as wf:
                v.synthesize_wav(text, wf, syn_config=SynthesisConfig(length_scale=1.0 / speed))
        elif engine == "sapi":
            env = dict(os.environ, WWW_TEXT=text, WWW_OUT=str(tmp), WWW_CULTURE=SAPI_CULTURES.get(voice, "en-GB"),
                       WWW_RATE=str(round((speed - 1.0) * 8)))
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI_SCRIPT],
                           env=env, check=True, capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            rate = int(185 * speed)
            subprocess.run(
                ["say", "-v", SAY_VOICES.get(voice, "Daniel"), "-r", str(rate), "--file-format=WAVE",
                 "--data-format=LEI16@22050", "-o", str(tmp), text],
                check=True, capture_output=True, timeout=60)
        os.replace(tmp, path)
        return path

    # -------------------------------------------------------------- playback
    def speak(self, text: str, on_sentence: Optional[Callable[[int, str], None]] = None,
              on_done: Optional[Callable[[], None]] = None,
              on_error: Optional[Callable[[str], None]] = None) -> list[str]:
        """Read text aloud: sentences are synthesised ahead while earlier ones play (TTS-07).
        on_sentence(i, sentence) fires as each sentence starts (TTS-08)."""
        self.stop()
        sentences = split_sentences(text)
        if not sentences:
            return []
        self._stop = threading.Event()
        stop = self._stop
        ready: list[Optional[Path]] = [None] * len(sentences)
        events = [threading.Event() for _ in sentences]

        def producer():
            for i, s in enumerate(sentences):
                if stop.is_set():
                    break
                try:
                    ready[i] = self.synth(s)
                except Exception as exc:  # noqa: BLE001
                    log.warning("TTS synth failed: %s", exc)
                    ready[i] = None
                events[i].set()

        def player():
            try:
                for i, s in enumerate(sentences):
                    while not events[i].wait(0.1):
                        if stop.is_set():
                            return
                    if stop.is_set():
                        return
                    if ready[i] is None:
                        if i == 0 and on_error:
                            on_error("Speech isn't available. Run the setup script to install the Piper voice.")
                            return
                        continue
                    if on_sentence:
                        on_sentence(i, s)
                    self._play_file(ready[i], stop)
            finally:
                if on_done and not stop.is_set():
                    on_done()

        threading.Thread(target=producer, daemon=True, name="tts-synth").start()
        self._job = threading.Thread(target=player, daemon=True, name="tts-play")
        self._job.start()
        return sentences

    def _play_file(self, path: Path, stop: threading.Event) -> None:
        path = at_volume(path, user_volume.get("voice"))  # Settings → Sound & music
        if IS_WINDOWS:
            self._play_windows(path, stop)
            return
        player = shutil.which("afplay") or shutil.which("aplay")
        if not player:
            return
        proc = subprocess.Popen([player, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._proc = proc
        while proc.poll() is None:
            if stop.is_set():
                proc.kill()
                break
            try:
                proc.wait(0.05)
            except subprocess.TimeoutExpired:
                pass
        self._proc = None

    def _play_windows(self, path: Path, stop: threading.Event) -> None:
        """winsound plays asynchronously; we wait for the clip's length. Pausing stops the clip and
        resuming replays the current sentence from its start."""
        import time
        import winsound  # type: ignore[import-not-found]
        with wave.open(str(path), "rb") as w:
            length = w.getnframes() / float(w.getframerate())
        while True:
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            end = time.monotonic() + length + 0.05
            interrupted = False
            while time.monotonic() < end:
                if stop.is_set() or self._paused:
                    winsound.PlaySound(None, 0)
                    interrupted = True
                    break
                time.sleep(0.05)
            if stop.is_set() or not interrupted:
                return
            while self._paused and not stop.is_set():  # wait out the pause, then replay
                time.sleep(0.05)
            if stop.is_set():
                return

    def pause(self) -> None:  # TTS-03
        if IS_WINDOWS:
            self._paused = True
            return
        p = self._proc
        if p and p.poll() is None and not self._paused:
            p.send_signal(signal.SIGSTOP)
            self._paused = True

    def resume(self) -> None:
        if IS_WINDOWS:
            self._paused = False
            return
        p = self._proc
        if p and p.poll() is None and self._paused:
            p.send_signal(signal.SIGCONT)
        self._paused = False

    @property
    def paused(self) -> bool:
        return self._paused

    def is_playing(self) -> bool:
        return self._job is not None and self._job.is_alive()

    def stop(self) -> None:
        self._stop.set()
        p = self._proc
        if p and p.poll() is None:
            if self._paused and hasattr(signal, "SIGCONT"):
                try:
                    p.send_signal(signal.SIGCONT)
                except ProcessLookupError:
                    pass
            p.kill()
        self._paused = False

    # ---------------------------------------------------------------- export
    def export(self, text: str, out_path: str | Path,
               progress: Optional[Callable[[float, str], None]] = None) -> Path:
        """Join all sentences into one .wav to listen to on a phone (TTS-09)."""
        sentences = split_sentences(text)
        if not sentences:
            raise RuntimeError("Nothing to read.")
        out_path = Path(out_path)
        params = None
        with wave.open(str(out_path), "wb") as out:
            for i, s in enumerate(sentences):
                if progress:
                    progress(i / len(sentences), f"Recording sentence {i + 1} of {len(sentences)}…")
                with wave.open(str(self.synth(s)), "rb") as w:
                    if params is None:
                        params = w.getparams()
                        out.setnchannels(params.nchannels)
                        out.setsampwidth(params.sampwidth)
                        out.setframerate(params.framerate)
                    out.writeframes(w.readframes(w.getnframes()))
                    out.writeframes(b"\x00" * int(params.framerate * params.sampwidth * 0.25))
        return out_path

    def clear_cache(self) -> None:
        if self.cache_dir.exists():
            shutil.rmtree(self.cache_dir, ignore_errors=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
