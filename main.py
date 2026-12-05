"""Start Mochi: python main.py"""
from __future__ import annotations

import os
import random
import signal
import sys


def _fix_qt_plugin_path():
    """Anaconda (and some other tools) point Qt at their own plugins, which breaks PySide6.
    Always use the plugins that ship inside PySide6 itself."""
    for var in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        os.environ.pop(var, None)
    try:
        import PySide6
        plugins = os.path.join(os.path.dirname(PySide6.__file__), "Qt", "plugins")
        if os.path.isdir(plugins):
            os.environ["QT_PLUGIN_PATH"] = plugins
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = os.path.join(plugins, "platforms")
    except ImportError:
        sys.exit("PySide6 is missing. Run ./setup.sh first.")


_fix_qt_plugin_path()

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from mochi import capture, config, style
from mochi.brain import Brain
from mochi.db import DB
from mochi.engine import Scheduler, Watcher, notify
from mochi.pet import Bridge, Pet


_lock_file = None


def _already_running() -> bool:
    """Only one Mochi at a time. The lock frees itself automatically if Mochi crashes."""
    global _lock_file
    import fcntl
    config.APP_DIR.mkdir(parents=True, exist_ok=True)
    _lock_file = open(config.APP_DIR / "mochi.lock", "w")
    try:
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def main():
    if sys.platform != "darwin":
        sys.exit("Mochi currently runs on macOS only.")
    if _already_running():
        sys.exit("Mochi is already running 🍡 (look for it on your screen or in the menu bar).")

    cfg = config.load()
    db = DB(config.DB_PATH)
    brain = Brain(cfg)

    app = QApplication(sys.argv)
    app.setApplicationName("Mochi")
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(style.APP)
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icon.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))  # Mochi's face instead of the Python rocket in dialogs
    try:  # no Dock icon: Mochi lives on your desktop and in the menu bar
        from AppKit import NSApp
        NSApp.setActivationPolicy_(1)
    except Exception:
        pass

    bridge = Bridge()
    watcher = Watcher(cfg, db, bridge.mood.emit, bridge.say.emit, bridge.event.emit)
    scheduler = Scheduler(cfg, db, brain, bridge.mood.emit, bridge.say.emit,
                          lambda path: (bridge.report_ready.emit(path),
                                        notify("Mochi", "Your daily report is ready 📊")))
    pet = Pet(cfg, db, brain, watcher, scheduler, bridge)
    pet.show()

    if not capture.has_screen_permission():
        pet.speak("I need Screen Recording permission to see your work. "
                  "Allow it in System Settings → Privacy & Security, then restart me.", 20, "nag")
    elif not brain.available():
        pet.speak(f"Hi! I'm Mochi 🍡 My AI brain ({cfg['ollama_model']}) isn't running, "
                  "so I'll use simple mode for now.", 10, "welcome")
    else:
        pet.speak(random.choice(["Hi! I'm Mochi 🍡 I'll keep you company today.",
                                "Mochi reporting for duty! 🍡 Let's have a great session.",
                                "Hello again! 🌱 Rub me with your mouse if you need a pet break."]), 7, "welcome")

    watcher.start()
    scheduler.start()

    # let Ctrl+C in Terminal quit cleanly
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)
    keepalive.start(500)

    code = app.exec()
    watcher.stop_flag.set()
    scheduler.stop_flag.set()
    sys.exit(code)


if __name__ == "__main__":
    main()
