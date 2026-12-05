"""The local AI brain (Ollama on your Mac), plus simple rule-based fallbacks.

Mochi refuses to talk to any AI server that isn't on this computer, so your
screen data can never be sent to the internet by accident.
"""
from __future__ import annotations

import json
import urllib.request
from collections import Counter
from datetime import datetime
from urllib.parse import urlparse

from . import skins

CATEGORIES = ["Deep work", "Communication", "Meetings", "Learning", "Browsing", "Admin", "Distraction", "Away"]

_APP_RULES = {
    "Deep work": ["code", "xcode", "terminal", "iterm", "warp", "pycharm", "intellij", "android studio",
                  "figma", "sketch", "word", "pages", "excel", "numbers", "keynote", "powerpoint",
                  "notion", "obsidian", "cursor", "zed", "sublime", "photoshop", "illustrator", "final cut",
                  "logic pro", "blender", "jupyter", "datagrip", "postman"],
    "Communication": ["slack", "mail", "outlook", "messages", "discord", "whatsapp", "telegram", "teams", "spark"],
    "Meetings": ["zoom", "facetime", "meet.google", "webex", "around"],
    "Learning": ["udemy", "coursera", "stackoverflow", "docs.", "developer.apple", "leetcode", "khanacademy",
                 "kindle", "books", "wikipedia"],
    "Admin": ["calendar", "finder", "reminders", "notes", "preview", "system"],
}
_BROWSERS = ["safari", "chrome", "firefox", "arc", "brave", "edge", "opera", "vivaldi"]


def rule_category(app: str, title: str, url: str, distracting: list[str], focus=()) -> str:
    hay = f"{app} {title} {url}".lower()
    if any(k in hay for k in distracting):
        return "Distraction"
    if any(k.lower() in hay for k in focus):
        return "Deep work"
    for cat in ("Meetings", "Learning", "Communication", "Deep work", "Admin"):
        if any(k in hay for k in _APP_RULES[cat]):
            return cat
    if any(b in (app or "").lower() for b in _BROWSERS):
        return "Browsing"
    return "Admin"


class Brain:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.url = cfg["ollama_url"].rstrip("/")
        host = urlparse(self.url).hostname
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("For your privacy Mochi only talks to an AI running on this Mac (localhost).")
        self.model = cfg["ollama_model"]

    # ---- low level -----------------------------------------------------
    def available(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=2) as r:
                names = [m.get("name", "") for m in json.load(r).get("models", [])]
            return any(n == self.model or n.startswith(self.model + ":") or n.split(":")[0] == self.model
                       for n in names)
        except Exception:
            return False

    def embed(self, texts: list[str], timeout: float = 120) -> list[list[float]] | None:
        """Embeddings from the local embedding model, or None if it isn't installed/running."""
        model = self.cfg.get("embed_model", "nomic-embed-text")
        if not texts:
            return []
        body = {"model": model, "input": texts}
        req = urllib.request.Request(self.url + "/api/embed", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.load(r).get("embeddings")
            return out if out and len(out) == len(texts) else None
        except Exception:
            return None

    def generate(self, prompt: str, system: str = "", as_json: bool = False, timeout: float = 120) -> str:
        body = {"model": self.model, "prompt": prompt, "system": system, "stream": False,
                "options": {"temperature": 0.3}}
        if as_json:
            body["format"] = "json"
        req = urllib.request.Request(self.url + "/api/generate", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r).get("response", "").strip()

    # ---- tasks ---------------------------------------------------------
    def summarize(self, samples: list, use_ai: bool, strict: bool = False) -> dict:
        """Turn a few minutes of samples into {summary, category, project, focus}.
        strict=True raises instead of falling back to the rules (used by the evaluation harness)."""
        active = [s for s in samples if not s["idle"]]
        if not active:
            return {"summary": "Away from the computer", "category": "Away", "project": "", "focus": 0}
        apps = Counter((s["app"] or "?") for s in active)
        top_app = apps.most_common(1)[0][0]
        cats = Counter(rule_category(s["app"], s["title"], s["url"], self.cfg["distracting_keywords"],
                                     self.cfg.get("focus_keywords", []))
                       for s in active if not s["private"])
        fallback = {
            "summary": f"Mostly in {top_app}",
            "category": cats.most_common(1)[0][0] if cats else "Admin",
            "project": "",
            "focus": 3,
        }
        if not use_ai:
            return fallback

        lines, seen = [], set()
        for s in active:
            key: object
            if s["private"]:
                key = "private"
                text = "[private window - not captured]"
            else:
                key = (s["app"], s["title"])
                text = f"{s['app']} | {s['title'] or ''} | {s['url'] or ''}"
                if s["ocr"]:
                    text += "\n  screen: " + s["ocr"][:400].replace("\n", " / ")
            if key in seen and not s["ocr"]:
                continue
            seen.add(key)
            lines.append(text)
        log = "\n".join(lines)[:6000]
        secs: Counter = Counter()
        for s in active:
            secs[s["app"] or "?"] += s.get("dur", 5) if isinstance(s, dict) else 5
        app_mix = ", ".join(f"{a} ({int(t // 60)}m)" for a, t in secs.most_common(5))

        prompt = f"""Here is what was on a person's screen over the last few minutes.
Apps used: {app_mix}

{log}

Reply with JSON only:
{{"summary": "<one short sentence, what they were doing, e.g. 'Debugging the login API in VS Code'>",
 "category": "<one of: {', '.join(CATEGORIES[:-1])}>",
 "project": "<project or topic name if obvious, else empty>",
 "focus": <1-5, how focused the work looked>}}"""
        try:
            data = json.loads(self.generate(prompt, system="You summarize computer activity. Be brief and factual.",
                                            as_json=True))
            if data.get("category") not in CATEGORIES:
                if strict:
                    raise ValueError(f"model returned an invalid category: {data.get('category')!r}")
                data["category"] = fallback["category"]
            data["focus"] = max(1, min(5, int(data.get("focus", 3))))
            data["summary"] = str(data.get("summary") or fallback["summary"])[:200]
            data["project"] = str(data.get("project") or "")[:80]
            return data
        except Exception:
            if strict:
                raise
            return fallback

    def parse_reminder(self, text: str, now: datetime) -> tuple[str, datetime] | None:
        prompt = f"""Now is {now.strftime('%A %Y-%m-%d %H:%M')}.
The user said: "{text}"
Extract the reminder. Reply with JSON only:
{{"task": "<what to be reminded about>", "due": "<YYYY-MM-DD HH:MM in 24h local time>"}}
If no time is given use 09:00. If no date is given use today, or tomorrow if that time has passed."""
        try:
            data = json.loads(self.generate(prompt, as_json=True, timeout=60))
            due = datetime.strptime(data["due"].strip(), "%Y-%m-%d %H:%M")
            return (data.get("task") or text).strip(), due
        except Exception:
            return None

    def coach_feedback(self, stats_text: str) -> str | None:
        prompt = f"""You are Mochi, {skins.get(self.cfg.get("skin", "mochi"))["describe"]}, who watched your human work today.
Here are today's stats:

{stats_text}

Write their end-of-day feedback in under 170 words, speaking to them as "you":
1. What they got done (be specific, use the timeline).
2. What pulled their focus, if anything.
3. Two small, concrete suggestions for tomorrow.
Warm and encouraging, a tiny bit playful, never preachy. Plain text, short paragraphs, no markdown,
no roleplay actions in asterisks."""
        try:
            return self.generate(prompt, timeout=180)
        except Exception:
            return None
