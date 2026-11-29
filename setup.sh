#!/usr/bin/env bash
# Wood Wild Web setup for macOS (and Linux). Needs internet ONCE; after this the app runs fully offline.
# Safe to run again: it skips what is already there, so re-run it after pulling new code.
#   ./setup.sh                     install everything
#   MODELS=gemma3:4b ./setup.sh    download only some of the models
set -euo pipefail
cd "$(dirname "$0")"

MODELS="${MODELS:-qwen2.5:7b gemma3:4b}"   # Qwen 2.5 7B + Gemma 3 4B
# Must match _default_data_dir() in www/config.py, or the app won't find the voices.
if [ "$(uname -s)" = "Darwin" ]; then
  DEFAULT_DATA_DIR="$HOME/Library/Application Support/WoodWildWeb"
else
  DEFAULT_DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/WoodWildWeb"
fi
DATA_DIR="${WWW_DATA_DIR:-$DEFAULT_DATA_DIR}"
VOICES_DIR="$DATA_DIR/voices"
PIPER_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en"
FONT_URL="https://github.com/antijingoist/opendyslexic/raw/master/compiled"

echo "🌱 Wood Wild Web setup"

# 1. Python environment
PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
.venv/bin/pip install --upgrade pip >/dev/null
# plain pygame has no audio on Python 3.14 and clashes with pygame-ce, so remove it if present
.venv/bin/pip uninstall -y pygame >/dev/null 2>&1 || true
.venv/bin/pip install -r requirements.txt
# Removing plain pygame also deletes files pygame-ce shares with it: if pygame won't load, reinstall pygame-ce
if ! .venv/bin/python -c "import pygame.mixer" 2>/dev/null; then
  .venv/bin/pip install --force-reinstall --no-deps "pygame-ce>=2.5" >/dev/null
fi
# Make sure every package the app imports is really there (catches a missed requirement early)
if ! .venv/bin/python -c "import tkinter, customtkinter, pptx, pypdf, pypdfium2, docx, ollama, zeroconf, PIL, tkinterdnd2, pygame.mixer" 2>/dev/null; then
  echo "✘ A Python package (or Tkinter) is missing. Run: .venv/bin/python -m pip install -r requirements.txt"
  exit 1
fi
echo "✔ Python packages installed"

# 2. Ollama + models
if ! command -v ollama >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    brew install ollama
  else
    echo "⚠ Ollama is not installed. Download it from https://ollama.com/download and run this script again."
    echo "  (Without it the app still works, using its offline summariser and question generator.)"
  fi
fi
if command -v ollama >/dev/null 2>&1; then
  if ! curl -s -m 2 http://127.0.0.1:11434/api/tags >/dev/null; then
    if command -v brew >/dev/null 2>&1 && brew list ollama >/dev/null 2>&1; then
      # Keep Ollama running at login so the AI is ready whenever the app opens.
      brew services start ollama >/dev/null && echo "✔ Ollama will start automatically at login"
    else
      (ollama serve >/dev/null 2>&1 &)
    fi
    for _ in 1 2 3 4 5 6 7 8 9 10; do curl -s -m 1 http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 1; done
  fi
  for MODEL in $MODELS; do
    if ollama pull "$MODEL"; then
      echo "✔ Model $MODEL ready"
    else
      echo "⚠ Couldn't download $MODEL. Run this script again later to retry."
    fi
  done
  echo "  (the app also starts Ollama by itself if it's installed but stopped)"
fi

# 3. Piper voices (UK + US)
mkdir -p "$VOICES_DIR"
fetch_voice () {
  local lang="$1" name="$2" quality="$3"
  local id="${lang}-${name}-${quality}"
  local path="${lang}/${name}/${quality}/${id}"
  for ext in onnx onnx.json; do
    if [ ! -s "$VOICES_DIR/$id.$ext" ]; then
      curl -fL --retry 3 -o "$VOICES_DIR/$id.$ext" "$PIPER_BASE/$path.$ext"
    fi
  done
  echo "✔ Voice $id"
}
fetch_voice en_GB alba medium
fetch_voice en_US lessac medium

# 4. OpenDyslexic font, bundled locally (SET-08)
mkdir -p assets/fonts
for f in OpenDyslexic-Regular.otf OpenDyslexic-Bold.otf; do
  if [ ! -s "assets/fonts/$f" ]; then
    curl -fL --retry 3 -o "assets/fonts/$f" "$FONT_URL/$f" || echo "⚠ Couldn't fetch $f (optional)"
  fi
done

# 5. Demo deck
.venv/bin/python assets/demo_decks/make_demo.py

echo
echo "🌳 All set. Turn Wi-Fi off if you like, then run:"
echo "   .venv/bin/python main.py"
