"""Background workers: the Watcher (looks at the screen) and the Scheduler
(summaries, reminders, daily report). They talk to the pet through two callbacks:
    mood(name)            -> "happy" | "neutral" | "pout" | "sleepy" | "sleep" | "alert"
    say(text, seconds)    -> show a speech bubble
"""
from __future__ import annotations

import subprocess
import threading
import time
from datetime import datetime

from . import capture, privacy, progress, report
from .brain import rule_category
from .config import REPORTS_DIR


def notify(title: str, text: str):
    """macOS notification banner (built in, no extra app)."""
    safe = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    try:
        subprocess.run(["osascript", "-e", f'display notification "{safe(text)}" with title "{safe(title)}" sound name "Glass"'],
                       timeout=3)
    except (subprocess.SubprocessError, OSError):
        pass


class Watcher(threading.Thread):
    """Looks at the screen every few seconds. Also runs focus sessions and Mochi's XP."""

    def __init__(self, cfg, db, mood, say):
        super().__init__(daemon=True)
        self.cfg, self.db, self.mood, self.say = cfg, db, mood, say
        self.paused = threading.Event()
        self.stop_flag = threading.Event()
        self.reader = capture.ScreenReader()
        self._was_idle_since = None
        self._distract_since = None
        self._distract_nag = 0
        self._focus_since = None
        self._focus_last = None
        self._focus_milestone = 0
        self._last_mood = None
        # growth
        self.xp_min = float(db.get_meta("xp_min", 0) or 0)
        self.level = progress.level_for(self.xp_min)
        self._ticks = 0
        # focus session (pomodoro)
        self.session_end = None
        self.session_len = 0
        self.break_end = None
        self._session_nag = 0.0
        self.current_app = ""

    def _set_mood(self, m, force=False):
        if force or m != self._last_mood:
            self._last_mood = m
            self.mood(m)

    # ---- focus sessions --------------------------------------------------
    def start_session(self, minutes: int):
        self.session_end = time.time() + minutes * 60
        self.session_len = minutes
        self.break_end = None
        self._session_nag = 0.0
        self.say(f"Focus session started: {minutes} minutes. I'll guard you from distractions! 🛡️", 6, "session")

    def stop_session(self):
        if self.session_end:
            self.session_end = None
            self.say("Focus session stopped. That's okay, we'll try again later 🌱", 5, "info")

    def _check_session(self, now):
        if self.session_end and now >= self.session_end:
            bonus = max(5, self.session_len // 5)
            self.session_end = None
            self._add_xp(bonus)
            self.break_end = now + 5 * 60
            self._set_mood("happy", force=True)
            self.say(f"Focus session complete! {self.session_len} minutes 🎉 +{bonus} bonus XP. "
                     "Take a 5 minute break ☕", 12, "milestone")
        elif self.break_end and now >= self.break_end:
            self.break_end = None
            self.say("Break's over! Ready for another round? 💪", 8, "heads_up")

    # ---- XP ----------------------------------------------------------------
    def _add_xp(self, minutes):
        self.xp_min += minutes
        lvl = progress.level_for(self.xp_min)
        if lvl > self.level:
            self.level = lvl
            name = progress.NAMES[min(lvl, len(progress.NAMES)) - 1]
            self.say(f"LEVEL UP! I'm level {lvl} now: {name} 🌸 Thanks for focusing!", 10, "levelup")
        self.db.set_meta("xp_min", round(self.xp_min, 2))

    # ---- main loop ---------------------------------------------------------
    def run(self):
        interval = self.cfg["capture_interval_sec"]
        while not self.stop_flag.is_set():
            t0 = time.time()
            try:
                self._check_session(t0)
                if self.paused.is_set():
                    self._set_mood("sleep")
                else:
                    self.tick(interval)
            except Exception as e:  # keep the pet alive no matter what
                print("[mochi] watcher error:", e)
            self.stop_flag.wait(max(0.5, interval - (time.time() - t0)))

    def tick(self, interval):
        now = time.time()
        idle = capture.idle_seconds()
        if idle >= self.cfg["idle_threshold_sec"]:
            self._was_idle_since = self._was_idle_since or (now - idle)
            self.db.add_sample(now, interval, None, None, None, None, idle=True)
            self._set_mood("sleepy")
            return
        if self._was_idle_since:
            away = now - self._was_idle_since
            self._was_idle_since = None
            if away > 300:
                self._set_mood("happy", force=True)
                self.say(f"Welcome back! You were away {report.fmt_dur(away)}.", 5, "welcome")

        app, title, url, private = capture.front_window()
        self.current_app = app
        if private or privacy.is_blocked(app, title, url, self.cfg):
            # record that time passed, but nothing about what was on screen
            self.db.add_sample(now, interval, app if not private else "Private window", None, None, None, private=True)
            self._set_mood("neutral")
            return

        text = self.reader.read()
        if text:
            text = privacy.redact(text)[: self.cfg["ocr_max_chars"]]
        self.db.add_sample(now, interval, app, title, url, text)
        self._update_mood(now, app, title, url, interval)

    def _update_mood(self, now, app, title, url, interval):
        cat = rule_category(app, title, url, self.cfg["distracting_keywords"])
        if cat == "Distraction":
            self._distract_since = self._distract_since or now
            secs = now - self._distract_since
            mins = secs / 60
            if self.session_end and secs >= 20 and now - self._session_nag > 120:
                self._session_nag = now
                left = int((self.session_end - now) // 60) + 1
                self._set_mood("pout", force=True)
                self.say(f"Hey! We're in a focus session 😤 {left} min left. Back to work?", 8, "nag")
                return
            if mins >= 10 and int(mins // 10) > self._distract_nag:
                self._distract_nag = int(mins // 10)
                self.say(f"Psst... {int(mins)} min on {app or 'that'} 👀", 7, "nag")
            self._set_mood("pout" if mins >= 5 else "neutral")
            return
        self._distract_since, self._distract_nag = None, 0

        if cat in ("Deep work", "Learning"):
            self._add_xp(interval / 60)
            if not self._focus_last or now - self._focus_last > 120:
                self._focus_since, self._focus_milestone = now, 0
            self._focus_last = now
            mins = (now - self._focus_since) / 60
            for mark, msg in ((25, "25 minutes of focus! Keep going ✨"),
                              (50, "50 minutes straight! Maybe stretch and sip some water? 💧"),
                              (90, "90 minutes of deep work. You're on fire. Take a real break! 🔥")):
                if mins >= mark and self._focus_milestone < mark:
                    self._focus_milestone = mark
                    self.say(msg, 7, "milestone")
            self._set_mood("happy" if mins >= 10 else "neutral")
        else:
            self._set_mood("neutral")


class Scheduler(threading.Thread):
    def __init__(self, cfg, db, brain, mood, say, on_report):
        super().__init__(daemon=True)
        self.cfg, self.db, self.brain = cfg, db, brain
        self.mood, self.say, self.on_report = mood, say, on_report
        self.stop_flag = threading.Event()
        self.ai_ok = False
        self._last_check_ai = 0
        self._last_prune = 0
        self._report_running = False
        self._sum_lock = threading.Lock()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                self.check_ai()
                self.check_reminders()
                self.maybe_summarize()
                self.maybe_daily_report()
                self.maybe_prune()
            except Exception as e:
                print("[mochi] scheduler error:", e)
            self.stop_flag.wait(20)

    def check_ai(self):
        if time.time() - self._last_check_ai > 300:
            self._last_check_ai = time.time()
            self.ai_ok = self.brain.available()

    def check_reminders(self):
        now = time.time()
        for r in self.db.upcoming_reminders(50):
            if r["done"]:
                continue
            due = r["due_ts"]
            if not r["notified"] and due <= now:
                self.db.mark_reminder(r["id"], "notified")
                self.db.mark_reminder(r["id"], "heads_up")
                self.mood("alert")
                self.say(f"⏰ Now: {r['text']}", 15, "reminder")
                notify("Mochi reminder", r["text"])
            elif not r["heads_up"] and due - now <= 15 * 60 and due - r["created_ts"] > 20 * 60:
                self.db.mark_reminder(r["id"], "heads_up")
                when = datetime.fromtimestamp(due).strftime("%H:%M")
                self.say(f"Heads up! '{r['text']}' at {when}", 10, "heads_up")
                notify("Coming up at " + when, r["text"])

    def maybe_summarize(self, force=False):
        with self._sum_lock:
            self._summarize(force)

    def _summarize(self, force):
        now = time.time()
        window = self.cfg["summary_interval_min"] * 60
        start = self.db.last_activity_end()
        if start is None:
            first = self.db.q("SELECT MIN(ts) AS m FROM samples")
            start = first[0]["m"] if first and first[0]["m"] else None
            if start is None:
                return
        if not force and now - start < window:
            return
        # summarize in chunks so a long gap (laptop asleep) isn't one giant blob
        while start < now - (0 if force else window):
            end = min(start + window, now)
            samples = self.db.samples_between(start, end)
            if samples:
                s = self.brain.summarize(samples, use_ai=self.ai_ok)
                self.db.add_activity(start, end, s["summary"], s["category"], s.get("project", ""), s["focus"])
            else:
                self.db.add_activity(start, end, "No data", "Away", "", 0)
            start = end
        # screen text is only needed until it's summarized: delete it now
        self.db.wipe_ocr_before(start)

    def maybe_daily_report(self):
        hh, mm = map(int, self.cfg["daily_report_time"].split(":"))
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        if (now.hour, now.minute) < (hh, mm) or self.db.report_exists(today):
            return
        s, e = report.day_bounds(now)
        active = self.db.q("SELECT COUNT(*) AS n FROM samples WHERE ts>=? AND ts<? AND idle=0", (s, e))[0]["n"]
        if active * self.cfg["capture_interval_sec"] < 30 * 60:
            return  # less than 30 min of data today: nothing to report
        self.make_report()

    def make_report(self):
        if self._report_running:
            return
        self._report_running = True
        try:
            self.say("Writing today's report... ✍️", 5, "info")
            self.maybe_summarize(force=True)
            path = report.generate(self.db, self.brain, self.cfg, REPORTS_DIR, use_ai=self.ai_ok)
            self.on_report(str(path))
        finally:
            self._report_running = False

    def maybe_prune(self):
        if time.time() - self._last_prune > 3600:
            self._last_prune = time.time()
            self.db.prune(self.cfg["keep_days"])
