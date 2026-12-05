"""Demo mode: a ~60 second scripted tour of Mochi's features with fake data.

Made for screen recordings (LinkedIn!), so the video never shows your real activity.
Watching is paused during the demo and your real state is restored afterwards.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QTimer


def run(pet):
    if getattr(pet, "_demo_running", False):
        return
    pet._demo_running = True
    w = pet.watcher
    saved = {"paused": w.paused.is_set(), "level": w.level, "xp": w.xp_min, "state": pet.state}
    w.demo = True                      # watcher stops changing moods while we perform
    pet.chat.hide()

    def fake_deadline():
        pet._dl = {"id": -1, "title": "CMPT 410 A2", "due_ts": time.time() + 5 * 3600 + 12 * 60}
        pet._dl_checked = time.time() + 3600   # don't refresh from the real DB during the demo

    def petting():
        pet.set_mood("happy")
        pet._burst_hearts(8)
        pet.speak("Hehe, that tickles! 💕 You can pet me with your mouse.", 4, "pet")

    def session():
        w.session_len = 25
        w.session_end = time.time() + 25 * 60
        pet.set_mood("neutral")
        pet.speak("Focus session: 25 minutes. I'll guard you from distractions 🛡️", 5, "session")

    def distracted():
        pet.set_mood("pout")
        pet.speak("Psst... 15 minutes on YouTube 👀", 4, "nag")

    def block():
        pet.start_block(None)
        pet.speak("Okay, I'm sitting right here until you get back to work 😤", 5, "nag")

    def unblock():
        pet.end_block()
        pet.set_mood("happy")
        pet.speak("Yay, you're back! 🎉", 3, "welcome")

    def dance():
        w.session_end = None
        pet.dancing = True
        pet.speak("Ooh, I love this song! 🎶", 4, "info")

    def deadline():
        pet.dancing = False
        fake_deadline()
        pet.set_mood("alert")
        pet.speak("⏳ 5 hours left for CMPT 410 A2! You've got this 💪", 5, "reminder")

    def job():
        pet.set_mood("happy")
        pet.celebrate()
        pet.speak("💼 Logged it: Backend Intern at Shopify! That's #6 this week. Good luck!", 5, "milestone")

    def commit():
        pet.celebrate()
        pet.speak("🎉 Commit! “Add on-device voice input” Ship it!", 4, "milestone")

    def level_up():
        w.level = 5
        w.xp_min = 310
        pet._burst_hearts(10)
        pet.speak("LEVEL UP! I'm level 5 now: Blooming 🌸", 5, "levelup")

    def chat():
        pet.chat.open()
        pet.chat.add_msg("user", "What did I work on today?")
        QTimer.singleShot(1500, lambda: pet.chat.add_msg(
            "mochi", "You focused 3h 40m, mostly on CMPT 410 A2 and polishing my chat panel. "
                     "Your best streak was 52 minutes 🔥 Want me to write your standup?"))

    def standup():
        pet.chat.add_msg("user", "Standup notes")
        QTimer.singleShot(1200, lambda: pet.chat.add_msg(
            "mochi", "Yesterday:\n• Built Mochi's job application tracker\n• Finished CMPT 410 A2 part 1\n"
                     "Today:\n• Finish A2 part 2 before the deadline\n• Record Mochi's demo\n"
                     "Blockers:\n• None 🎉\n\n📋 Copied to your clipboard."))

    def card():
        pet.chat.hide()
        pet.make_weekly_card(demo=True)

    def finish():
        w.level, w.xp_min = saved["level"], saved["xp"]
        w.session_end = None
        pet.dancing = False
        pet._dl_checked = 0
        if pet._blocking:
            pet.end_block()
        w.demo = False
        pet._demo_running = False
        pet.set_mood(saved["state"] if saved["state"] != "alert" else "neutral")
        pet.speak("That's me! 100% local, 100% private, 100% free 🍡", 6, "welcome")

    steps = [
        (0, lambda: (pet.set_mood("happy"), pet.speak("Hi! I'm Mochi 🍡 a private AI desk pet that lives on your Mac.",
                                                      5, "welcome"))),
        (5, petting), (10, session), (15, distracted), (19, block), (26, unblock), (30, dance),
        (35, deadline), (41, job), (47, commit), (52, level_up), (58, chat), (66, standup), (74, card), (82, finish),
    ]
    for at, fn in steps:
        QTimer.singleShot(int(at * 1000), fn)
