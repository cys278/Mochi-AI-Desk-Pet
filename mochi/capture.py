"""Seeing the screen on macOS: front app, window title, idle time, screenshot + OCR.

Uses only things built into macOS (screencapture, osascript, ioreg, Apple Vision OCR).
Screenshots are written to a private temp folder and deleted right after OCR.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

_TMP = Path(tempfile.mkdtemp(prefix="mochi-"))
os.chmod(_TMP, 0o700)

_FRONT_SCRIPT = """
tell application "System Events"
    set frontProc to first application process whose frontmost is true
    set appName to name of frontProc
    set winTitle to ""
    try
        set winTitle to name of front window of frontProc
    end try
end tell
return appName & "||~||" & winTitle
"""

_CHROMIUM = {"Google Chrome", "Brave Browser", "Microsoft Edge", "Arc", "Chromium", "Vivaldi"}


def _osa(script: str, timeout: float = 2.0) -> str:
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return ""


def front_window() -> tuple[str, str, str, bool]:
    """Return (app, window_title, url, is_private_window)."""
    out = _osa(_FRONT_SCRIPT)
    app, _, title = out.partition("||~||")
    url, private = "", False
    if app in _CHROMIUM:
        mode = _osa(f'tell application "{app}" to return mode of front window')
        private = mode == "incognito"
        if not private:
            url = _osa(f'tell application "{app}" to return URL of active tab of front window')
    elif app == "Safari":
        url = _osa('tell application "Safari" to return URL of front document')
    return app, title, url, private


def idle_seconds() -> float:
    """Seconds since the last keyboard/mouse input."""
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=2).stdout
    except (subprocess.SubprocessError, OSError):
        return 0.0
    for line in out.splitlines():
        if "HIDIdleTime" in line:
            try:
                return int(line.split("=")[-1].strip()) / 1e9
            except ValueError:
                return 0.0
    return 0.0


def has_screen_permission() -> bool:
    try:
        import Quartz
        if Quartz.CGPreflightScreenCaptureAccess():
            return True
        Quartz.CGRequestScreenCaptureAccess()  # shows the macOS permission prompt
        return False
    except Exception:
        return True  # older pyobjc: just try


class ScreenReader:
    """Takes a screenshot, skips it if the screen barely changed, OCRs it, deletes it."""

    def __init__(self, change_threshold: float = 2.5):
        self.change_threshold = change_threshold
        self._last_thumb = None
        self._vision = _load_vision()
        # cost accounting for the benchmark (see tools/benchmark.py)
        self.captures = self.unchanged = self.ocr_runs = 0
        self.capture_ms = self.ocr_ms = 0.0

    def read(self) -> str | None:
        """Return new screen text, or None if the screen hasn't changed."""
        path = _TMP / "shot.png"
        try:
            t0 = time.perf_counter()
            subprocess.run(["screencapture", "-x", "-m", "-t", "png", str(path)], timeout=5, check=True)
            with Image.open(path) as img:
                thumb = img.convert("L").resize((96, 60))
            self.captures += 1
            self.capture_ms += (time.perf_counter() - t0) * 1000
            if self._last_thumb is not None:
                # perceptual diff on a tiny grayscale thumbnail: skip OCR when nothing really changed
                diff = ImageStat.Stat(ImageChops.difference(thumb, self._last_thumb)).mean[0]
                if diff < self.change_threshold:
                    self.unchanged += 1
                    return None
            self._last_thumb = thumb
            t1 = time.perf_counter()
            text = self._ocr(path)
            self.ocr_runs += 1
            self.ocr_ms += (time.perf_counter() - t1) * 1000
            return text
        except (subprocess.SubprocessError, OSError):
            return None
        finally:
            if path.exists():
                path.unlink()  # never keep screenshots

    def _ocr(self, path: Path) -> str:
        if not self._vision:
            return ""
        Vision, NSURL = self._vision
        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(str(path)), None)
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelFast)
        req.setUsesLanguageCorrection_(False)
        ok, _err = handler.performRequests_error_([req], None)
        if not ok:
            return ""
        lines = []
        for obs in req.results() or []:
            cands = obs.topCandidates_(1)
            if cands:
                lines.append(str(cands[0].string()))
        return "\n".join(lines)


def _load_vision():
    try:
        import Vision
        from Foundation import NSURL
        return Vision, NSURL
    except Exception:
        print("[mochi] Apple Vision OCR not available; using window titles only.")
        return None


def front_window_bounds() -> tuple[int, int, int, int] | None:
    """(x, y, width, height) of the frontmost window, in screen points."""
    out = _osa('tell application "System Events" to tell (first application process whose frontmost is true) '
               'to get {position, size} of front window')
    try:
        x, y, w, h = (int(float(v)) for v in out.split(","))
        return x, y, w, h
    except ValueError:
        return None


def music_playing() -> str:
    """'Spotify' / 'Music' if one of them is playing right now, else ''.
    Checks the process first, so it never launches (or asks to locate) an app you don't have open."""
    for app in ("Spotify", "Music"):
        try:
            running = subprocess.run(["pgrep", "-xq", app], timeout=2).returncode == 0
        except (subprocess.SubprocessError, OSError):
            running = False
        if running and _osa(f'tell application "{app}" to return (player state as string)') == "playing":
            return app
    return ""


def last_git_commit(repo: str) -> tuple[float, str] | None:
    """(mtime, message) of the newest commit entry in a repo's HEAD log."""
    log = Path(repo).expanduser() / ".git" / "logs" / "HEAD"
    try:
        mtime = log.stat().st_mtime
        with open(log, "rb") as f:
            f.seek(max(0, log.stat().st_size - 4096))
            lines = f.read().decode("utf-8", "replace").strip().splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        meta, _, msg = line.partition("\t")
        if msg.startswith("commit"):
            return mtime, msg.split(":", 1)[-1].strip()
        return mtime, ""
    return None


_battery_cache: tuple[float, tuple[int, bool] | None] = (0.0, None)


def battery() -> tuple[int, bool] | None:
    """(percent, on_power_adapter), or None on Macs without a battery. Cached for a minute."""
    global _battery_cache
    if time.time() - _battery_cache[0] < 60:
        return _battery_cache[1]
    out = ""
    try:
        out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=2).stdout
    except (subprocess.SubprocessError, OSError):
        pass
    m = re.search(r"(\d+)%", out)
    val = (int(m.group(1)), "AC Power" in out) if m else None
    _battery_cache = (time.time(), val)
    return val
