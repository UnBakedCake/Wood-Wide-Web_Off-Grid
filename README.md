# 🌳 Wood Wild Web

**A local-first study app that grows a tree.** Drop in your own lecture slides and get a summary, audio
and multiple-choice quizzes, all made on your laptop with no internet. Right answers earn acorns that
grow and decorate a tree drawn by code. Classmates on the same Wi-Fi can share study packs and see each
other's trees, like the fungal networks that link real forests.

Built at HackSheffield 11 for the **Off The Grid** theme.

- **Local-first:** no cloud, no accounts, no server. Your notes, your AI model and your progress stay on your device.
- **Wilderness:** study on a train, in a library dead zone or on a field trip with no signal.
- **Privacy:** lecture notes and study data are never uploaded or sent to a third-party AI.

## Install and run

You need internet **once**, for setup. After that the app works with Wi-Fi off.

One setup script installs **everything the app needs**: the Python packages from `requirements.txt`, the
Ollama AI runtime and both AI models, the read-aloud voices, the dyslexia-friendly font and the demo decks.
You don't need to run `pip install` yourself.

### Windows 10 / 11

**1. Install Python 3.10 or newer** from [python.org](https://www.python.org/downloads/windows/).
In the installer, tick **Add python.exe to PATH** and keep **tcl/tk and IDLE** selected.

**2. Open PowerShell in the project folder** and run the setup script (takes a while: the AI models are
several GB):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

**3. Start the app:**

```powershell
.\.venv\Scripts\python.exe main.py
```

### macOS

**1. Install [Homebrew](https://brew.sh)** if you don't have it (setup uses it to install Ollama).

**2. Open Terminal in the project folder** and run the setup script:

```bash
./setup.sh
```

**3. Start the app:**

```bash
.venv/bin/python main.py
```

### Linux

**1. Install Python with Tkinter, and Ollama** (setup can't install Ollama on Linux):

```bash
sudo apt install python3 python3-venv python3-tk
curl -fsSL https://ollama.com/install.sh | sh
```

**2. Run the setup script**, then **3. start the app**, the same as on macOS:

```bash
./setup.sh
.venv/bin/python main.py
```

### After pulling new code

Run the setup script again. It skips anything already installed and adds whatever is new, such as a new
Python package. If you only want to update the Python packages:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt   # Windows
```

```bash
.venv/bin/python -m pip install -r requirements.txt             # macOS / Linux
```

### Options and troubleshooting

- **Download only one AI model:** set `MODELS` before running setup, for example
  `$env:MODELS = "gemma3:4b"` (Windows) or `MODELS=gemma3:4b ./setup.sh` (macOS / Linux).
- **"Running scripts is disabled"** on Windows: the `-ExecutionPolicy Bypass` in the command above
  applies to that one run only and changes no system setting.
- **"This Python has no Tkinter"**: reinstall Python with *tcl/tk and IDLE* ticked (Windows) or install
  `python3-tk` (Linux).
- **A model download failed:** setup warns and carries on. Run it again later to retry.
- **Nearby on Windows:** the first time you turn it on, Windows Firewall asks whether Python may use the
  network. Allow it on **Private networks**, and set your Wi-Fi or hotspot to *Private* in Windows settings,
  because *Public* networks block discovery.
- **No Piper voices:** read-aloud falls back to the system's built-in offline voice.

## The local AI

Wood Wild Web runs its AI on your laptop through [Ollama](https://ollama.com). Two models are offered:

| Model | Download | Quality | Speed on a MacBook Air M4 |
|---|---|---|---|
| **Qwen 2.5 7B** (`qwen2.5:7b`, default) | 4.7 GB | Best: handles maths and formal notation | ~40 s to first summary words, ~3.5 min per 10 questions |
| **Gemma 3 4B** (`gemma3:4b`, Google) | 3.3 GB | Good on plain prose; lighter and faster | Not yet measured |

Switch between them any time in *Settings → Local AI*. If the one you pick isn't downloaded, the card
says so; run the setup script again to add it. Laptops with 8 GB of RAM should use Gemma 3 4B or
**low-spec mode**, which turns the AI off and uses the offline tools only.

Question generation runs in the background, and saved summaries and questions never wait on the model, so
for a live demo generate them beforehand. The model unloads itself after 5 minutes idle, or straight away
with *Free AI memory now*.

### Keeping the local AI running

You normally don't have to do anything:

- On macOS, `setup.sh` registers Ollama as a login service, so it starts with your Mac. On Windows, Ollama
  installs as a tray app that starts when you sign in.
- If Ollama is installed but stopped, Wood Wild Web starts it in the background when it opens
  (turn this off in *Settings → Local AI*).
- *Settings → Local AI* shows **🟢 The local AI is running** and which model is installed and loaded.

To start or stop it by hand on macOS:

```bash
brew services start ollama   # start now and at every login
brew services stop ollama    # stop it and remove it from login
ollama serve                 # run it in this terminal only, until you close it
```

On Windows, open **Ollama** from the Start menu, or quit it from its tray icon.

### Without the AI

The app still opens and works if Ollama is off, Piper is missing or there's no network: summaries come
from the offline summariser, quizzes use saved questions, a no-AI generator writes new ones, and speech
falls back to the system's own offline voice.

## What it does

| Area | Highlights |
|---|---|
| Import | .pptx (slide text **and** speaker notes), .pdf (per page), .docx (per heading); file picker, drag and drop, whole folders; re-imports update the deck; friendly message for scanned PDFs |
| Summaries | Whole-deck summary streamed from the local model (short / medium / detailed), per-slide summaries, key terms; every bullet links back to its slide; export to Markdown |
| Slides | PDF decks open as a page viewer showing the real pages (drawn on this laptop with PDFium, cached), one at a time with Previous / Next and the arrow keys; PowerPoint and Word decks show each slide as a card with its title, bullets and speaker notes; summary, key terms and questions can each be made first, independently |
| Flashcards | Key terms as flip cards (click or Space), Got it / Missed it (← / →), then review the missed ones; practice only, so acorns and the tree are unaffected |
| Questions | JSON-mode generation, validated (4 options, 1 answer, explanation, source), the model re-answers its own question to catch wrong answers, retried on bad output, near-duplicates dropped, AI-free fallback generator, flag & replace |
| Quiz | Shuffled options, 1–4 / A–D / Enter shortcuts, feedback with icons + words + colour, Leitner spaced repetition, review-mistakes and mixed modes, read-aloud |
| Audio | Piper TTS, sentence-by-sentence so it starts fast, cached .wav, play/pause/stop, 0.75–1.5× speed, UK/US voices, highlighted sentence, export to a .wav for your phone |
| Tree | Stochastic L-system drawn on a Tk Canvas, deterministic per seed, grows with every right answer, six named stages, leaves → blossom → acorns, seasons, subject-coloured branches, PNG export titled “{your name}'s Wood Wild Web Tree” |
| Acorns & shop | Ledger-backed currency, streak and quiz bonuses, water, 20+ accessories / creatures / pots / palettes / backgrounds with slots and stage unlocks |
| Water | Drains 20/day from timestamps (no background process), Healthy → Thirsty → Wilting → Dormant, never dies, holiday mode, demo fast-forward |
| Nearby | mDNS (`_woodwildweb._tcp`), visibility toggle, connect by IP (lists you on both laptops), classmates checked every 5 s and dropped after 2 missed checks, sharing pauses and resumes with your own Wi-Fi, send/pull study packs with accept prompt, schema-validated 5 MB JSON only, peer trees drawn locally, forest view with fungal threads, group quiz |
| "The tree is the save file" | Export a study pack hidden inside a PNG of your tree (iTXt chunk); open the picture to import the deck |
| Help | Lucide line icons, a help (?) window on every screen, a "New here?" tip that stays hidden everywhere once dismissed, hover explanations |
| Your data | One folder, one SQLite file + audio cache, backup/restore, delete everything, "Where is my data?" panel; **the tree picture is the save file**: the Tree page's Save picture (and Settings → Save backup as tree picture) hides the whole backup in the picture's pixels (2 low bits per colour, SHA-256 checked, ~1.4 MB per 1600 px picture, drawn larger if needed) and Restore backup accepts the picture. Keep it private and share it as a PNG file, since resizing or JPEG breaks it |
| Accessibility | Text sizes, dyslexia-friendly font, light/dark, keyboard-only use, read-aloud for all study text, colour never the only signal |

### Where your data lives

| OS | Folder |
|---|---|
| macOS | `~/Library/Application Support/WoodWildWeb/` |
| Windows | `%APPDATA%\WoodWildWeb\` |
| Linux | `~/.local/share/WoodWildWeb/` (or `$XDG_DATA_HOME/WoodWildWeb/`) |

Set `WWW_DATA_DIR` to use another folder (handy for tests and demos). The app's log is `www.log` in the
same folder.

## Architecture

One Python process: a CustomTkinter UI on the main thread and plain-Python services on worker threads.
Workers hand results back through a queue polled with `after()`, so the UI never blocks.
The UI never touches SQLite or the model directly.

```
main.py                 entry point
setup.sh / setup.ps1    one-off setup (macOS + Linux / Windows)
requirements.txt        Python packages
www/
  config.py             paths, model list, ports
  workers.py            thread pool + result queue
  ui/                   app.py (shell + sidebar), theme, widgets, icons, treeview,
                        help (help window + first-visit tips), onboarding
    screens/            home (tree), library, deck, quiz, shop, nearby, stats, settings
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
assets/                 icons (Lucide font), fonts (OpenDyslexic, fetched by setup), demo_decks
tests/                  pytest suite, UI smoke tests, show_screen.py for screenshots
```

The only network connections the app makes are to Ollama on `localhost:11434` and, when you switch
sharing on, to peers on private/link-local addresses. No analytics, telemetry or update checks.

## Tests

```bash
.venv/bin/python -m pytest -q                                        # services, tree, packs, peer server
WWW_DATA_DIR=/tmp/www-smoke .venv/bin/python tests/smoke_ui.py       # drives the real window
WWW_DATA_DIR=/tmp/www-dialogs .venv/bin/python tests/dialogs_ui.py   # opens and answers every dialog
.venv/bin/python tests/show_screen.py settings                       # open one screen, for screenshots
```

On Windows use `.\.venv\Scripts\python.exe` and set the data folder with `$env:WWW_DATA_DIR = "..."` first.

## Demo tips

- Peer-to-peer: use a phone hotspot (eduroam blocks device-to-device traffic). If discovery fails, use
  *Connect by IP* with the address shown on the other laptop's Nearby screen.
- *Tree → ▲ Demo* (the arrow under the tree) fast-forwards the clock to show wilting; *Shop → Rain cloud* revives it.
- The same panel has test cheats: **+100 / +1,000 acorns**, **Grow to next stage** (Seed → … → Ancient tree),
  **Wilt tree**, and **Back to seed** (takes decorations off but keeps them and your acorns). Free acorns are
  logged as "Demo: free acorns".
- Pre-generate summaries and questions before going on stage; quizzes never need the model. Gemma 3 4B is
  the quicker choice if you must generate live.

See [CREDITS.md](CREDITS.md) for the model, voice and font licences. Code is MIT licensed ([LICENSE](LICENSE)).
