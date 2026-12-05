"""`mochi doctor`: diagnoses every install problem we've hit, and says exactly how to fix it.

Run it from Terminal:   ./doctor.sh
or inside Mochi:        right-click → ✨ More → 🩺 Run checkup
(Inside Mochi is the only place macOS permissions can be checked accurately, because
permissions belong to the app that asks: running from Terminal checks Terminal's.)
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import plistlib
import sqlite3
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import config

OK, WARN, FAIL = "ok", "warn", "fail"
ICON = {OK: "✅", WARN: "⚠️ ", FAIL: "❌"}
APP = Path.home() / "Applications" / "Mochi.app"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""


def _run(cmd: list[str], timeout: float = 3) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


# ------------------------------------------------------------------- checks
def check_platform() -> Check:
    if sys.platform != "darwin":
        return Check("macOS", FAIL, f"Running on {sys.platform}", "Mochi needs macOS (Apple Silicon recommended).")
    mac = platform.mac_ver()[0]
    arm_cpu = _run(["sysctl", "-n", "hw.optional.arm64"]) == "1"
    machine = platform.machine()
    if arm_cpu and machine != "arm64":
        return Check("Apple Silicon", FAIL, f"Python is running under Rosetta (as {machine}) on an Apple chip",
                     "Start Mochi with ./run.sh or the Mochi app; both force native arm64.")
    return Check("macOS", OK, f"macOS {mac} on {machine}")


def check_python() -> Check:
    v = sys.version.split()[0]
    venv = Path(sys.prefix)
    expected = config.APP_DIR / "venv"
    if "conda" in sys.executable.lower() or os.environ.get("CONDA_PREFIX"):
        return Check("Python", WARN, f"Python {v} from Anaconda ({sys.executable})",
                     "Run `conda deactivate`, then use ./run.sh. Anaconda's Qt libraries clash with PySide6.")
    if venv.resolve() != expected.resolve():
        return Check("Python", WARN, f"Python {v} at {sys.prefix} (not Mochi's environment)",
                     "Use ./run.sh or ./doctor.sh, which run inside ~/.mochi/venv.")
    return Check("Python", OK, f"Python {v} in ~/.mochi/venv")


def check_qt() -> Check:
    bad_env = [k for k in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "DYLD_LIBRARY_PATH") if os.environ.get(k)]
    try:
        import PySide6
    except ImportError:
        return Check("Qt (PySide6)", FAIL, "PySide6 isn't installed", "Run ./setup.sh")
    cocoa = Path(PySide6.__file__).parent / "Qt" / "plugins" / "platforms" / "libqcocoa.dylib"
    if sys.platform == "darwin" and not cocoa.exists():
        return Check("Qt (PySide6)", FAIL, "The Mac window plugin (libqcocoa) is missing",
                     "Run ./setup.sh --clean to reinstall Mochi's libraries.")
    if bad_env:
        return Check("Qt (PySide6)", WARN, f"Environment sets {', '.join(bad_env)} (often Anaconda)",
                     "Start Mochi with ./run.sh or the app; they clear these.")
    return Check("Qt (PySide6)", OK, f"PySide6 {PySide6.__version__}")


def check_mac_frameworks() -> Check:
    missing = []
    for mod in ("Quartz", "Vision", "AppKit", "Speech", "AVFoundation"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    if sys.platform != "darwin":
        return Check("macOS frameworks", WARN, "Not on macOS: screen reading and voice are unavailable")
    if missing:
        sev = FAIL if {"Quartz", "Vision"} & set(missing) else WARN
        return Check("macOS frameworks", sev, f"Missing: {', '.join(missing)}", "Run ./setup.sh")
    return Check("macOS frameworks", OK, "Vision OCR, Quartz, AppKit, Speech, AVFoundation")


def check_install_location() -> Check:
    run_dir = Path(__file__).resolve().parents[1]
    icloud_desktop = (Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "Desktop").exists()
    venv = config.APP_DIR / "venv"
    if not venv.exists():
        return Check("Install", FAIL, "Mochi's environment (~/.mochi/venv) is missing", "Run ./setup.sh")
    if icloud_desktop and (run_dir.is_relative_to(Path.home() / "Desktop")
                           or run_dir.is_relative_to(Path.home() / "Documents")):
        return Check("Install", WARN, "Running from an iCloud-synced folder",
                     "Open Mochi from the app (it runs from ~/.mochi/app). iCloud can corrupt installed libraries.")
    return Check("Install", OK, f"Running from {run_dir}")


def check_app_bundle() -> Check:
    plist = APP / "Contents" / "Info.plist"
    if not plist.exists():
        return Check("Mochi app", WARN, "~/Applications/Mochi.app not found", "Run ./setup.sh --rebuild-app")
    try:
        info = plistlib.loads(plist.read_bytes())
    except Exception:
        return Check("Mochi app", FAIL, "The app's Info.plist is unreadable", "Run ./setup.sh --rebuild-app")
    missing = [k for k in ("NSMicrophoneUsageDescription", "NSSpeechRecognitionUsageDescription") if k not in info]
    if missing:
        return Check("Mochi app", WARN, "Voice support isn't enabled in the app", "Run ./setup.sh (one-time)")
    return Check("Mochi app", OK, f"{info.get('CFBundleIdentifier', '?')} with voice support")


def check_permissions(inside_app: bool) -> list[Check]:
    who = "Mochi" if inside_app else "this Terminal"
    out = []
    try:
        import Quartz
        ok = bool(Quartz.CGPreflightScreenCaptureAccess())
        out.append(Check("Screen Recording", OK if ok else FAIL, f"{'Allowed' if ok else 'Not allowed'} for {who}",
                         "" if ok else "System Settings → Privacy & Security → Screen & System Audio Recording → "
                                       "remove Mochi with −, add ~/Applications/Mochi.app with +, then reopen Mochi."))
    except Exception:
        out.append(Check("Screen Recording", WARN, "Couldn't check (Quartz unavailable)"))
    try:
        hi = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        hi.AXIsProcessTrusted.restype = ctypes.c_bool
        ok = bool(hi.AXIsProcessTrusted())
        out.append(Check("Accessibility", OK if ok else WARN, f"{'Allowed' if ok else 'Not allowed'} for {who}",
                         "" if ok else "System Settings → Privacy & Security → Accessibility → add Mochi. "
                                       "Without it, window titles are blank."))
    except OSError:
        out.append(Check("Accessibility", WARN, "Couldn't check (not on macOS)"))
    if not inside_app:
        out.append(Check("Permissions note", WARN, "Run the checkup from inside Mochi to check Mochi's own permissions",
                         "Right-click Mochi → ✨ More → 🩺 Run checkup"))
    return out


def check_ollama(cfg: dict) -> list[Check]:
    url = cfg["ollama_url"].rstrip("/")
    try:
        with urllib.request.urlopen(url + "/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.load(r).get("models", [])]
    except Exception:
        return [Check("Local AI (Ollama)", WARN, "Ollama isn't running, so Mochi uses simple mode",
                      "Open the Ollama app (download free at ollama.com).")]
    out = []
    model = cfg["ollama_model"]
    have = any(n == model or n.split(":")[0] == model or n.startswith(model + ":") for n in names)
    out.append(Check("Local AI model", OK if have else FAIL, f"{model} {'installed' if have else 'not downloaded'}",
                     "" if have else f"Run: ollama pull {model}"))
    emb = cfg.get("embed_model", "nomic-embed-text")
    has_emb = any(n.split(":")[0] == emb.split(":")[0] for n in names)
    out.append(Check("Memory model", OK if has_emb else WARN,
                     f"{emb} {'installed' if has_emb else 'not downloaded (history search uses keywords instead)'}",
                     "" if has_emb else f"Run: ollama pull {emb}"))
    return out


def check_data() -> list[Check]:
    out = []
    if config.CONFIG_PATH.exists():
        try:
            json.loads(config.CONFIG_PATH.read_text())
            out.append(Check("Settings", OK, "config.json is valid"))
        except json.JSONDecodeError as e:
            out.append(Check("Settings", FAIL, f"config.json has a typo at line {e.lineno}: {e.msg}",
                             "Fix it (often a missing comma) with: open -e ~/.mochi/config.json. "
                             "Until then Mochi ignores your edits."))
    if config.DB_PATH.exists():
        try:
            con = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True, timeout=2)
            res = con.execute("PRAGMA quick_check").fetchone()[0]
            con.close()
            mb = config.DB_PATH.stat().st_size / 1e6
            out.append(Check("Database", OK if res == "ok" else FAIL, f"{mb:.1f} MB, integrity {res}",
                             "" if res == "ok" else "Back up ~/.mochi/mochi.db, then use 'Delete all my data…'."))
        except sqlite3.Error as e:
            out.append(Check("Database", FAIL, f"Can't open: {e}", "Quit Mochi and run ./doctor.sh again."))
    mode = oct(config.APP_DIR.stat().st_mode & 0o777) if config.APP_DIR.exists() else "missing"
    out.append(Check("Data privacy", OK if mode == "0o700" else WARN, f"~/.mochi permissions {mode}",
                     "" if mode == "0o700" else "Run: chmod 700 ~/.mochi"))
    try:
        from . import crypto
        out.append(Check("Encryption", OK, f"Activity text encrypted, key in {crypto.key_location()}"))
    except Exception as e:
        out.append(Check("Encryption", WARN, f"Unavailable ({e})", "Run ./setup.sh to install the crypto library."))
    return out


def run_all(inside_app: bool = False) -> list[Check]:
    cfg = config.load()
    checks = [check_platform(), check_python(), check_qt(), check_mac_frameworks(), check_install_location(),
              check_app_bundle()]
    checks += check_permissions(inside_app) if sys.platform == "darwin" else []
    checks += check_ollama(cfg)
    checks += check_data()
    return checks


def format_report(checks: list[Check]) -> str:
    lines = []
    for c in checks:
        lines.append(f"{ICON[c.status]} {c.name}: {c.detail}")
        if c.fix and c.status != OK:
            lines.append(f"     → {c.fix}")
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    lines.append("")
    lines.append("All good! 🍡" if not fails and not warns else f"{fails} problem(s), {warns} warning(s).")
    return "\n".join(lines)


def main() -> int:
    print("🩺 Mochi checkup\n")
    checks = run_all(inside_app=False)
    print(format_report(checks))
    return 1 if any(c.status == FAIL for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
