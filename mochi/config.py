"""Settings for Mochi. Everything lives in ~/.mochi on your own Mac."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("MOCHI_HOME") or Path.home() / ".mochi")  # MOCHI_HOME: tests/CI
DB_PATH = APP_DIR / "mochi.db"
CONFIG_PATH = APP_DIR / "config.json"
REPORTS_DIR = Path.home() / "Documents" / "Mochi Reports"

DEFAULTS: dict[str, Any] = {
    # How often Mochi looks at the screen while you're active (seconds). It slows down by itself
    # while you read (15s), when you're away (30s) and on low battery (see low_battery_pct).
    "capture_interval_sec": 5,
    "low_battery_pct": 20,
    # How often the local AI turns raw samples into a short activity summary (minutes)
    "summary_interval_min": 10,
    # No mouse/keyboard for this long = you're away (seconds)
    "idle_threshold_sec": 300,
    # Local AI (Ollama). Must stay on this computer: remote hosts are refused.
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2:3b",
    # Small local model for "Ask your history" search (ollama pull nomic-embed-text). Optional.
    "embed_model": "nomic-embed-text",
    # When the end-of-day report is written (24h clock)
    "daily_report_time": "18:00",
    # Delete history older than this many days
    "keep_days": 30,
    # Max characters of screen text kept per screenshot
    "ocr_max_chars": 1200,
    # What the MCP server shares with AI assistants: "summaries" (no window titles/URLs/screen text) or "full"
    "mcp_detail": "summaries",
    # Which character: "mochi" (dumpling), "cat" or "dog" (also in the right-click menu)
    "skin": "mochi",
    # Sound effects, and Mochi talking out loud (macOS voices)
    "sound": True,
    "voice": True,
    "voice_name": "",      # e.g. "Samantha"; empty = your Mac's default voice
    "voice_rate": 195,
    # Never capture these apps (matched case-insensitively, substring)
    "blocked_apps": [
        "1Password", "Bitwarden", "LastPass", "Dashlane", "Keychain Access",
        "Passwords", "KeePassXC", "System Settings", "loginwindow",
    ],
    # Never capture windows whose title or URL contains any of these
    "blocked_keywords": [
        "bank", "banking", "paypal", "venmo", "wise.com", "stripe.com/dashboard",
        "password", "private browsing", "incognito", "login", "sign in", "checkout",
    ],
    # Counted as focused work (matched against app name, window title and URL)
    "focus_keywords": [
        "sharepoint.com", "office.com", "onedrive", ".pptx", ".docx", ".xlsx", "canvas.",
        ".pdf", "preview", "acrobat", "skim", "myexperience.sfu.ca",
        "claude", "chatgpt", "gemini.google",
        "linkedin.com/jobs", "indeed.com", "myworkdayjobs", "workday", "greenhouse.io",
        "lever.co", "glassdoor", "joinhandshake", "handshake", "wellfound",
        "docs.google.com", "sheets.google", "slides.google", "overleaf", "github.com",
    ],
    # Course codes Mochi tracks study time for (prefix of codes like "CMPT 410")
    "course_prefixes": ["CMPT", "MACM", "MATH", "STAT", "ENSC", "IAT", "BUS", "ECON", "PHYS", "CHEM",
                        "BISC", "PSYC", "ENGL", "PHIL", "COGS", "CS", "SE", "ECE", "COMP", "INFO", "DATA"],
    # Daily focus goal in minutes (for streaks and the weekly card)
    "daily_goal_min": 120,
    # Your birthday as "MM-DD" for a party hat 🎉 (leave empty to skip)
    "birthday": "",
    # Mochi walks over and sits on YouTube & co. after this many minutes (0 = never)
    "doomscroll_min": 15,
    # Nudge when you switch apps this many times in 10 minutes (0 = never)
    "tab_hop_limit": 30,
    # Git repositories to celebrate commits in (add with "Watch a git repo…")
    "git_repos": [],
    # Counted as distraction
    "distracting_keywords": [
        "youtube", "netflix", "instagram", "tiktok", "reddit", "twitter", "x.com",
        "facebook", "twitch", "primevideo", "disneyplus",
    ],
}


def load() -> dict:
    """Load config, creating the private app folder and default file if needed."""
    APP_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(APP_DIR, 0o700)  # only your user account can read it
    cfg = dict(DEFAULTS)
    saved = {}
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text())
            cfg.update(saved)
        except (json.JSONDecodeError, OSError):
            saved = {}
    changed = bool(set(DEFAULTS) - set(saved))  # settings added in newer versions
    changed |= _merge_new_defaults(cfg, saved)
    if changed:
        save(cfg)  # so new settings show up in the file and are easy to edit
    return cfg


# Defaults that were added after v8, so existing installs pick them up automatically.
_ADDED_AFTER_V8 = {"focus_keywords": (".pdf", "preview", "acrobat", "skim", "myexperience.sfu.ca")}
_MERGED_LISTS = ("focus_keywords", "distracting_keywords", "blocked_apps", "blocked_keywords", "course_prefixes")


def _merge_new_defaults(cfg: dict, saved: dict) -> bool:
    """Add sites that newer versions put on the default lists, without re-adding anything you removed.
    `_defaults_seen` remembers which defaults you've already been offered."""
    seen: dict[str, list] | None = saved.get("_defaults_seen")
    if seen is None:  # first run with this feature: you'd already been offered v8's defaults
        seen = {k: [v for v in DEFAULTS[k] if v not in _ADDED_AFTER_V8.get(k, ())] for k in _MERGED_LISTS}
    changed = "_defaults_seen" not in saved
    for key in _MERGED_LISTS:
        mine: list = cfg.get(key, [])
        defaults: list = DEFAULTS[key]
        already = set(seen.get(key, []))
        new = [v for v in defaults if v not in already and v not in mine]
        if new:
            cfg[key] = new + mine
            changed = True
        seen[key] = sorted(already | set(defaults))
    cfg["_defaults_seen"] = seen
    return changed


def save(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
    os.chmod(CONFIG_PATH, 0o600)


def set_value(key: str, value):
    """Change one setting on disk without overwriting anything else you edited by hand."""
    try:
        data = json.loads(CONFIG_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        data = dict(DEFAULTS)
    data[key] = value
    save(data)
