"""Background workers: the Watcher (looks at the screen) and the Scheduler
(summaries, reminders, daily report). They talk to the pet through two callbacks:
    mood(name)            -> "happy" | "neutral" | "pout" | "sleepy" | "sleep" | "alert"
    say(text, seconds)    -> show a speech bubble
"""
from __future__ import annotations

import json
import random
import subprocess
import threading
import time
from datetime import datetime

from . import capture, insights, privacy, progress, report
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

    def __init__(self, cfg, db, mood, say, event=lambda name, payload=None: None):
        super().__init__(daemon=True)
        self.cfg, self.db, self.mood, self.say, self.event = cfg, db, mood, say, event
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
        self.mode = "active"
        self.mode_seconds: dict = {}
        self._started_at = time.time()
        self._stats_written = 0.0
        # smart helpers
        self.switches = insights.SwitchCounter(600)
        self._hop_nag = 0.0
        self._night_nag = 0.0
        self.demo = False                  # demo mode is performing; don't touch moods
        self.blocking = False              # Mochi is sitting on a distracting video
        self.block_snooze_until = 0.0
        self.music = ""
        self.break_context = ""            # "where was I?" from before the last break
        self._git_seen = {}
        for repo in cfg.get("git_repos", []):
            last = capture.last_git_commit(repo)
            if last:
                self._git_seen[repo] = last[0]

    def snooze_block(self, seconds=300):
        """You clicked Mochi while it was sitting on your video: 5 more minutes."""
        self.block_snooze_until = time.time() + seconds
        if self.blocking:
            self.blocking = False
            self.event("block_end", None)

    def watch_repo(self, path: str):
        if path not in self.cfg.setdefault("git_repos", []):
            self.cfg["git_repos"].append(path)
        last = capture.last_git_commit(path)
        self._git_seen[path] = last[0] if last else 0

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
    # ---- adaptive capture ----------------------------------------------------
    def choose_interval(self, idle: float) -> tuple[str, float]:
        """How often to look, based on what you're doing. Returns (mode, seconds).
        typing/clicking -> every 5s · reading (no input for 20s+) -> 15s · away -> 30s
        on battery below 20% -> 'saver': at most every 15s and no screen reading (titles only)."""
        base = self.cfg["capture_interval_sec"]
        batt = capture.battery()
        low = batt is not None and not batt[1] and batt[0] <= self.cfg.get("low_battery_pct", 20)
        if idle >= self.cfg["idle_threshold_sec"]:
            mode, secs = "away", 30.0
        elif idle >= 20:
            mode, secs = "reading", 15.0
        else:
            mode, secs = "active", float(base)
        if low:
            mode, secs = "saver", max(secs, 15.0)
        return mode, secs

    def run(self):
        last = time.time()
        wait = float(self.cfg["capture_interval_sec"])
        while not self.stop_flag.is_set():
            t0 = time.time()
            dur = min(max(t0 - last, 0.5), 60.0)   # real time this sample stands for
            last = t0
            try:
                if not self.demo:            # demo mode is performing; leave the pet alone
                    self._check_session(t0)
                    if self.paused.is_set():
                        self._set_mood("sleep")
                        wait = 5.0
                    else:
                        idle = self.tick(dur)
                        self.mode, wait = self.choose_interval(idle)
                        self.mode_seconds[self.mode] = self.mode_seconds.get(self.mode, 0.0) + dur
                self._write_stats(t0)
            except Exception as e:  # keep the pet alive no matter what
                print("[mochi] watcher error:", e)
            self.stop_flag.wait(max(0.5, wait - (time.time() - t0)))

    def _write_stats(self, now):
        """Counters for tools/benchmark.py, written once a minute to ~/.mochi/stats.json."""
        if now - self._stats_written < 60:
            return
        self._stats_written = now
        r = self.reader
        stats = {"since": self._started_at, "updated": now, "ticks": self._ticks, "mode": self.mode,
                 "mode_seconds": self.mode_seconds, "captures": r.captures, "unchanged_skipped": r.unchanged,
                 "ocr_runs": r.ocr_runs, "avg_capture_ms": round(r.capture_ms / max(1, r.captures), 1),
                 "avg_ocr_ms": round(r.ocr_ms / max(1, r.ocr_runs), 1)}
        try:
            from .config import APP_DIR
            tmp = APP_DIR / "stats.json.tmp"
            tmp.write_text(json.dumps(stats, indent=2))
            tmp.replace(APP_DIR / "stats.json")
        except OSError:
            pass

    def tick(self, interval):
        now = time.time()
        self._ticks += 1
        if self._ticks % 3 == 0:
            self._check_music()
            self._check_git()
        idle = capture.idle_seconds()
        if idle >= self.cfg["idle_threshold_sec"]:
            if not self._was_idle_since:
                self._was_idle_since = now - idle
                self.break_context = insights.where_was_i(self.db, self.cfg, self._was_idle_since)
            self.db.add_sample(now, interval, None, None, None, None, idle=True)
            self._set_mood("sleepy")
            return idle
        if self._was_idle_since:
            away = now - self._was_idle_since
            self._was_idle_since = None
            if away > 300:
                self._set_mood("happy", force=True)
                self.say(f"Welcome back! You were away {report.fmt_dur(away)}. {self.break_context}", 12, "welcome")
        self._check_briefing(now)
        self._check_late_night(now)

        app, title, url, private = capture.front_window()
        self.current_app = app
        if private or privacy.is_blocked(app, title, url, self.cfg):
            # record that time passed, but nothing about what was on screen
            self.db.add_sample(now, interval, app if not private else "Private window", None, None, None, private=True)
            self._set_mood("neutral")
            return idle

        text = None if self.mode == "saver" else self.reader.read()   # battery saver: titles only
        if text:
            self._check_job_application(app, title, url, text)
            text = privacy.redact(text)[: self.cfg["ocr_max_chars"]]
        self.db.add_sample(now, interval, app, title, url, text)
        self._check_tab_hopping(now, app)
        self._update_mood(now, app, title, url, interval)
        return idle

    # ---- smart helpers -------------------------------------------------------
    def _check_briefing(self, now):
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        if time.localtime(now).tm_hour >= 5 and self.db.get_meta("briefing_date") != today:
            self.db.set_meta("briefing_date", today)
            self.event("briefing", insights.briefing(self.db, self.cfg))

    def _check_late_night(self, now):
        hour = time.localtime(now).tm_hour
        if 1 <= hour < 5 and now - self._night_nag > 3600:
            self._night_nag = now
            self.say(random.choice([f"It's {hour}am 🌙 Your brain does its best work after sleep. Bed soon?",
                                    f"{hour}am already! Save your work and get some rest? 😴",
                                    "Late-night grind... proud of you, but sleep counts too 🌙"]), 10, "heads_up")

    def _check_tab_hopping(self, now, app):
        limit = self.cfg.get("tab_hop_limit", 30)
        n = self.switches.add(now, app)
        if limit and n >= limit and now - self._hop_nag > 1200:
            self._hop_nag = now
            self.say(f"You switched apps {n} times in 10 minutes 🌀 Wanna pick one thing and focus on it?",
                     9, "nag")

    def _check_job_application(self, app, title, url, text):
        site = insights.job_site(title or "", url or "")
        if not site or not insights.looks_submitted(text):
            return
        company, role = insights.guess_company_role(title or "", url or "", site)
        company = company or site
        role = role or "a role"
        if self.db.recent_job(company, role):
            return
        self.db.add_job(company, role, site, url or "")
        week_start = time.time() - 7 * 86400
        n = len(self.db.jobs(week_start))
        self._set_mood("happy", force=True)
        self.event("celebrate", None)
        self.say(f"💼 Logged it: {role} at {company}! That's #{n} this week. Good luck!", 10, "milestone")

    def _check_music(self):
        playing = capture.music_playing()
        if playing != self.music:
            self.music = playing
            self.event("dance", bool(playing))

    def _check_git(self):
        for repo in list(self.cfg.get("git_repos", [])):
            last = capture.last_git_commit(repo)
            if not last:
                continue
            mtime, msg = last
            if mtime > self._git_seen.get(repo, mtime) and msg:
                self.event("celebrate", None)
                self._set_mood("happy", force=True)
                self.say(f"🎉 Commit! “{msg[:60]}” Ship it!", 7, "milestone")
            self._git_seen[repo] = mtime

    def _update_mood(self, now, app, title, url, interval):
        cat = rule_category(app, title, url, self.cfg["distracting_keywords"], self.cfg.get("focus_keywords", []))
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
            limit = self.cfg.get("doomscroll_min", 15)
            if limit and mins >= limit and not self.blocking and now >= self.block_snooze_until:
                self.blocking = True
                self._set_mood("pout", force=True)
                self.event("block_start", capture.front_window_bounds())
                self.say(f"{int(mins)} minutes on {app or 'this'}... I'm sitting here until you get back to work 😤 "
                         "(click me for 5 more minutes)", 12, "nag")
                return
            if mins >= 10 and int(mins // 10) > self._distract_nag and not self.blocking:
                self._distract_nag = int(mins // 10)
                self.say(f"Psst... {int(mins)} min on {app or 'that'} 👀", 7, "nag")
            self._set_mood("pout" if mins >= 5 else "neutral")
            return
        self._distract_since, self._distract_nag = None, 0
        if self.blocking:
            self.blocking = False
            self.event("block_end", None)
            self.say("Yay, you're back! 🎉 Let's go.", 5, "welcome")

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
        from .memory import Memory
        self.memory = Memory(db, brain, cfg)
        self._boot_ts = time.time()

    def run(self):
        try:
            self.db.migrate_encryption()      # one-time: encrypt history from older versions
        except Exception as e:
            print("[mochi] encryption migration error:", e)
        while not self.stop_flag.is_set():
            try:
                self.check_ai()
                self.check_reminders()
                self.check_deadlines()
                self.maybe_summarize()
                self.memory.index_pending()
                if self.ai_ok:
                    self.memory.reindex_missing_vectors(50)
                self.maybe_daily_report()
                self.maybe_prune()
            except Exception as e:
                print("[mochi] scheduler error:", e)
            self.stop_flag.wait(20)

    def check_ai(self):
        # every 20s until the local AI is up (it may still be starting), then every 5 min
        if time.time() - self._last_check_ai > (300 if self.ai_ok else 20):
            self._last_check_ai = time.time()
            was = self.ai_ok
            self.ai_ok = self.brain.available()
            if self.ai_ok and not was and self._last_check_ai > self._boot_ts + 25:
                self.say("My AI brain just woke up 🧠✨ Chat and smart summaries are on!", 6, "info")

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

    def check_deadlines(self):
        now = time.time()
        for d in self.db.open_deadlines(20):
            left = d["due_ts"] - now
            if left <= 0:
                continue
            for bit, hours, msg in ((4, 1, "1 hour left"), (2, 3, "3 hours left"), (1, 24, "Due in 24 hours")):
                if left <= hours * 3600 and not d["warned"] & bit:
                    flags = d["warned"] | bit | (2 if bit == 4 else 0) | (1 if bit in (2, 4) else 0)
                    self.db.set_deadline_warned(d["id"], flags)
                    self.mood("alert")
                    self.say(f"⏳ {msg} for {d['title']}! You've got this 💪", 12, "reminder")
                    notify("Mochi deadline", f"{msg}: {d['title']}")
                    break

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
        active = self.db.q("SELECT COALESCE(SUM(dur),0) AS n FROM samples WHERE ts>=? AND ts<? AND idle=0",
                           (s, e))[0]["n"]
        if active < 30 * 60:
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
