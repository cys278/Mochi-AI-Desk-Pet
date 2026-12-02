"""Mochi the desk pet: a little squishy dumpling that lives on top of your windows.

Click it for a quick update. Right-click (or Ctrl-click) for the menu.
Drag it to move it. Rub the mouse over it to pet it.
It grows (sprout -> leaves -> flower) as you focus.
"""
from __future__ import annotations

import math
import random
import subprocess
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from . import config, progress, report, sounds, timeparse
from .config import APP_DIR, REPORTS_DIR

W, H = 280, 300
BODY = QColor("#FFE1EA")
BODY_EDGE = QColor("#E9A9BC")
INK = QColor("#4A3B40")
BLUSH = QColor(255, 140, 160, 110)
PETAL_COLORS = ["#FF9EB5", "#FFB86B", "#B79CFF", "#7FD1FF", "#FFD84D", "#FF7A7A"]

PET_LINES = ["Hehe, that tickles! 💕", "Purrr... I mean, squish 🍡", "More pets please! 🥰",
             "You're my favorite human 💖", "*happy dumpling noises*"]
CLICK_GREETINGS = ["Here's your day so far!", "Reporting in! 🫡", "Ooh, a check-in!", "Hi hi! 👋"]


def _i(flag) -> int:
    """Qt enum -> int (works on every PySide6 version)."""
    return int(getattr(flag, "value", flag))


WRAP = _i(Qt.TextWordWrap)
WRAP_CENTER = WRAP | _i(Qt.AlignCenter)


class Bridge(QObject):
    """Lets background threads talk to the UI safely."""
    mood = Signal(str)
    say = Signal(str, int, str)      # text, seconds, kind
    report_ready = Signal(str)
    answer = Signal(str, str)        # question, answer


class Pet(QWidget):
    def __init__(self, cfg, db, brain, watcher, scheduler, bridge: Bridge):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.cfg, self.db, self.brain = cfg, db, brain
        self.watcher, self.scheduler = watcher, scheduler
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)  # stay visible when other apps are active
        self.setMouseTracking(True)
        self.setFixedSize(W, H)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - W - 20, screen.bottom() - H)

        self.state = "neutral"
        self.prev_state = "neutral"
        self.t = 0.0
        self.blink_until = 0.0
        self.next_blink = time.time() + 3
        self.hop_until = 0.0
        self.hop_len = 0.6
        self.bubble = ""
        self.bubble_until = 0.0
        self.pending_report = None
        self.hearts = []           # [(x, y, born)]
        self._pet_rub = 0.0
        self._pet_last = None
        self._pet_cooldown = 0.0
        self._drag_from = None
        self._dragged = False
        self._body_rect = QRectF()

        bridge.mood.connect(self.set_mood)
        bridge.say.connect(self.speak)
        bridge.report_ready.connect(self.report_ready)
        bridge.answer.connect(self.show_answer)
        self.bridge = bridge

        self.menu = self._build_menu()
        self.tray = QSystemTrayIcon(QIcon(self._icon_pixmap()), self)
        self.tray.setToolTip("Mochi")
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

    # ---------------------------------------------------------------- state
    def set_mood(self, mood: str):
        if mood == "alert":
            self.prev_state = self.state if self.state != "alert" else self.prev_state
            self.hop(0.6)
            QTimer.singleShot(12000, lambda: self.set_mood(self.prev_state) if self.state == "alert" else None)
        self.state = mood
        self.update()

    def hop(self, length=0.6):
        self.hop_len = length
        self.hop_until = time.time() + length

    def speak(self, text: str, seconds: int = 5, kind: str = "info"):
        self.bubble = text
        self.bubble_until = time.time() + seconds
        self.hop(0.8 if kind in ("levelup", "milestone") else 0.5)
        if kind == "levelup":
            self._burst_hearts(8)
        sounds.play(kind, self.cfg)
        if kind in sounds.VOICE_KINDS:
            sounds.say(text, self.cfg)
        self.update()

    def report_ready(self, path: str):
        self.pending_report = path
        self.set_mood("happy")
        self.speak("Your daily report is ready! Click me to open it 📊", 30, "milestone")

    def _tick(self):
        now = time.time()
        self.t += 0.033
        if now >= self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + random.uniform(2.5, 6)
        if self.bubble and now > self.bubble_until:
            self.bubble = ""
        self.hearts = [h for h in self.hearts if now - h[2] < 1.4]
        self._pet_rub = max(0.0, self._pet_rub - 4)  # rubbing "cools off"
        self.update()

    # --------------------------------------------------------------- drawing
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now = time.time()
        s = self.state

        speed = {"sleep": 0.8, "sleepy": 1.2, "happy": 3.2, "alert": 5}.get(s, 2.0)
        amp = {"sleep": 1.5, "sleepy": 2, "happy": 4, "alert": 3}.get(s, 2.5)
        wobble = math.sin(self.t * speed)
        hop = 0.0
        if now < self.hop_until:
            hop = -20 * math.sin((1 - (self.hop_until - now) / self.hop_len) * math.pi)
        cx, base = W / 2, H - 22 + hop
        bw, bh = 120 + wobble * amp, 92 - wobble * amp  # squish
        top = base - bh
        self._body_rect = QRectF(cx - bw / 2, top, bw, bh)

        # shadow
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QPointF(cx, H - 16), bw * 0.42 + hop * 0.3, 7)

        # body: a soft dumpling (flat bottom, round top)
        path = QPainterPath()
        path.moveTo(cx - bw / 2, base - 14)
        path.cubicTo(cx - bw / 2 - 4, top + 10, cx - bw / 3, top, cx, top)
        path.cubicTo(cx + bw / 3, top, cx + bw / 2 + 4, top + 10, cx + bw / 2, base - 14)
        path.quadTo(cx + bw / 2, base, cx + bw / 2 - 16, base)
        path.lineTo(cx - bw / 2 + 16, base)
        path.quadTo(cx - bw / 2, base, cx - bw / 2, base - 14)
        body = QColor("#FFD3CC") if s == "pout" else QColor("#ECE4F7") if s in ("sleep", "sleepy") else BODY
        p.setBrush(body)
        p.setPen(QPen(BODY_EDGE, 2.5))
        p.drawPath(path)

        self._draw_plant(p, cx, top, speed)
        self._draw_face(p, cx, base, bh, wobble, now)

        # extras
        if s == "sleep":
            for i in range(3):
                phase = (self.t * 0.6 + i / 3) % 1
                f = QFont()
                f.setPointSize(int(10 + phase * 8))
                f.setBold(True)
                p.setFont(f)
                c = QColor(INK)
                c.setAlphaF(1 - phase)
                p.setPen(c)
                p.drawText(QPointF(cx + bw / 2 - 6 + phase * 20, top + 8 - phase * 40), "z")
        elif s == "alert":
            f = QFont()
            f.setPointSize(26)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#E5484D"))
            p.drawText(QPointF(cx + bw / 2 - 2, top + 10), "!")
        elif s == "happy" and int(self.t * 2) % 2 == 0:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FFC93C"))
            for dx, dy, r in ((-bw / 2 - 6, top + 18, 4), (bw / 2 + 4, top + 4, 3)):
                self._star(p, cx + dx, dy, r)

        self._draw_hearts(p, now)
        self._draw_session_badge(p, cx, bw, base)
        if self.bubble:
            self._draw_bubble(p, top)
        p.end()

    def _draw_plant(self, p, cx, top, speed):
        """Grows with Mochi's level: sprout -> more leaves -> bud -> flower."""
        lvl = self.watcher.level
        stem_h = 10 + min(lvl, 5) * 3
        sway = math.sin(self.t * speed * 0.7) * 3
        tip = QPointF(cx + 2 + sway, top - stem_h)
        p.setPen(QPen(QColor("#6FA86A"), 3, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        stem = QPainterPath(QPointF(cx, top + 2))
        stem.quadTo(QPointF(cx - 2, top - stem_h / 2), tip)
        p.drawPath(stem)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#8CC97F"))
        leaves = min(lvl, 3)
        for i in range(leaves):
            side = 1 if i % 2 == 0 else -1
            y = top - stem_h * (0.85 - i * 0.3)
            p.save()
            p.translate(cx + sway * (1 - i * 0.3), y)
            p.rotate((-30 if side > 0 else 210) + sway * 2)
            p.drawEllipse(QRectF(0, -5, 16, 9))
            p.restore()
        if lvl >= 4:
            petal = QColor(PETAL_COLORS[(lvl - 4) % len(PETAL_COLORS)])
            n, r = (5, 7) if lvl >= 5 else (3, 4)
            p.setBrush(petal)
            for i in range(n):
                a = i * 2 * math.pi / n + self.t * 0.3
                p.drawEllipse(QPointF(tip.x() + r * math.cos(a), tip.y() + r * math.sin(a)), r * 0.8, r * 0.8)
            p.setBrush(QColor("#FFE27A"))
            p.drawEllipse(tip, 3.5, 3.5)
        if lvl >= 7 and int(self.t * 3) % 3 == 0:
            p.setBrush(QColor("#FFC93C"))
            self._star(p, tip.x() + 14, tip.y() - 8, 2.5)

    def _draw_face(self, p, cx, base, bh, wobble, now):
        s = self.state
        ey = base - bh * 0.52
        ex = 22
        blinking = now < self.blink_until
        # eyes follow your mouse pointer
        cur = self.mapFromGlobal(QCursor.pos())
        dx, dy = cur.x() - cx, cur.y() - ey
        dist = math.hypot(dx, dy) or 1
        look = min(3.0, dist / 40)
        ox, oy = dx / dist * look, dy / dist * look

        p.setPen(QPen(INK, 3, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(INK)
        for side in (-1, 1):
            x = cx + side * ex
            if s == "sleep" or (blinking and s != "alert"):
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(x - 7, ey - 4, 14, 10), 200 * 16, 140 * 16)
                p.setBrush(INK)
            elif s == "happy":
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(x - 7, ey - 3, 14, 12), 20 * 16, 140 * 16)  # ^ ^
                p.setBrush(INK)
            elif s == "sleepy":
                p.drawLine(QPointF(x - 7, ey + 1), QPointF(x + 7, ey + 1))
            elif s == "pout":
                p.drawEllipse(QPointF(x + ox * 0.6, ey + 1 + oy * 0.6), 4, 4)
                p.drawLine(QPointF(x - 7, ey - 7 + side * -2), QPointF(x + 7, ey - 7 + side * 2))  # brows
            else:
                r = 6.5 if s == "alert" else 5
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(x + ox, ey + oy), r, r + 1)
                p.setBrush(QColor("white"))
                p.drawEllipse(QPointF(x + ox + 1.8, ey + oy - 2), 1.8, 1.8)
                p.setBrush(INK)
                p.setPen(QPen(INK, 3, Qt.SolidLine, Qt.RoundCap))

        p.setPen(Qt.NoPen)
        p.setBrush(BLUSH if s != "pout" else QColor(255, 110, 110, 140))
        for side in (-1, 1):
            p.drawEllipse(QPointF(cx + side * 38, ey + 13), 9, 5)

        p.setPen(QPen(INK, 2.5, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        my = ey + 12
        if s == "happy":
            p.setBrush(QColor("#E66C7F"))
            p.drawChord(QRectF(cx - 9, my - 6, 18, 14), 180 * 16, 180 * 16)
        elif s == "pout":
            p.drawArc(QRectF(cx - 6, my + 2, 12, 8), 20 * 16, 140 * 16)
        elif s in ("sleep", "sleepy"):
            p.drawEllipse(QPointF(cx, my + 2), 2.5, 2.5 + (wobble + 1))
        elif s == "alert":
            p.drawEllipse(QPointF(cx, my + 2), 4, 5)
        else:
            p.drawArc(QRectF(cx - 6, my - 4, 12, 8), 200 * 16, 140 * 16)

    def _draw_hearts(self, p, now):
        p.setPen(Qt.NoPen)
        for x, y, born in self.hearts:
            age = max(0.0, (now - born) / 1.4)
            c = QColor("#FF6F91")
            c.setAlphaF(max(0.0, min(1.0, 1 - age)))
            p.setBrush(c)
            hx, hy, r = x + math.sin(age * 6) * 5, y - age * 60, 5
            heart = QPainterPath()
            heart.moveTo(hx, hy + r)
            heart.cubicTo(hx - r * 2, hy - r * 0.5, hx - r * 0.8, hy - r * 2, hx, hy - r * 0.7)
            heart.cubicTo(hx + r * 0.8, hy - r * 2, hx + r * 2, hy - r * 0.5, hx, hy + r)
            p.drawPath(heart)

    def _burst_hearts(self, n=5):
        r = self._body_rect
        now = time.time()
        for _ in range(n):
            self.hearts.append((random.uniform(r.left() + 10, r.right() - 10), r.top() + 10,
                                now + random.uniform(0, 0.4)))

    def _draw_session_badge(self, p, cx, bw, base):
        end = self.watcher.session_end
        if not end:
            return
        left = max(0, int(end - time.time()))
        text = f"🍅 {left // 60:02d}:{left % 60:02d}"
        f = QFont()
        f.setPointSize(11)
        f.setBold(True)
        p.setFont(f)
        rect = QRectF(cx - bw / 2 - 68, base - 46, 64, 22)
        p.setPen(QPen(QColor("#E9A9BC"), 1.2))
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(rect, 11, 11)
        # progress line under the time
        total = max(1, self.watcher.session_len * 60)
        done = 1 - left / total
        p.setPen(QPen(QColor("#FF6F91"), 2.5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(rect.left() + 8, rect.bottom() + 4),
                   QPointF(rect.left() + 8 + (rect.width() - 16) * done, rect.bottom() + 4))
        p.setPen(INK)
        p.drawText(rect, _i(Qt.AlignCenter), text)

    def _star(self, p, x, y, r):
        path = QPainterPath()
        for i in range(8):
            rr = r * 2.2 if i % 2 == 0 else r * 0.7
            a = i * math.pi / 4
            pt = QPointF(x + rr * math.cos(a), y + rr * math.sin(a))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)

    def _draw_bubble(self, p, pet_top):
        f = QFont()
        f.setPointSize(12)
        p.setFont(f)
        rect = p.fontMetrics().boundingRect(0, 0, W - 40, 400, WRAP, self.bubble)
        bw, bh = rect.width() + 24, rect.height() + 16
        x = (W - bw) / 2
        y = max(2, pet_top - bh - 34)
        p.setPen(QPen(QColor("#D9CFC7"), 1.5))
        p.setBrush(QColor(255, 255, 255, 245))
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, bw, bh), 12, 12)
        tail = QPainterPath()
        tail.moveTo(W / 2 - 16, y + bh - 1)
        tail.lineTo(W / 2 - 10, y + bh + 12)
        tail.lineTo(W / 2, y + bh - 1)
        p.drawPath(path.united(tail))
        p.setPen(INK)
        p.drawText(QRectF(x + 12, y + 8, bw - 24, bh - 16), WRAP_CENTER, self.bubble)

    def _icon_pixmap(self) -> QPixmap:
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(BODY)
        p.setPen(QPen(BODY_EDGE, 3))
        p.drawRoundedRect(QRectF(6, 14, 52, 42), 20, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawEllipse(QPointF(23, 34), 4, 4)
        p.drawEllipse(QPointF(41, 34), 4, 4)
        p.end()
        return pm

    # ----------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        plain = not (e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier))
        if e.button() == Qt.LeftButton and plain:
            self._drag_from = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._dragged = False
        else:
            self._refresh_menu_header()
            self.menu.popup(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag_from is not None and e.buttons() & Qt.LeftButton:
            self._dragged = True
            self.move(e.globalPosition().toPoint() - self._drag_from)
            return
        # petting: rub the pointer back and forth over Mochi
        pos = e.position()
        if self._body_rect.contains(pos):
            if self._pet_last is not None:
                self._pet_rub += abs(pos.x() - self._pet_last.x()) + abs(pos.y() - self._pet_last.y())
            self._pet_last = pos
            if self._pet_rub > 350 and time.time() > self._pet_cooldown:
                self._pet_rub = 0
                self._pet_cooldown = time.time() + 4
                self._burst_hearts(5)
                if self.state not in ("sleep",):
                    self.set_mood("happy")
                self.speak(random.choice(PET_LINES), 3, "pet")
        else:
            self._pet_last = None

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag_from is not None and not self._dragged:
            self.on_click()
        self._drag_from = None

    def mouseDoubleClickEvent(self, e):
        self.hop(0.9)
        self._burst_hearts(3)
        self.speak("Wheee! 🎈", 2, "click")

    def on_click(self):
        if self.pending_report:
            subprocess.run(["open", self.pending_report])
            self.pending_report = None
            self.bubble = ""
            return
        self.hop(0.6)
        self.today_so_far()

    # ------------------------------------------------------------------ menu
    def _build_menu(self) -> QMenu:
        m = QMenu()
        self.header = m.addAction("Mochi")
        self.header.setEnabled(False)
        m.addSeparator()
        m.addAction("Today so far", self.today_so_far)
        m.addAction("Ask Mochi…", self.ask_mochi)
        m.addSeparator()
        focus = m.addMenu("🍅 Focus session")
        for mins in (25, 50, 90):
            focus.addAction(f"Start {mins} minutes", lambda _=False, n=mins: self.watcher.start_session(n))
        focus.addAction("Stop session", self.watcher.stop_session)
        m.addAction("Add reminder…", self.add_reminder)
        self.rem_menu = m.addMenu("Upcoming reminders")
        self.rem_menu.aboutToShow.connect(self._fill_reminders)
        m.addSeparator()
        m.addAction("Write today's report now", self.report_now)
        m.addAction("Open reports folder", self.open_reports)
        m.addSeparator()
        self.sound_action = QAction("Sound effects", m)
        self.sound_action.setCheckable(True)
        self.sound_action.setChecked(self.cfg.get("sound", True))
        self.sound_action.toggled.connect(lambda on: self._set_cfg("sound", on))
        m.addAction(self.sound_action)
        self.voice_action = QAction("Talk out loud", m)
        self.voice_action.setCheckable(True)
        self.voice_action.setChecked(self.cfg.get("voice", True))
        self.voice_action.toggled.connect(lambda on: self._set_cfg("voice", on))
        m.addAction(self.voice_action)
        self.pause_action = QAction("Pause watching (nap time)", m)
        self.pause_action.triggered.connect(self.toggle_pause)
        m.addAction(self.pause_action)
        m.addAction("Show / hide Mochi", lambda: self.setVisible(not self.isVisible()))
        m.addAction("Delete all my data…", self.delete_all)
        m.addSeparator()
        m.addAction("Quit Mochi", QApplication.quit)
        m.aboutToShow.connect(self._refresh_menu_header)
        return m

    def _refresh_menu_header(self):
        lvl, name, into, need = progress.progress(self.watcher.xp_min)
        xp = f"{into}/{need} XP" if need else "max level!"
        self.header.setText(f"🍡 Mochi · Lv {lvl} {name} · {xp}")

    def _set_cfg(self, key, value):
        self.cfg[key] = value
        config.save(self.cfg)
        if value:
            self.speak("Sound on! 🔔" if key == "sound" else "Hi! I can talk now 🗣️", 3,
                       "click" if key == "sound" else "welcome")

    def _fill_reminders(self):
        self.rem_menu.clear()
        rows = self.db.upcoming_reminders(15)
        if not rows:
            a = self.rem_menu.addAction("Nothing planned. Add one!")
            a.setEnabled(False)
            return
        for r in rows:
            when = datetime.fromtimestamp(r["due_ts"]).strftime("%a %d %b · %H:%M")
            a = self.rem_menu.addAction(f"✓ Mark done:  {when}  —  {r['text']}")
            a.triggered.connect(lambda _=False, rid=r["id"], txt=r["text"]: self._done(rid, txt))

    def _done(self, rid, text):
        self.db.mark_reminder(rid, "done")
        self.set_mood("happy")
        self._burst_hearts(4)
        self.speak(f"Yay! '{text}' done ✅", 5, "done")

    def today_so_far(self):
        st = report.compute_stats(self.db, self.cfg, datetime.now())
        if st["active"] < 60:
            self.speak(random.choice(["Hi! I'm Mochi 🍡 I just started watching. Go do great things!",
                                      "Nothing to report yet. Let's get going!"]), 6, "today")
            return
        lines = [random.choice(CLICK_GREETINGS),
                 f"🎯 Focused {report.fmt_dur(st['focus'])} of {report.fmt_dur(st['active'])}"]
        if st["distraction"] >= 60:
            lines.append(f"📺 Distracted {report.fmt_dur(st['distraction'])}")
        if st["best_streak"] >= 300:
            lines.append(f"🔥 Best streak {report.fmt_dur(st['best_streak'])}")
        act = self.db.latest_activity()
        if act and time.time() - act["end_ts"] < 3600:
            lines.append(f"📝 Lately: {act['summary']}")
        nxt = self.db.upcoming_reminders(1)
        if nxt and nxt[0]["due_ts"] > time.time():
            lines.append(f"📌 Next: {nxt[0]['text']} at {datetime.fromtimestamp(nxt[0]['due_ts']):%H:%M}")
        lvl, name, into, need = progress.progress(self.watcher.xp_min)
        lines.append(f"🌱 Lv {lvl} {name}" + (f" · {need - into} XP to next level" if need else ""))
        if st["focus"] < st["distraction"]:
            self.set_mood("pout")
        self.speak("\n".join(lines), 12, "today")

    def ask_mochi(self):
        self.activate()
        if not self.scheduler.ai_ok:
            self.speak("My AI brain isn't running 😵 Open the Ollama app and try again in a minute.", 7, "nag")
            return
        q, ok = QInputDialog.getText(None, "Ask Mochi",
                                     "Ask about your day, e.g.\n"
                                     "“What did I work on this morning?”\n"
                                     "“When was I most focused?”  “What should I do next?”")
        if not ok or not q.strip():
            return
        self.speak("Hmm, let me think… 🤔", 30, "info")

        def work():
            now = datetime.now()
            today = report.stats_as_text(report.compute_stats(self.db, self.cfg, now))
            reminders = "\n".join(
                f"- {r['text']} at {datetime.fromtimestamp(r['due_ts']):%a %H:%M}"
                for r in self.db.upcoming_reminders(10)) or "none"
            prompt = f"""You are Mochi, a cute, friendly desk pet who watches your human work.
Current time: {now:%A %H:%M}.
What you saw today:
{today}

Upcoming reminders:
{reminders}

Your human asks: "{q.strip()}"
Answer in under 70 words, warmly, using only the data above. If the data doesn't say, admit it."""
            try:
                ans = self.brain.generate(prompt, timeout=120)
            except Exception:
                ans = ""
            self.bridge.answer.emit(q.strip(), ans or "Oops, my brain got tangled. Try asking again?")
        threading.Thread(target=work, daemon=True).start()

    def show_answer(self, question, answer):
        if len(answer) <= 220:
            self.speak(answer, 15, "answer")
        else:
            self.speak("Here's what I think! 💭", 4, "answer")
            sounds.say(answer, self.cfg)
            self.activate()
            QMessageBox.information(None, "Mochi says", f"“{question}”\n\n{answer}")

    def add_reminder(self):
        self.activate()
        text, ok = QInputDialog.getText(None, "Mochi · new reminder",
                                        "What should I remind you about, and when?\n"
                                        "e.g. “Submit report Friday 3pm”, “call mom in 20 minutes”")
        if not ok or not text.strip():
            return
        parsed = timeparse.parse(text.strip())
        if parsed:
            self._save_reminder(*parsed)
        elif self.scheduler.ai_ok:
            self.speak("Thinking… 🤔", 10, "info")

            def work():
                res = self.brain.parse_reminder(text.strip(), datetime.now())
                if res:
                    self._save_reminder(*res)
                else:
                    self.bridge.say.emit("Hmm, I couldn't find a time. Try “tomorrow at 3pm”.", 7, "nag")
            threading.Thread(target=work, daemon=True).start()
        else:
            self.speak("I couldn't find a time in that. Try “tomorrow at 3pm” or “in 30 minutes”.", 7, "nag")

    def _save_reminder(self, task, due: datetime):
        if due.timestamp() < time.time() - 60:
            self.bridge.say.emit("That time is already in the past 🤔", 6, "nag")
            return
        self.db.add_reminder(task, due.timestamp())
        self.bridge.say.emit(f"Got it! “{task}” · {due:%a %d %b, %H:%M} 📌", 7, "done")

    def report_now(self):
        self.speak("Writing today's report… ✍️ (the AI can take a minute)", 8, "info")

        def work():
            try:
                self.scheduler.make_report()
            except Exception as e:
                self.bridge.say.emit(f"Oops, report failed: {e}", 8, "nag")
        threading.Thread(target=work, daemon=True).start()

    def open_reports(self):
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(REPORTS_DIR)])

    def toggle_pause(self):
        if self.watcher.paused.is_set():
            self.watcher.paused.clear()
            self.pause_action.setText("Pause watching (nap time)")
            self.set_mood("neutral")
            self.speak("I'm awake! Watching again 👀", 4, "welcome")
        else:
            self.watcher.session_end = None
            self.watcher.paused.set()
            self.pause_action.setText("Wake Mochi up (resume watching)")
            self.set_mood("sleep")
            self.speak("Napping. I won't look at anything until you wake me 😴", 5, "info")

    def delete_all(self):
        self.activate()
        ans = QMessageBox.question(None, "Delete all data?",
                                   "This permanently deletes everything Mochi has recorded "
                                   f"(activity history, reminders and XP in {APP_DIR}).\n\n"
                                   "Your saved reports in Documents are kept.")
        if ans == QMessageBox.Yes:
            self.db.wipe_everything()
            self.watcher.xp_min, self.watcher.level = 0.0, 1
            self.speak("Poof! All my memories are gone. Fresh start 🌱", 6, "info")

    # ------------------------------------------------------------ macOS bits
    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._mac_window_setup)

    def _mac_window_setup(self):
        """No window shadow (that was the dark box), float above apps, follow you across Spaces."""
        try:
            import ctypes
            import objc
            ptr = int(self.winId())
            try:
                view = objc.objc_object(c_void_p=ctypes.c_void_p(ptr))
            except TypeError:
                view = objc.objc_object(c_void_p=ptr)
            win = view.window()
            win.setHasShadow_(False)
            win.setCollectionBehavior_(1 | 256)  # all Spaces + over full-screen apps
            win.setLevel_(3)                      # floating
        except Exception as ex:
            print("[mochi] window setup skipped:", ex)

    def activate(self):
        try:
            from AppKit import NSApp
            NSApp.activateIgnoringOtherApps_(True)
        except Exception:
            pass
