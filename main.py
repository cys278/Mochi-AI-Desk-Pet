"""Start Mochi: python main.py"""
from __future__ import annotations

import random
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from mochi import capture, config
from mochi.brain import Brain
from mochi.db import DB
from mochi.engine import Scheduler, Watcher, notify
from mochi.pet import Bridge, Pet


def main():
    if sys.platform != "darwin":
        sys.exit("Mochi currently runs on macOS only.")

    cfg = config.load()
    db = DB(config.DB_PATH)
    brain = Brain(cfg)

    app = QApplication(sys.argv)
    app.setApplicationName("Mochi")
    app.setQuitOnLastWindowClosed(False)
    try:  # no Dock icon: Mochi lives on your desktop and in the menu bar
        from AppKit import NSApp
        NSApp.setActivationPolicy_(1)
    except Exception:
        pass

    bridge = Bridge()
    watcher = Watcher(cfg, db, bridge.mood.emit, bridge.say.emit)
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
