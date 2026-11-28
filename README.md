# 🌳 Wood Wide Web

**A local-first study app that grows a tree.** Drop in your own lecture slides and get a summary, audio
and multiple-choice quizzes, all made on your laptop with no internet. Right answers earn acorns that
grow and decorate a tree drawn by code. Classmates on the same Wi-Fi can share study packs and see each
other's trees, like the fungal networks that link real forests.

Built at HackSheffield 11 for the **Off The Grid** theme.

- **Local-first:** no cloud, no accounts, no server. Your notes, your AI model and your progress stay on your device.
- **Wilderness:** study on a train, in a library dead zone or on a field trip with no signal.
- **Privacy:** lecture notes and study data are never uploaded or sent to a third-party AI.

## Install on macOS

```bash
./setup.sh               # one-off, needs internet: packages, Ollama model, Piper voices, font
.venv/bin/python main.py # then works with Wi-Fi off
```

`setup.sh` installs the Python packages into `.venv`, installs Ollama with Homebrew and pulls `qwen2.5:7b`
(set `MODEL=llama3.2:3b` for a faster, lighter model), downloads a UK and a US Piper voice, bundles the OpenDyslexic
font and writes demo decks to `assets/demo_decks/`.

### Choosing a model

| Model | Download | Quality | Speed on a MacBook Air M4 |
|---|---|---|---|
| `qwen2.5:7b` (default) | 4.7 GB | Best: handles maths and formal notation | ~40 s to first summary words, ~3.5 min per 10 questions |
| `llama3.2:3b` | 2.0 GB | Good on plain prose, weak on dense notation | ~3 s to first words, ~100 s per 10 questions |

Switch any time in *Settings → Local AI*; it lists every model you've pulled. Question generation runs in the
background, and saved summaries and questions never wait on the model, so for a live demo generate them
beforehand. Laptops with 8 GB of RAM should use `llama3.2:3b` or low-spec mode.

### Keeping the local AI running

The AI features need the Ollama server running on this laptop. You normally don't have to do anything:

- `setup.sh` registers Ollama as a login service (`brew services start ollama`), so it starts with your Mac.
- If Ollama is installed but stopped, Wood Wide Web starts it in the background when it opens
  (turn this off in *Settings → Local AI*).
- *Settings → Local AI* shows **🟢 Ollama is running** and the model when it's working.

To start or stop it by hand:

```bash
brew services start ollama   # start now and at every login
brew services stop ollama    # stop it and remove it from login
ollama serve                 # run it in this terminal only, until you close it
```

If Ollama isn't running, everything else still works: summaries come from the offline summariser and new
questions from the offline generator.

The app still opens and works if Ollama is off, Piper is missing or there's no network: quizzes use saved
questions, a no-AI generator writes new ones, and speech falls back to the system's own offline voice.

## Install on Windows 10 / 11

1. **Install Python 3.10 or newer** from [python.org](https://www.python.org/downloads/windows/).
   In the installer, tick **Add python.exe to PATH** and keep **tcl/tk and IDLE** selected (the app's
   window needs Tkinter). The Microsoft Store Python also works.
2. **Get the code**: `git clone` the repo, or download the ZIP from GitHub and extract it.
3. **Run the setup script** (needs internet once). Open PowerShell in the project folder and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```

   It creates `.venv`, installs the Python packages, installs Ollama with `winget` (or tells you where to
   download it) and pulls `qwen2.5:7b`. It also downloads the UK and US Piper voices and the OpenDyslexic
   font, and writes demo decks to `assets\demo_decks\`. To use another model, set it first:
   `$env:MODEL = "llama3.2:3b"`.
4. **Start the app** (works with Wi-Fi off from here on):

   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```

Notes for Windows:
- Your data lives in `%APPDATA%\WoodWideWeb\` (one SQLite file, audio cache and voices).
- Ollama installs as a tray app that starts when you sign in. If it's stopped, Wood Wide Web starts it
  when it opens (turn this off in *Settings → Local AI*). You can also open **Ollama** from the Start menu.
  *Settings → Local AI* shows whether it's running; everything else works without it.
- Without the Piper voices, read-aloud uses the built-in Windows voice (SAPI), still offline.
  Pause stops the current sentence, and Resume replays that sentence from its start.
- The first time you turn on **Nearby**, Windows Firewall asks whether Python may use the network.
  Allow it on **Private networks** so classmates can find you. Set your hotspot or Wi-Fi to *Private*
  in Windows settings, because *Public* networks block discovery.
- If PowerShell refuses to run scripts, the `-ExecutionPolicy Bypass` flag above applies to this one
  run only and changes no system setting.

## What it does

| Area | Highlights |
|---|---|
| Import | .pptx (slide text **and** speaker notes), .pdf (per page), .docx (per heading); file picker, drag and drop, whole folders; re-imports update the deck; friendly message for scanned PDFs |
| Summaries | Whole-deck summary streamed from the local model (short / medium / detailed), per-slide summaries, key terms; every bullet links back to its slide; export to Markdown |
| Slides | PDF decks show the real pages (drawn on this laptop with PDFium, cached); PowerPoint and Word decks show each slide as a card with its title, bullets and speaker notes; summary, key terms and questions can each be made first, independently |
| Look and feel | One Lucide line-icon set instead of emoji, a help (?) guide and first-visit tips on every screen, hover explanations |
| Questions | JSON-mode generation, validated (4 options, 1 answer, explanation, source), retried up to 2× on bad output, near-duplicates dropped, AI-free fallback generator, flag & replace |
| Quiz | Shuffled options, 1–4 / A–D / Enter shortcuts, feedback with icons + words + colour, Leitner spaced repetition, review-mistakes and mixed modes, read-aloud |
| Audio | Piper TTS, sentence-by-sentence so it starts fast, cached .wav, play/pause/stop, 0.75–1.5× speed, UK/US voices, highlighted sentence, export to a .wav for your phone |
| Tree | Stochastic L-system drawn on a Tk Canvas, deterministic per seed, grows with every right answer, six named stages, leaves → blossom → acorns, seasons, subject-coloured branches, PNG export |
| Acorns & shop | Ledger-backed currency, streak and quiz bonuses, water, 20+ accessories / creatures / pots / palettes / backgrounds with slots and stage unlocks |
| Water | Drains 20/day from timestamps (no background process), Healthy → Thirsty → Wilting → Dormant, never dies, holiday mode, demo fast-forward |
| Nearby | mDNS (`_woodwideweb._tcp`), visibility toggle, connect by IP, send/pull study packs with accept prompt, schema-validated 5 MB JSON only, peer trees drawn locally, forest view with fungal threads, group quiz |
| "The tree is the save file" | Export a study pack hidden inside a PNG of your tree (iTXt chunk); open the picture to import the deck |
| Your data | One folder (`~/Library/Application Support/WoodWideWeb/` on macOS, `%APPDATA%\\WoodWideWeb\\` on Windows), one SQLite file + audio cache, backup/restore, delete everything, "Where is my data?" panel |
| Accessibility | Text sizes, dyslexia-friendly font, light/dark, keyboard-only use, read-aloud for all study text, colour never the only signal |

## Architecture

One Python process: a CustomTkinter UI on the main thread and plain-Python services on worker threads.
Workers hand results back through a queue polled with `after()`, so the UI never blocks.
The UI never touches SQLite or the model directly.

```
main.py                 entry point
setup.sh / setup.ps1    one-off setup (macOS / Windows)
www/
  ui/                   app shell, sidebar, theme, widgets, one file per screen
  services/             importer     read .pptx / .pdf / .docx into slides
                        prep         clean slide text and group it for the model
                        pages        pictures of PDF pages for the Slides tab
                        study        summaries, key terms, questions (AI first, offline fallback)
                        ai           the Ollama client
                        questions    question prompts, validation, wrong-answer checks
                        offline      AI-free summary, key terms and question generator
                        textkit      small text helpers (words, sentences, duplicates)
                        quiz, economy, tts, network, studypack, profile
  tree/                 lsystem.py (geometry), render.py (Tk + Pillow painters), accessories.py
  storage/              db.py, schema.sql, repository.py (the only module with SQL)
  workers.py            thread pool + result queue
assets/                 fonts, demo decks
tests/                  pytest suite + UI smoke test
```

The only network connections the app makes are to Ollama on `localhost:11434` and, when you switch
sharing on, to peers on private/link-local addresses. No analytics, telemetry or update checks.

## Tests

```bash
.venv/bin/python -m pytest -q                        # services, tree, packs, peer server
WWW_DATA_DIR=/tmp/www-smoke .venv/bin/python tests/smoke_ui.py   # drives the real window
WWW_DATA_DIR=/tmp/www-dialogs .venv/bin/python tests/dialogs_ui.py  # opens and answers every dialog
```

## Demo tips

- Peer-to-peer: use a phone hotspot (eduroam blocks device-to-device traffic). If discovery fails, use
  *Connect by IP* with the address shown on the other laptop's Nearby screen.
- *Tree → ▲ Demo* (the arrow under the tree) fast-forwards the clock to show wilting; *Shop → Rain cloud* revives it.
- Pre-generate questions before going on stage; quizzes never need the model.

See [CREDITS.md](CREDITS.md) for the model, voice and font licences. Code is MIT licensed ([LICENSE](LICENSE)).
