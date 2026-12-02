"""Settings for Mochi. Everything lives in ~/.mochi on your own Mac."""
from __future__ import annotations

import json
import os
from pathlib import Path

APP_DIR = Path.home() / ".mochi"
DB_PATH = APP_DIR / "mochi.db"
CONFIG_PATH = APP_DIR / "config.json"
REPORTS_DIR = Path.home() / "Documents" / "Mochi Reports"

DEFAULTS = {
    # How often Mochi looks at the screen (seconds)
    "capture_interval_sec": 5,
    # How often the local AI turns raw samples into a short activity summary (minutes)
    "summary_interval_min": 10,
    # No mouse/keyboard for this long = you're away (seconds)
    "idle_threshold_sec": 120,
    # Local AI (Ollama). Must stay on this computer: remote hosts are refused.
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2:3b",
    # When the end-of-day report is written (24h clock)
    "daily_report_time": "18:00",
    # Delete history older than this many days
    "keep_days": 30,
    # Max characters of screen text kept per screenshot
    "ocr_max_chars": 1200,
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
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text()))
        except (json.JSONDecodeError, OSError):
            pass
    else:
        CONFIG_PATH.write_text(json.dumps(DEFAULTS, indent=2))
        os.chmod(CONFIG_PATH, 0o600)
    return cfg


def save(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
    os.chmod(CONFIG_PATH, 0o600)
