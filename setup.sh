#!/usr/bin/env bash
# One-off setup (SET-09, NFR-19). Needs internet ONCE; after this the app runs fully offline.
#   ./setup.sh            install everything
#   MODEL=llama3.2:3b ./setup.sh   use the faster, lighter model instead
set -euo pipefail
cd "$(dirname "$0")"

MODEL="${MODEL:-qwen2.5:7b}"   # MODEL=llama3.2:3b ./setup.sh for the faster, lighter model
DATA_DIR="${WWW_DATA_DIR:-$HOME/Library/Application Support/WoodWideWeb}"
VOICES_DIR="$DATA_DIR/voices"
PIPER_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en"
FONT_URL="https://github.com/antijingoist/opendyslexic/raw/master/compiled"

echo "🌱 Wood Wide Web setup"

# 1. Python environment
PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install -r requirements.txt
echo "✔ Python packages installed"

# 2. Ollama + model
if ! command -v ollama >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    brew install ollama
  else
    echo "⚠ Ollama is not installed. Download it from https://ollama.com/download and run this script again."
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
  ollama pull "$MODEL"
  echo "✔ Model $MODEL ready (the app also starts Ollama by itself if it's installed but stopped)"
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
