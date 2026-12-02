# 🍡 Mochi: an AI desk pet that keeps you company while you work

Mochi is a small dumpling that sits on your Mac's desktop. It watches what you work on, cheers you on during focus streaks, gives you a look when you've been on YouTube too long, reminds you about your plans, and writes you a friendly report at the end of the day.

**100% free. 100% local. Nothing you do ever leaves your Mac.**

## What it does

- 👀 **Notices what you're doing.** Every 5 seconds it checks the active app and window, reads the screen with Apple's built-in OCR, and every 10 minutes a local AI sums it up ("Debugging the login API in VS Code").
- 🐾 **Reacts like a pet.** It's happy when you're focused, pouts when you're distracted, gets sleepy when you're away and naps when you pause it. It celebrates 25, 50 and 90-minute focus streaks.
- 📌 **Remembers your plans.** Add reminders in plain English ("submit report Friday 3pm", "call mom in 20 minutes"). You get a heads-up 15 minutes before, then a nudge on time.
- 🍅 **Focus sessions.** Start a 25, 50 or 90-minute session. Mochi shows a countdown and protests if you open YouTube mid-session.
- 🌸 **Grows as you focus.** Every focused minute is 1 XP. Mochi's sprout grows leaves, then a bud, then a flower (11 levels).
- 💬 **Ask Mochi.** "What did I work on this morning?" "When was I most focused?" It answers from your own day.
- 🔊 **Sounds and voice.** Built-in Mac sounds and voice for reminders, milestones and level-ups (both can be turned off).
- 💕 **Petting.** Rub your mouse back and forth over Mochi for hearts. Its eyes follow your cursor.
- 📊 **Writes a daily report.** At 6 pm you get a page with focus time, where your time went, a timeline, your planned tasks, and personal feedback written by the AI.

## Privacy and security (the important part)

| Promise | How it's kept |
|---|---|
| No data leaves your Mac | The AI runs locally through Ollama. Mochi **refuses** to connect to any AI server that isn't `localhost` (see `brain.py`). It has no analytics, accounts or cloud. |
| No screenshots are kept | Each screenshot is OCR'd and **deleted immediately**. Unchanged screens aren't even read. |
| Screen text is short-lived | Screen text is deleted as soon as it's summarized (every ~10 minutes). Only one-line summaries are kept. |
| Sensitive apps are never seen | Password managers, banking, login and checkout pages, and Chrome/Brave/Edge incognito windows are skipped entirely. |
| Secrets get scrubbed | Card numbers, emails, phone numbers, API keys and "password: …" text are redacted before anything is stored. |
| You're in control | Pause (Mochi naps), "Delete all my data", and history auto-deletes after 30 days. Data lives in `~/.mochi`, readable only by your user account. |

> ⚠️ Safari **Private** windows can't be detected automatically. Pause Mochi first, or add `Safari` to `blocked_apps`.

## Install (about 5 minutes)

Requirements: a Mac with Apple Silicon (M1/M2/M3/M4) and 8 GB+ of RAM.

1. Install the free local AI: download **Ollama** from https://ollama.com/download, drag it into Applications and open it once.
2. In Terminal:
   ```bash
   git clone https://github.com/cys278/Mochi-AI-Desk-Pet.git
   cd Mochi-AI-Desk-Pet
   ./setup.sh
   ```
3. Start Mochi like any app: press **⌘ + Space**, type **Mochi**, press Enter.

`setup.sh` creates a **Mochi** app in `~/Applications` and keeps Mochi's libraries in `~/.mochi` (not in iCloud-synced folders, which break them). It works fine with Anaconda installed. Re-run `./setup.sh` any time to repair things.

### Permissions macOS will ask for
Grant these to **Mochi** (or to Terminal if you start it with `./run.sh`):
1. **Screen Recording.** System Settings → Privacy & Security → Screen Recording. After allowing it, quit Mochi and open it again.
2. **Accessibility.** Needed to read window titles. System Settings → Privacy & Security → Accessibility.
3. **Automation** ("wants to control System Events / Chrome"). Click Allow. This is how Mochi reads the active window and tab.

## Using Mochi

- **Click** Mochi to see "today so far". **Double-click** for a jump. **Rub** your mouse over it to pet it.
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
| `distracting_keywords` | youtube, reddit… | What counts as distraction |
| `keep_days` | 30 | History retention |

## How it works

```
screen ──► Watcher (every 5s) ──► privacy filter ──► OCR (Apple Vision) ──► redact ──► SQLite
                                                                                  │
                          Scheduler (every 20s) ◄─────────────────────────────────┘
                          ├─ summaries via local AI (Ollama)  → screen text deleted
                          ├─ reminders → pet bubble + macOS notification
                          └─ daily report → HTML in ~/Documents/Mochi Reports
Pet (PySide6) ◄── moods & speech bubbles
```

Built with Python, PySide6, Apple Vision (via PyObjC), SQLite and Ollama.

## Run the tests
```bash
~/.mochi/venv/bin/python tests/test_core.py
```

## License
MIT. Free to use, fork and improve.
