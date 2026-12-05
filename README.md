# 🍡 Mochi: a private, on-device AI desk pet for macOS

[![CI](https://github.com/cys278/Mochi-AI-Desk-Pet/actions/workflows/ci.yml/badge.svg)](https://github.com/cys278/Mochi-AI-Desk-Pet/actions/workflows/ci.yml)
![macOS](https://img.shields.io/badge/macOS-Apple%20Silicon-pink)
![Local AI](https://img.shields.io/badge/AI-100%25%20local-ff8fab)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Mochi sits on your desktop, understands what you're working on, cheers on your focus, nudges you off YouTube,
tracks deadlines, reminders and job applications, answers questions about your work history, and writes you a
daily report. **Everything runs on your Mac.** The only network connection it makes is to a local AI on
`localhost`, and a test in CI fails if that ever changes.

```bash
curl -fsSL https://raw.githubusercontent.com/cys278/Mochi-AI-Desk-Pet/main/install.sh | bash
```

## Engineering highlights

- **Privacy you can verify, not just a promise.** `tests/test_privacy.py` runs the whole pipeline (AI summaries,
  reports, history search, MCP server) behind a socket guard that fails on any non-localhost connection, plus a
  static audit of networking imports. Sensitive fields are encrypted at rest with a key in the macOS Keychain.
  [Threat model →](PRIVACY.md)
- **MCP server for AI assistants.** Claude Desktop, Cursor or any MCP client can ask "what did I work on this
  week?" or "add a deadline". Zero dependencies (runs on Apple's Python 3.9), conformance-tested in CI with the
  official MCP SDK client. Shares summaries only by default.
- **On-device RAG ("Ask your history").** Local embeddings plus hybrid semantic/keyword search over 30 days of
  activity, with answers grounded in the matching moments: *"When did I last work on the VLAN lab?"*
- **Measured, not guessed.** `tools/eval_models.py` benchmarks local LLMs on a labeled dataset with the exact
  production prompt (accuracy, macro-F1, valid-JSON rate, latency, memory) against a rules-only baseline (83%).
  `tools/benchmark.py` measures Mochi's real CPU, memory, energy and pipeline cost. Results:
  [EVAL.md](docs/EVAL.md) · [BENCHMARKS.md](docs/BENCHMARKS.md).
- **Adaptive capture pipeline.** 5s while typing, 15s while reading, 30s when away, titles-only below 20% battery.
  Perceptual diffing skips OCR on unchanged frames, and the LLM runs once per 10 minutes, not per screenshot.
- **Every support issue became a diagnostic.** `./doctor.sh` (or 🩺 in the menu) checks Rosetta vs. arm64,
  Anaconda/Qt conflicts, iCloud-synced installs, permissions, Ollama models, settings typos and DB integrity,
  and prints the fix for each.
- **Tested and typed.** 35+ tests, ruff, mypy, CI on Apple Silicon for both Python 3.11 and the 3.9 users
  actually run. Decisions are written down: [architecture](docs/ARCHITECTURE.md) · [ADRs](docs/adr/).

## What it does

**Understands your day**
- 👀 Every 5 seconds it checks the active app and window, reads the screen with Apple's on-device OCR, and every 10 minutes a local AI sums it up ("Debugging the login API in VS Code").
- 📊 An end-of-day report with focus time, a timeline, planned tasks and personal feedback.
- 🖼 **Shareable weekly card**: a LinkedIn-ready image with your focus hours, goal streak and level. Totals only, no app names.
- 📚 **Study tracker**: time per course, spotted from codes like "CMPT 410" in your window titles.

**Helps you get things done**
- ⏳ **Deadlines**: "CMPT 410 A2 due Friday 11:59pm". A countdown badge, a nervous Mochi when it's close, warnings at 24h/3h/1h, and confetti when you mark it done.
- 💼 **Job application tracker**: Mochi notices "thank you for applying" pages on Workday, Greenhouse, Lever, LinkedIn and others, logs company and role, and keeps an HTML + CSV tracker.
- 📌 **Reminders** in plain English: "remind me to call mom in 20 minutes".
- 📝 **Standup notes**: Yesterday / Today / Blockers from your real activity, copied to the clipboard.
- 📍 **"Where was I?"**: after a break, Mochi tells you what you were doing.
- ☀️ **Morning briefing**: yesterday's focus, today's reminders and upcoming deadlines.
- 🍅 **Focus sessions** (25/50/90 min) with a countdown and bonus XP.
- 💬 **Chat with Mochi** about your day, by typing or with **push-to-talk voice** (on-device speech recognition).

**Keeps you honest (kindly)**
- 😤 **Doomscroll blocker**: after 15 minutes of YouTube & co., Mochi walks over and sits on the video. Click it for 5 more minutes.
- 🌀 **Tab-hopping alert** when you switch apps 30+ times in 10 minutes.
- 🌙 **Late-night nudges** after 1am.

**Feels alive**
- 🌸 **Grows as you focus**: 1 XP per focused minute; the sprout grows leaves, a bud, then a flower over 11 levels.
- 🎅 **Seasonal outfits** (Santa hat in December, witch hat in late October, party hat on your birthday), a nightcap late at night, and morning coffee.
- 🎶 **Dances** when Spotify or Apple Music is playing. 🎉 **Celebrates your git commits.**
- 🎭 **Three characters**: Mochi the dumpling, Kitty the cat (ears, whiskers, swishing tail) or Goldie the golden retriever (floppy ears that perk up or droop, a tail that wags faster when you focus). Switch anytime from the menu; everything else stays the same.
- 💕 Petting, eyes that follow your cursor, sounds and a voice.
- 🎬 **Demo mode**: a 90-second scripted tour with fake data, made for screen recordings.

## Install

Requirements: a Mac with Apple Silicon and 8 GB+ of RAM, plus the free local AI:

1. Install **Ollama** from https://ollama.com/download and open it once.
2. Run the one-liner above (or clone the repo and run `./setup.sh`). Re-run it any time to update.
3. Optional: `ollama pull nomic-embed-text` enables meaning-based history search (otherwise it uses keywords).
4. Open Mochi with **⌘ + Space → Mochi**.

### Permissions macOS will ask for
Grant these to **Mochi** (or to Terminal if you start it with `./run.sh`):
1. **Screen Recording.** System Settings → Privacy & Security → Screen Recording. After allowing it, quit Mochi and open it again.
2. **Accessibility.** Needed to read window titles. System Settings → Privacy & Security → Accessibility.
3. **Automation** ("wants to control System Events / Chrome"). Click Allow. This is how Mochi reads the active window and tab.

If anything misbehaves, run `./doctor.sh` or right-click Mochi → ✨ More → 🩺 Run checkup.

## Connect AI assistants (MCP)

```bash
~/.mochi/venv/bin/python ~/.mochi/app/tools/install_mcp.py      # Claude Desktop and/or Cursor
```

Restart the assistant and ask *"What did I work on this week? (use Mochi)"*. Tools: day/week summaries,
history search, reminders & deadlines (list, add, complete), standup notes, study time, job applications.
Results become part of that assistant's conversation; with a cloud assistant they go to its provider, so Mochi
shares summaries only unless you set `"mcp_detail": "full"`.

## Using Mochi

- **Click** Mochi to see "today so far". **Double-click** to chat. **Rub** your mouse over it to pet it.
- **Right-click** (or use Mochi's menu bar icon) to start a focus session, ask Mochi a question, turn sound/voice on or off, add reminders, mark tasks done, write a report now, pause, or delete your data.
- **Drag** to move it anywhere.
- Reports are saved to `~/Documents/Mochi Reports/`.

## Settings

Edit `~/.mochi/config.json` and restart Mochi:

| Key | Default | Meaning |
|---|---|---|
| `capture_interval_sec` | 5 | How often it looks |
| `summary_interval_min` | 10 | How often the AI summarizes |
| `ollama_model` | `llama3.2:3b` | Use `qwen2.5:7b` if you have 16 GB+ RAM for smarter summaries |
| `daily_report_time` | `18:00` | When the report is written |
| `blocked_apps` / `blocked_keywords` | … | What Mochi must never look at |
| `focus_keywords` | claude, chatgpt, workday… | What counts as focused work |
| `distracting_keywords` | youtube, reddit… | What counts as distraction |
| `keep_days` | 30 | History retention |
| `embed_model` | `nomic-embed-text` | Local embedding model for history search (optional) |
| `mcp_detail` | `summaries` | What AI assistants can see via MCP: `summaries` or `full` |
| `low_battery_pct` | 20 | Below this on battery, Mochi reads titles only and looks less often |
| `skin` | `mochi` | `mochi`, `cat` or `dog` (also in the menu) |

## Development

```bash
pip install -r requirements.txt pytest ruff mypy mcp
ruff check . && mypy && pytest -q                       # what CI runs
python tools/eval_models.py --models llama3.2:3b qwen2.5:7b gemma2:2b
python tools/label.py --count 40                        # label your own data (stays in ~/.mochi)
python tools/benchmark.py --minutes 15                  # with Mochi running
```

## License
MIT. Free to use, fork and improve.
