# Requirements status

✅ built · 🟡 built, needs a setup step or live check on the demo hardware · ⬜ not a code task

| Group | IDs | Status | Where |
|---|---|---|---|
| Import | IMP-01–14 | ✅ | `services/importer.py`, `ui/screens/library.py` (drag-and-drop via tkinterdnd2, folder import, scanned-PDF message, hash re-import) |
| Summaries | SUM-01–09 | ✅ (AI path 🟡 until Ollama is installed) | `services/study.py`, `ui/screens/deck.py` |
| Questions | QGN-01–10 | ✅ (AI path 🟡) | `services/study.py`, `services/questions.py` (validation, dedupe), `services/offline.py` (fallback) |
| Quiz | QZ-01–11 | ✅ | `services/quiz.py`, `ui/screens/quiz.py` |
| Text-to-speech | TTS-01–09 | 🟡 Piper voices download in `setup.sh`; macOS `say` fallback works now | `services/tts.py` |
| Tree | TREE-01–12 | ✅ (render ≈1–5 ms, limit 200 ms) | `tree/` |
| Acorns & shop | ECO-01–11 | ✅ | `services/economy.py`, `ui/screens/shop.py` |
| Water | HLT-01–09 | ✅ | `services/economy.py`, Tree screen demo controls |
| Network | NET-01–13 | ✅ code; 🟡 mDNS blocked on eduroam — use a hotspot or Connect by IP | `services/network.py`, `services/studypack.py`, `ui/screens/nearby.py` |
| Profile & data | PRF-01–07 | ✅ | `services/profile.py`, `ui/onboarding.py`, Stats + Settings |
| Settings | SET-01–10 | ✅ (OpenDyslexic 🟡 downloads in `setup.sh`; Comic Sans fallback) | `ui/screens/settings.py`, `ui/theme.py` |
| App shell | UI-01–07 | ✅ | `ui/app.py`, `ui/widgets.py` |
| Non-functional | NFR-01–19 | ✅ (NFR-07/08 timings 🟡 on the M4 with the chosen model) | tests in `tests/` |
| Licensing | NFR-20 | 🟡 README, LICENSE, CREDITS done; repo still needs pushing to a public GitHub repo | |
| Pitch items | Devpost, GIF, video, meme | ⬜ | |

## Checked on this Mac
- `pytest`: 21 tests (import, fallback AI, AI retry path, quiz rewards, Leitner, shop, wilting, holiday, deterministic tree, <200 ms canvas render, JSON and PNG study packs, pack validation, backup/restore/delete, peer server).
- `tests/smoke_ui.py` drives the real window through the demo story with no UI errors.
- Peer HTTP over the real LAN interface; zeroconf register/browse/resolve over loopback.

## Before the demo
1. `./setup.sh` on the demo MacBook (installs Ollama + model as a login service, Piper voices, font). On Windows: `setup.ps1`.
2. Default model is `qwen2.5:7b` (better questions; ~3.5 min per 10 questions on an M4). For the live demo, pre-generate summaries and questions, or switch to `llama3.2:3b` in Settings for speed (~3 s to first words, ~100 s per 10 questions).
3. Run through the demo with Wi-Fi off; pre-generate questions for the stage deck.
4. Test Nearby on a phone hotspot with the second laptop.
