# 🍡 Mochi: an AI desk pet that keeps you company while you work

Mochi is a small dumpling that sits on your Mac's desktop. It watches what you work on, cheers you on during focus streaks, gives you a look when you've been on YouTube too long, reminds you about your plans, and writes you a friendly report at the end of the day.

**100% free. 100% local. Nothing you do ever leaves your Mac.**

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

`setup.sh` creates a **Mochi** app in `~/Applications` and installs Mochi into `~/.mochi` (outside iCloud-synced and privacy-protected folders). After changing the code, run `./setup.sh` again to update the app. It works fine with Anaconda installed. Re-run `./setup.sh` any time to repair things.

### Permissions macOS will ask for
Grant these to **Mochi** (or to Terminal if you start it with `./run.sh`):
1. **Screen Recording.** System Settings → Privacy & Security → Screen Recording. After allowing it, quit Mochi and open it again.
2. **Accessibility.** Needed to read window titles. System Settings → Privacy & Security → Accessibility.
3. **Automation** ("wants to control System Events / Chrome"). Click Allow. This is how Mochi reads the active window and tab.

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

## Design decisions

- **Local-only by construction.** The AI client refuses any non-localhost server, screenshots are deleted after OCR, and screen text is deleted once summarized. Privacy isn't a setting, it's the architecture.
- **Cheap signals first, AI last.** Window titles and URLs answer most questions for free; OCR runs only when the screen actually changed (perceptual diff); the LLM runs once per 10 minutes on a compact text log, not on 5,000 screenshots a day.
- **Rules + AI, each where it's strongest.** Deterministic rules decide distraction/focus live (fast, predictable, testable); the AI labels the ambiguous time afterwards for the report.
- **Push-to-talk, not a wake word.** An always-on microphone in an app that already watches your screen is the wrong trade-off. Voice uses Apple's on-device recognition, so audio never leaves the Mac either.
- **Poll the cursor for petting.** macOS only sends hover events to the active app, and a desk pet is almost never active, so Mochi polls the cursor position itself.
- **Boring, robust install.** A clean environment (Anaconda can't interfere), native arm64 launch (no Rosetta surprises), and an install folder outside iCloud and privacy-protected folders. Each of those came from a real bug.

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
