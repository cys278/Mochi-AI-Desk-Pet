"""Understands simple reminder phrases without any AI.

Handles things like:
  "remind me to call mom in 20 minutes"
  "standup tomorrow at 9:30am"
  "submit the report friday 3pm"
  "dentist on 2026-12-14 at 14:00"
Anything trickier is handed to the local AI.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

_RE_IN = re.compile(r"\bin\s+(\d+)\s*(minutes?|mins?|m|hours?|hrs?|h|days?|d)\b", re.I)
_RE_ISO = re.compile(r"\b(?:on\s+)?(\d{4})-(\d{2})-(\d{2})\b", re.I)
_RE_DAY = re.compile(r"\b(?:on\s+|this\s+|next\s+)?(today|tonight|tomorrow|" + "|".join(_WEEKDAYS) + r")\b", re.I)
_RE_TIME = re.compile(
    r"\b(?:at\s+|by\s+|@\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b"   # 3pm, 9:30 am
    r"|\b(?:at|by|@)\s*(\d{1,2}):(\d{2})\b"                        # at 14:00
    r"|\b(\d{1,2}):(\d{2})\b",                                      # 14:00
    re.I,
)
_RE_LEAD = re.compile(r"^\s*(please\s+)?(remind\s+me\s+(to|about|that)?|reminder:?|don'?t\s+forget\s+(to)?)\s*", re.I)


def _clean(task: str) -> str:
    task = _RE_LEAD.sub("", task)
    task = re.sub(r"\s+(on|at|by|in)\s*$", "", task.strip(), flags=re.I)
    task = re.sub(r"\s{2,}", " ", task).strip(" ,.-")
    return task[:1].upper() + task[1:] if task else task


def parse(text: str, now: datetime | None = None) -> tuple[str, datetime] | None:
    now = now or datetime.now()
    rest = text

    m = _RE_IN.search(rest)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        delta = timedelta(days=n) if unit.startswith("d") else (
            timedelta(hours=n) if unit.startswith("h") else timedelta(minutes=n))
        rest = rest[:m.start()] + rest[m.end():]
        return _clean(rest) or text, now + delta

    day = None
    m = _RE_ISO.search(rest)
    if m:
        day = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
        rest = rest[:m.start()] + rest[m.end():]
    else:
        m = _RE_DAY.search(rest)
        if m:
            word = m.group(1).lower()
            if word in ("today", "tonight"):
                day = now.date()
            elif word == "tomorrow":
                day = (now + timedelta(days=1)).date()
            else:
                ahead = (_WEEKDAYS.index(word) - now.weekday()) % 7
                if m.group(0).lower().startswith("next") and ahead == 0:
                    ahead = 7
                day = (now + timedelta(days=ahead)).date()
            rest = rest[:m.start()] + rest[m.end():]

    hour = minute = None
    m = _RE_TIME.search(rest)
    if m:
        g = m.groups()
        if g[0]:
            hour, minute = int(g[0]) % 12, int(g[1] or 0)
            if g[2].lower() == "pm":
                hour += 12
        elif g[3]:
            hour, minute = int(g[3]), int(g[4])
        else:
            hour, minute = int(g[5]), int(g[6])
        if hour > 23 or minute > 59:
            return None
        rest = rest[:m.start()] + rest[m.end():]

    if day is None and hour is None:
        return None
    if hour is None or minute is None:
        hour, minute = (20, 0) if "tonight" in text.lower() else (9, 0)
    if day is None:
        day = now.date()
        if datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute) <= now:
            day = (now + timedelta(days=1)).date()
    due = datetime(day.year, day.month, day.day, hour, minute)
    # "friday" said on a friday after that time -> next week
    if due <= now and _RE_DAY.search(text) and not re.search(r"\b(today|tonight)\b", text, re.I):
        due += timedelta(days=7)
    return _clean(rest) or text, due
