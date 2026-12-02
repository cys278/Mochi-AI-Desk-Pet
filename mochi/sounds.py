"""Sound effects and voice using what's built into macOS (afplay + say). Free, offline."""
from __future__ import annotations

import re
import subprocess

_SYS = "/System/Library/Sounds/{}.aiff"
SOUNDS = {
    "click": "Pop", "pet": "Purr", "reminder": "Glass", "heads_up": "Ping",
    "milestone": "Hero", "levelup": "Hero", "nag": "Funk", "welcome": "Pop",
    "done": "Glass", "answer": "Tink", "session": "Submarine",
}
# which kinds of messages Mochi says out loud
VOICE_KINDS = {"reminder", "heads_up", "milestone", "levelup", "nag", "welcome", "today", "answer", "session"}

_voice_proc = None


def play(kind: str, cfg: dict):
    name = SOUNDS.get(kind)
    if not name or not cfg.get("sound", True):
        return
    try:
        subprocess.Popen(["afplay", "-v", "0.6", _SYS.format(name)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def _speakable(text: str) -> str:
    text = re.sub(r"(\d+)h (\d+)m\b", r"\1 hours \2 minutes", text)
    text = re.sub(r"(\d+)m\b", r"\1 minutes", text)
    text = re.sub(r"\bLv\b", "level", text)
    text = re.sub(r"[^\w\s.,!?'\";:()%/-]", "", text)  # drop emoji
    return re.sub(r"\s+", " ", text).strip()


def say(text: str, cfg: dict):
    """Speak with the Mac's built-in voice. Stops whatever Mochi was saying before."""
    global _voice_proc
    if not cfg.get("voice", True):
        return
    if _voice_proc and _voice_proc.poll() is None:
        _voice_proc.terminate()
    args = ["say", "-r", str(cfg.get("voice_rate", 195))]
    if cfg.get("voice_name"):
        args += ["-v", cfg["voice_name"]]
    try:
        _voice_proc = subprocess.Popen(args + [_speakable(text)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
