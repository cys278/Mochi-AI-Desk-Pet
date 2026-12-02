"""Privacy rules: what Mochi refuses to look at, and what it scrubs from screen text."""
from __future__ import annotations

import re

_PATTERNS = [
    # card-like numbers: 13-19 digits with optional spaces/dashes
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[number]"),
    # emails
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    # API keys / tokens (long random-looking strings, common prefixes)
    (re.compile(r"\b(?:sk|pk|ghp|gho|xox[abp]|AKIA|AIza)[-_A-Za-z0-9]{12,}\b"), "[secret]"),
    (re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"), "[secret]"),
    # "password: xyz" style lines
    (re.compile(r"(?i)(pass(word|code)?|pin|otp|token|secret)\s*[:=]\s*\S+"), r"\1: [hidden]"),
    # phone numbers
    (re.compile(r"\+?\d[\d ()-]{8,}\d"), "[phone]"),
]


def is_blocked(app: str, title: str, url: str, cfg: dict) -> bool:
    """True if this window must never be captured."""
    app_l = (app or "").lower()
    for blocked in cfg["blocked_apps"]:
        if blocked.lower() in app_l:
            return True
    hay = f"{title or ''} {url or ''}".lower()
    return any(k.lower() in hay for k in cfg["blocked_keywords"])


def redact(text: str) -> str:
    """Remove obviously sensitive bits from OCR text before it is stored."""
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


def is_distracting(app: str, title: str, url: str, cfg: dict) -> bool:
    hay = f"{app or ''} {title or ''} {url or ''}".lower()
    return any(k in hay for k in cfg["distracting_keywords"])
