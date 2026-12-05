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
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QObject, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from . import card, config, insights, pages, progress, report, skins, sounds
from .chat import ChatPanel
from .config import APP_DIR, CONFIG_PATH, REPORTS_DIR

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
    event = Signal(str, object)      # name, payload (dance, celebrate, block_start, block_end, briefing)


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
        self.confetti = []         # [x, y, vx, vy, color, born]
        self.dancing = False
        self.walking = False
        self.zoom = 1.0
        self._blocking = False
        self._home = None
        self._dl = None            # nearest open deadline (cached)
        self._dl_checked = 0.0
        self.outfit = ""           # santa / witch / party / nightcap
        self.morning = self.night = False
        self._outfit_checked = 0.0
        self._pet_rub = 0.0
        self._pet_last = None
        self._pet_cooldown = 0.0
        self._drag_from = None
        self._dragged = False
        self._body_rect = QRectF()

        bridge.mood.connect(self.set_mood)
        bridge.say.connect(self.speak)
        bridge.report_ready.connect(self.report_ready)
        bridge.event.connect(self.on_event)
        self.bridge = bridge

        self.menu = self._build_menu()
        self.tray = QSystemTrayIcon(QIcon(self._icon_pixmap()), self)
        self.tray.setToolTip("Mochi")
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)
        self.chat = ChatPanel(self)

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

    # ------------------------------------------------------- events from watcher
    def on_event(self, name: str, payload):
        if name == "dance":
            self.dancing = bool(payload)
            if self.dancing:
                self.speak(random.choice(["Ooh, I love this song! 🎶", "Dance break! 💃", "*bops along* 🎵"]), 3, "info")
        elif name == "celebrate":
            self.celebrate()
        elif name == "block_start":
            self.start_block(payload)
        elif name == "block_end":
            self.end_block()
        elif name == "briefing":
            self.speak(payload, 14, "welcome")
            self.chat.add_msg("mochi", "☀️ " + payload)

    # ------------------------------------------------- walking / doomscroll block
    def walk_to(self, target: QPoint, done=None):
        dist = math.hypot(target.x() - self.x(), target.y() - self.y())
        self.walking = True
        self._walk = QPropertyAnimation(self, b"pos")
        self._walk.setDuration(int(min(2600, max(500, dist * 2.2))))
        self._walk.setEasingCurve(QEasingCurve.InOutSine)
        self._walk.setStartValue(self.pos())
        self._walk.setEndValue(target)

        def finished():
            self.walking = False
            if done:
                done()
        self._walk.finished.connect(finished)
        self._walk.start()

    def set_zoom(self, k: float):
        """Grow/shrink around the bottom-center so Mochi stays planted where it sits."""
        g = self.geometry()
        bx, by = g.x() + g.width() / 2, g.y() + g.height()
        self.zoom = k
        self.setFixedSize(int(W * k), int(H * k))
        self.move(int(bx - W * k / 2), int(by - H * k))

    def start_block(self, rect):
        if self._blocking:
            return
        self._blocking = True
        self._home = self.pos()
        if rect:
            x, y, w, h = rect
            cx, cy = x + w / 2, y + h / 2
        else:
            c = QApplication.primaryScreen().availableGeometry().center()
            cx, cy = c.x(), c.y()
        k = 1.8
        bottom = cy + H * k / 2 - 30          # where Mochi's feet end up once big
        target = QPoint(int(cx - W / 2), int(bottom - H))
        self.set_mood("pout")
        self.walk_to(target, lambda: self.set_zoom(k) if self._blocking else None)

    def end_block(self):
        if not self._blocking:
            return
        self._blocking = False
        self.set_zoom(1.0)
        if self._home is not None:
            self.walk_to(self._home)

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
        for c in self.confetti:
            c[0] += c[2] * 0.033
            c[1] += c[3] * 0.033
            c[3] += 260 * 0.033  # gravity
        self.confetti = [c for c in self.confetti if now - c[5] < 2.2]
        if now - self._dl_checked > 30:
            self._dl_checked = now
            rows = self.db.open_deadlines(1)
            self._dl = rows[0] if rows else None
        if now - self._outfit_checked > 60:
            self._outfit_checked = now
            self._update_outfit()
        self._check_petting(now)
        self.update()

    def _update_outfit(self):
        d = datetime.now()
        bday = self.cfg.get("birthday", "")
        if bday and d.strftime("%m-%d") == bday or d.strftime("%m-%d") in ("01-01", "12-31"):
            self.outfit = "party"
        elif d.month == 12:
            self.outfit = "santa"
        elif d.month == 10 and d.day >= 15:
            self.outfit = "witch"
        elif d.hour >= 22 or d.hour < 5:
            self.outfit = "nightcap"
        else:
            self.outfit = ""
        self.morning = 6 <= d.hour < 10
        self.night = d.hour >= 23 or d.hour < 5

    @property
    def nervous(self) -> bool:
        return bool(self._dl) and 0 < self._dl["due_ts"] - time.time() < 86400

    def _check_petting(self, now):
        """Petting = moving the pointer back and forth over Mochi, no click needed.
        We poll the cursor ourselves because macOS doesn't send hover events to
        background apps, and Mochi is almost always in the background."""
        self._pet_rub = max(0.0, self._pet_rub - 4)  # rubbing "cools off"
        if not self.isVisible() or self._drag_from is not None:
            self._pet_last = None
            return
        pos = QPointF(self.mapFromGlobal(QCursor.pos())) / self.zoom
        if not self._body_rect.contains(pos):
            self._pet_last = None
            return
        if self._pet_last is not None:
            self._pet_rub += abs(pos.x() - self._pet_last.x()) + abs(pos.y() - self._pet_last.y())
        self._pet_last = pos
        if self._pet_rub > 350 and now > self._pet_cooldown:
            self._pet_rub = 0
            self._pet_cooldown = now + 3
            self._burst_hearts(6)
            if self.state != "sleep":
                self.set_mood("happy")
            self.speak(random.choice(skins.get(self.skin)["pet_lines"]), 3, "pet")

    # --------------------------------------------------------------- drawing
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.zoom, self.zoom)
        now = time.time()
        s = self.state

        speed = {"sleep": 0.8, "sleepy": 1.2, "happy": 3.2, "alert": 5}.get(s, 2.0)
        amp = {"sleep": 1.5, "sleepy": 2, "happy": 4, "alert": 3}.get(s, 2.5)
        wobble = math.sin(self.t * speed)
        hop = 0.0
        if now < self.hop_until:
            hop = -20 * math.sin((1 - (self.hop_until - now) / self.hop_len) * math.pi)
        elif self.walking:
            hop = -abs(math.sin(self.t * 11)) * 14
        elif self.dancing and s not in ("sleep", "sleepy"):
            hop = -abs(math.sin(self.t * 5.5)) * 7
        sway = math.sin(self.t * 2.75) * 9 if self.dancing and s not in ("sleep", "sleepy") else 0
        cx, base = W / 2 + sway, H - 22 + hop
        bw, bh = 120 + wobble * amp, 92 - wobble * amp  # squish
        top = base - bh
        self._body_rect = QRectF(cx - bw / 2, top, bw, bh)

        # shadow
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QPointF(cx, H - 16), bw * 0.42 + hop * 0.3, 7)

        sk = self.skin
        look = skins.get(sk)
        mood_speed = {"happy": 14, "alert": 10, "neutral": 4}.get(s, 1.5)
        if sk in ("cat", "dog"):
            self._draw_tail(p, sk, cx, base, bw, s, mood_speed)
        if sk == "cat":
            self._draw_cat_ears(p, cx, top, bw, look)

        # body: a soft dumpling (flat bottom, round top) — every character shares this shape
        path = QPainterPath()
        path.moveTo(cx - bw / 2, base - 14)
        path.cubicTo(cx - bw / 2 - 4, top + 10, cx - bw / 3, top, cx, top)
        path.cubicTo(cx + bw / 3, top, cx + bw / 2 + 4, top + 10, cx + bw / 2, base - 14)
        path.quadTo(cx + bw / 2, base, cx + bw / 2 - 16, base)
        path.lineTo(cx - bw / 2 + 16, base)
        path.quadTo(cx - bw / 2, base, cx - bw / 2, base - 14)
        body = look["pout"] if s == "pout" else look["sleepy"] if s in ("sleep", "sleepy") else look["body"]
        p.setBrush(QColor(body))
        p.setPen(QPen(QColor(look["edge"]), 2.5))
        p.drawPath(path)
        if sk == "cat":
            self._draw_cat_stripes(p, cx, top, look)
        elif sk == "dog":
            self._draw_dog_ears(p, cx, top, bw, s)

        self._draw_plant(p, cx, top, speed)
        if sk == "dog":
            self._draw_muzzle(p, cx, base - bh * 0.52 + 12)
        self._draw_face(p, cx, base, bh, wobble, now)
        if sk in ("cat", "dog"):
            self._draw_nose(p, sk, cx, base - bh * 0.52 + 12, s)
        self._draw_outfit(p, cx, top, bw, base)
        if self.nervous and s not in ("sleep",):
            self._draw_sweat(p, cx + bw / 2 - 14, top + 22)
        if self.dancing and s not in ("sleep", "sleepy"):
            self._draw_notes(p, cx, top, bw)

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
        self._draw_confetti(p)
        self._draw_session_badge(p, W / 2, 120, H - 22)
        self._draw_deadline_badge(p, W / 2, 120, H - 22)
        if self.bubble:
            self._draw_bubble(p, top)
        p.end()

    # ---------------------------------------------------------- characters
    def _draw_tail(self, p, sk, cx, base, bw, s, wag_speed):
        x0, y0 = cx + bw / 2 - 8, base - 20
        if sk == "cat":   # long curly tail, lazy sway
            sw = math.sin(self.t * (wag_speed * 0.35)) * 10
            path = QPainterPath(QPointF(x0, y0))
            path.cubicTo(QPointF(x0 + 30, y0 + 4), QPointF(x0 + 38 + sw * 0.3, y0 - 30),
                         QPointF(x0 + 22 + sw, y0 - 52))
            p.setPen(QPen(QColor("#E0A469"), 12, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.setPen(QPen(QColor("#FFE0BD"), 7, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)
        else:             # fluffy golden tail: wags fast when happy, droops when sad or sleepy
            droop = s in ("pout", "sleep", "sleepy")
            ang = math.sin(self.t * wag_speed) * (6 if droop else 26)
            p.save()
            p.translate(x0, y0)
            p.rotate((35 if droop else -40) + ang)
            tail = QPainterPath(QPointF(0, 0))
            tail.cubicTo(QPointF(16, -6), QPointF(30, -4), QPointF(40, 4))
            tail.cubicTo(QPointF(30, 10), QPointF(14, 12), QPointF(0, 8))
            tail.closeSubpath()
            p.setPen(QPen(QColor("#C98A3E"), 2))
            p.setBrush(QColor("#E9B266"))
            p.drawPath(tail)
            p.restore()

    def _draw_cat_ears(self, p, cx, top, bw, look):
        twitch = 4 if int(self.t * 10) % 47 == 0 else 0  # the occasional ear flick
        for side in (-1, 1):
            bx = cx + side * (bw / 2 - 26)
            outer = QPainterPath(QPointF(bx - side * 20, top + 16))
            outer.lineTo(QPointF(bx + side * 6 + side * twitch, top - 22))
            outer.lineTo(QPointF(bx + side * 22, top + 10))
            outer.closeSubpath()
            p.setPen(QPen(QColor(look["edge"]), 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(QColor(look["body"]))
            p.drawPath(outer)
            inner = QPainterPath(QPointF(bx - side * 10, top + 10))
            inner.lineTo(QPointF(bx + side * 5 + side * twitch, top - 12))
            inner.lineTo(QPointF(bx + side * 14, top + 8))
            inner.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FFB3C4"))
            p.drawPath(inner)

    def _draw_cat_stripes(self, p, cx, top, look):
        p.setPen(QPen(QColor(look["edge"]), 3, Qt.SolidLine, Qt.RoundCap))
        for dx, ln in ((-10, 9), (0, 12), (10, 9)):
            p.drawLine(QPointF(cx + dx, top + 6), QPointF(cx + dx * 0.8, top + 6 + ln))

    def _draw_dog_ears(self, p, cx, top, bw, s):
        perk = {"happy": -12, "alert": -18, "pout": 16, "sleepy": 12, "sleep": 14}.get(s, 0)
        for side in (-1, 1):
            p.save()
            p.translate(cx + side * (bw / 2 - 12), top + 18)
            p.rotate(side * (18 + perk) + math.sin(self.t * 3) * 2)
            p.setPen(QPen(QColor("#B0702E"), 2))
            p.setBrush(QColor("#C98A3E"))
            p.drawEllipse(QRectF(-11, -4, 22, 46))
            p.restore()

    def _draw_muzzle(self, p, cx, my):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FDEBCB"))
        p.drawEllipse(QPointF(cx, my + 1), 17, 12)

    def _draw_nose(self, p, sk, cx, my, s):
        p.setPen(Qt.NoPen)
        if sk == "dog":
            p.setBrush(QColor("#3B2A20"))
            p.drawEllipse(QPointF(cx, my - 6), 5.5, 4)
            p.setBrush(QColor(255, 255, 255, 140))
            p.drawEllipse(QPointF(cx - 1.5, my - 7.2), 1.6, 1)
            if s == "happy":  # tongue out
                p.setBrush(QColor("#F07A8C"))
                p.drawRoundedRect(QRectF(cx - 4, my + 2, 8, 9), 4, 4)
        else:
            nose = QPainterPath(QPointF(cx - 3.5, my - 7))
            nose.lineTo(QPointF(cx + 3.5, my - 7))
            nose.lineTo(QPointF(cx, my - 3.5))
            nose.closeSubpath()
            p.setBrush(QColor("#F28AA0"))
            p.drawPath(nose)
            p.setPen(QPen(QColor(160, 120, 100, 170), 1.3, Qt.SolidLine, Qt.RoundCap))
            for side in (-1, 1):
                for dy, tilt in ((-3, -3), (1, 0), (5, 3)):
                    p.drawLine(QPointF(cx + side * 22, my + dy), QPointF(cx + side * 40, my + dy + tilt))

    @property
    def skin(self) -> str:
        return self.cfg.get("skin", "mochi")

    def set_skin(self, name: str):
        if name == self.skin:
            return
        self.cfg["skin"] = name
        config.set_value("skin", name)
        self.tray.setIcon(QIcon(self._icon_pixmap()))
        self.chat.refresh_avatar()
        for key, action in self.skin_actions.items():
            action.setChecked(key == name)
        self.set_mood("happy")
        self.celebrate(24)
        self.speak(skins.get(name)["hello"], 6, "welcome")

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
        blush = QColor(BLUSH)
        blush.setAlpha(min(230, 110 + int(self._pet_rub / 2)))  # blushes harder while you pet
        p.setBrush(blush if s != "pout" else QColor(255, 110, 110, 140))
        for side in (-1, 1):
            p.drawEllipse(QPointF(cx + side * 38, ey + 13), 9, 5)

        p.setPen(QPen(INK, 2.5, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        my = ey + 12
        yawning = self.night and s in ("neutral", "sleepy") and int(now) % 23 < 2
        if yawning:
            p.setBrush(QColor("#8A4A5A"))
            p.drawEllipse(QPointF(cx, my + 3), 6, 8)
        elif s == "happy":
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

    def _draw_outfit(self, p, cx, top, bw, base):
        """Seasonal hats sit on the left of the head so the sprout still shows."""
        o = self.outfit
        if o:
            p.save()
            p.translate(cx - 26, top + 6)
            p.rotate(-14)
            colors = {"santa": ("#E5484D", "#FFFFFF"), "nightcap": ("#7C8CF0", "#FFFFFF"),
                      "witch": ("#5B3F8C", "#FFB347"), "party": ("#FFB84D", "#FF6F91")}
            main, trim = colors[o]
            hat = QPainterPath()
            if o == "witch":
                hat.moveTo(-26, 0)
                hat.quadTo(-6, -20, -10, -50)
                hat.quadTo(6, -22, 26, 0)
            elif o == "party":
                hat.moveTo(-20, 0)
                hat.lineTo(0, -46)
                hat.lineTo(20, 0)
            else:  # floppy santa hat / nightcap
                hat.moveTo(-28, 0)
                hat.cubicTo(-24, -34, 10, -44, 30, -20)
                hat.quadTo(20, -18, 26, 0)
            hat.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(main))
            p.drawPath(hat)
            p.setBrush(QColor(trim))
            if o == "witch":
                p.drawRect(QRectF(-22, -8, 44, 5))
                p.setBrush(QColor(main))
                p.drawEllipse(QRectF(-40, -4, 80, 9))
            elif o == "party":
                for i, y in enumerate((-12, -26)):
                    w = 14 - i * 6
                    p.drawRect(QRectF(-w, y, w * 2, 4))
                p.drawEllipse(QPointF(0, -48), 5, 5)
            else:
                p.drawRoundedRect(QRectF(-32, -6, 62, 12), 6, 6)
                p.drawEllipse(QPointF(30, -20), 7, 7)
                if o == "nightcap":
                    p.setBrush(QColor("#FFE27A"))
                    self._star(p, -4, -22, 2)
                    self._star(p, 10, -30, 1.6)
            p.restore()
        if self.morning and self.state not in ("sleep",):
            # morning coffee
            x, y = cx + bw / 2 + 8, base - 24
            p.setPen(QPen(QColor("#B08A78"), 2))
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(QRectF(x, y, 18, 22), 4, 4)
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(x + 13, y + 5, 10, 10), -90 * 16, 180 * 16)
            p.setBrush(QColor("#7A4E3A"))
            p.setPen(Qt.NoPen)
            p.drawRect(QRectF(x + 2, y + 3, 14, 4))
            p.setPen(QPen(QColor(160, 140, 130, 150), 1.6, Qt.SolidLine, Qt.RoundCap))
            for i in (0, 1):
                sx = x + 5 + i * 7
                path = QPainterPath(QPointF(sx, y - 3))
                ph = math.sin(self.t * 3 + i) * 2
                path.cubicTo(QPointF(sx - 3 + ph, y - 8), QPointF(sx + 3 + ph, y - 11), QPointF(sx + ph, y - 16))
                p.drawPath(path)

    def _draw_sweat(self, p, x, y):
        bob = math.sin(self.t * 4) * 1.5
        drop = QPainterPath()
        drop.moveTo(x, y - 8 + bob)
        drop.quadTo(x + 6, y + bob, x, y + 5 + bob)
        drop.quadTo(x - 6, y + bob, x, y - 8 + bob)
        p.setPen(QPen(QColor("#6FB3E0"), 1.2))
        p.setBrush(QColor("#BFE3F7"))
        p.drawPath(drop)

    def _draw_notes(self, p, cx, top, bw):
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        p.setFont(f)
        for i, sym in enumerate(("♪", "♫", "♪")):
            phase = (self.t * 0.5 + i / 3) % 1
            c = QColor(["#FF6F91", "#8E6CEF", "#46B7A8"][i])
            c.setAlphaF(1 - phase)
            p.setPen(c)
            side = -1 if i % 2 else 1
            p.drawText(QPointF(cx + side * (bw / 2 + 4 + phase * 14), top + 30 - phase * 50), sym)

    def celebrate(self, n=40):
        now = time.time()
        r = self._body_rect
        colors = ["#FF6F91", "#FFC93C", "#8E6CEF", "#46B7A8", "#5B8DEF"]
        for _ in range(n):
            self.confetti.append([r.center().x(), r.top() + 10, random.uniform(-120, 120),
                                  random.uniform(-260, -120), random.choice(colors), now])
        self.hop(0.7)

    def _draw_confetti(self, p):
        p.setPen(Qt.NoPen)
        now = time.time()
        for x, y, vx, _vy, color, born in self.confetti:
            c = QColor(color)
            c.setAlphaF(max(0.0, min(1.0, 1 - (now - born) / 2.2)))
            p.setBrush(c)
            p.save()
            p.translate(x, y)
            p.rotate((now - born) * 360 + vx)
            p.drawRect(QRectF(-3, -1.5, 6, 3))
            p.restore()

    def _draw_deadline_badge(self, p, cx, bw, base):
        d = self._dl
        if not d:
            return
        left = d["due_ts"] - time.time()
        if left <= 0 or left > 7 * 86400:
            return
        from .insights import countdown
        text = f"⏳ {countdown(d['due_ts'])}"
        f = QFont()
        f.setPointSize(11)
        f.setBold(True)
        p.setFont(f)
        y = base - (80 if self.watcher.session_end else 46)
        rect = QRectF(cx - bw / 2 - 74, y, 70, 22)
        urgent = left < 86400
        p.setPen(QPen(QColor("#E5484D" if urgent else "#E9A9BC"), 1.2))
        p.setBrush(QColor(255, 236, 236, 240) if urgent else QColor(255, 255, 255, 235))
        p.drawRoundedRect(rect, 11, 11)
        p.setPen(QColor("#C0353B") if urgent else INK)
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
        from .chat import face_pixmap
        return face_pixmap(32, self.skin)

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

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag_from is not None and not self._dragged:
            self.on_click()
        self._drag_from = None

    def mouseDoubleClickEvent(self, e):
        self.hop(0.6)
        self.chat.open()

    def moveEvent(self, e):
        super().moveEvent(e)
        chat = getattr(self, "chat", None)
        if chat and chat.isVisible() and not self._blocking and not self.walking:
            chat.follow_pet()

    def on_click(self):
        if self._blocking:
            self.watcher.snooze_block(300)
            self.speak("Fiiine. 5 more minutes ⏰ I'll be watching 👀", 5, "info")
            return
        if self.pending_report:
            subprocess.run(["open", self.pending_report])
            self.pending_report = None
            self.bubble = ""
            return
        self.hop(0.6)
        self.today_so_far()

    # ------------------------------------------------------------------ menu
    @staticmethod
    def _soft(menu: QMenu) -> QMenu:
        """Rounded, borderless menus in Mochi's colors (colors come from style.APP)."""
        menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WA_TranslucentBackground)
        return menu

    def _build_menu(self) -> QMenu:
        m = self._soft(QMenu())
        self.header = m.addAction("Mochi")
        self.header.setEnabled(False)
        m.addSeparator()
        m.addAction("Today so far", self.today_so_far)
        m.addAction("💬 Chat with Mochi…", self.chat_open)
        m.addSeparator()
        focus = self._soft(m.addMenu("🍅 Focus session"))
        for mins in (25, 50, 90):
            focus.addAction(f"Start {mins} minutes", lambda _=False, n=mins: self.watcher.start_session(n))
        focus.addAction("Stop session", self.watcher.stop_session)
        m.addAction("📌 Add reminder…", lambda: self.chat_open("remind me to "))
        self.rem_menu = self._soft(m.addMenu("Upcoming reminders"))
        self.rem_menu.aboutToShow.connect(self._fill_reminders)
        self.dl_menu = self._soft(m.addMenu("⏳ Deadlines"))
        self.dl_menu.aboutToShow.connect(self._fill_deadlines)
        m.addSeparator()
        m.addAction("💼 Job applications", self.open_jobs)
        m.addAction("📚 Study time this week", lambda: self.speak(self.study_summary(), 10, "info"))
        m.addAction("📝 Standup notes", lambda: (self.chat_open(), self.chat.send("standup notes")))
        m.addAction("🖼 Share my week (card)", self.make_weekly_card)
        m.addSeparator()
        m.addAction("📊 Write today's report now", self.report_now)
        m.addAction("Open reports folder", self.open_reports)
        chars = self._soft(m.addMenu("🎭 Character"))
        self.skin_actions = {}
        for key in skins.ORDER:
            act = QAction(skins.SKINS[key]["label"], chars)
            act.setCheckable(True)
            act.setChecked(key == self.skin)
            act.triggered.connect(lambda _=False, k=key: self.set_skin(k))
            chars.addAction(act)
            self.skin_actions[key] = act
        more = self._soft(m.addMenu("✨ More"))
        more.addAction("🎬 Demo mode (for screen recordings)", self.run_demo)
        more.addAction("Watch a git repo for commits…", self.watch_repo)
        more.addAction("🩺 Run checkup", self.run_checkup)
        more.addAction("Edit settings / focus sites…", self.edit_focus_sites)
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
        config.set_value(key, value)  # only this key; keeps your manual edits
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

    def _fill_deadlines(self):
        self.dl_menu.clear()
        self.dl_menu.addAction("＋ Add deadline…", lambda: self.chat_open("deadline: "))
        rows = self.db.open_deadlines(15)
        if rows:
            self.dl_menu.addSeparator()
        for d in rows:
            a = self.dl_menu.addAction(f"✓ Done:  {d['title']}  —  {insights.countdown(d['due_ts'])}")
            a.triggered.connect(lambda _=False, did=d["id"], t=d["title"]: self._deadline_done(did, t))

    def _deadline_done(self, did, title):
        self.db.finish_deadline(did)
        self._dl_checked = 0
        self.set_mood("happy")
        self.celebrate()
        self.speak(f"🎉 {title}: DONE! You're a legend.", 7, "milestone")

    def open_jobs(self):
        path = pages.write_jobs(self.db, REPORTS_DIR)
        subprocess.run(["open", str(path)])

    def study_summary(self) -> str:
        start = (datetime.now() - timedelta(days=6)).replace(hour=0, minute=0, second=0).timestamp()
        rows = insights.course_time(self.db, self.cfg, start, time.time())
        if not rows:
            return ("📚 I haven't spotted any course codes this week yet. I look for codes like “CMPT 410” in "
                    "window titles, so name your files and docs with the course code!")
        return "📚 Study time this week: " + " · ".join(f"{c} {report.fmt_dur(t)}" for c, t in rows[:5])

    def make_weekly_card(self, demo=False):
        self.speak("Making your weekly card… 🎨", 4, "info")

        def work():
            try:
                wk = card.demo_week() if demo else insights.week_summary(self.db, self.cfg)
                xp = 420 if demo else self.watcher.xp_min
                icon = Path(__file__).resolve().parents[1] / "assets" / "icon.png"
                path = card.make_card(wk, xp, REPORTS_DIR, icon)
                subprocess.run(["open", str(path)])
                self.bridge.event.emit("celebrate", None)
                self.bridge.say.emit("Here's your week 🌸 It only shows totals, so it's safe to share!", 7, "milestone")
            except Exception as e:
                self.bridge.say.emit(f"Oops, couldn't make the card: {e}", 8, "nag")
        threading.Thread(target=work, daemon=True).start()

    def watch_repo(self):
        self.activate()
        path = QFileDialog.getExistingDirectory(None, "Pick a git repository for Mochi to celebrate commits in")
        if not path:
            return
        if not (Path(path) / ".git").exists():
            self.speak("That folder isn't a git repo (no .git inside) 🤔", 6, "nag")
            return
        self.watcher.watch_repo(path)
        config.set_value("git_repos", self.cfg["git_repos"])
        self.speak(f"Watching {Path(path).name} 👀 Every commit gets a party 🎉", 6, "done")

    def run_checkup(self):
        """mochi doctor, run inside Mochi so macOS permissions are checked for Mochi itself."""
        self.chat_open()
        self.chat.add_msg("mochi", "🩺 Running a checkup…")

        def work():
            from . import doctor
            try:
                text = doctor.format_report(doctor.run_all(inside_app=True))
            except Exception as e:
                text = f"The checkup itself hit a problem: {e}"
            self.chat.reply_ready.emit(text)
        threading.Thread(target=work, daemon=True).start()

    def run_demo(self):
        from . import demo
        demo.run(self)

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
        if self._dl and self._dl["due_ts"] > time.time():
            lines.append(f"⏳ {self._dl['title']} in {insights.countdown(self._dl['due_ts'])}")
        lvl, name, into, need = progress.progress(self.watcher.xp_min)
        lines.append(f"🌱 Lv {lvl} {name}" + (f" · {need - into} XP to next level" if need else ""))
        if st["focus"] < st["distraction"]:
            self.set_mood("pout")
        self.speak("\n".join(lines), 12, "today")

    def chat_open(self, prefill: str = ""):
        self.chat.open(prefill)

    def create_reminder(self, task: str, due: datetime) -> str:
        """Save a reminder and return Mochi's reply for the chat."""
        if due.timestamp() < time.time() - 60:
            return "That time has already passed 🤔 Want to pick a later one?"
        rid = self.db.add_reminder(task, due.timestamp())
        self.last_created = ("reminder", rid, task)
        self.bridge.mood.emit("happy")  # thread-safe: may be called from the chat's worker thread
        when = due.strftime("%a %d %b at %H:%M") if due.date() != datetime.now().date() else due.strftime("today at %H:%M")
        return f"Got it! I'll remind you to “{task}” {when} 📌 I'll also nudge you 15 minutes before."

    def edit_focus_sites(self):
        if not CONFIG_PATH.exists():
            config.save(self.cfg)
        subprocess.run(["open", "-e", str(CONFIG_PATH)])
        self.speak("Add sites to \"focus_keywords\" (and \"distracting_keywords\"), save, then restart me ✏️", 10, "info")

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
            if self._blocking:
                self.watcher.snooze_block(0)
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
