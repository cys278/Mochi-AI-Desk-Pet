"""Mochi the desk pet: a little squishy dumpling that lives on top of your windows.

Click it for a quick update. Right-click (or Ctrl-click) for the menu.
Drag it anywhere. It also has a menu bar icon.
"""
from __future__ import annotations

import math
import random
import subprocess
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from . import report, timeparse
from .config import APP_DIR, REPORTS_DIR

W, H = 260, 250
BODY = QColor("#FFE1EA")
BODY_EDGE = QColor("#E9A9BC")
INK = QColor("#4A3B40")
BLUSH = QColor(255, 140, 160, 110)


def _i(flag) -> int:
    """Qt enum -> int (works on every PySide6 version)."""
    return int(getattr(flag, "value", flag))


WRAP = _i(Qt.TextWordWrap)
WRAP_CENTER = WRAP | _i(Qt.AlignCenter)


class Bridge(QObject):
    """Lets background threads talk to the UI safely."""
    mood = Signal(str)
    say = Signal(str, int)
    report_ready = Signal(str)


class Pet(QWidget):
    def __init__(self, cfg, db, brain, watcher, scheduler, bridge: Bridge):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.cfg, self.db, self.brain = cfg, db, brain
        self.watcher, self.scheduler = watcher, scheduler
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)  # stay visible when other apps are active
        self.setFixedSize(W, H)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - W - 30, screen.bottom() - H - 10)

        self.state = "neutral"
        self.prev_state = "neutral"
        self.t = 0.0
        self.blink_until = 0.0
        self.next_blink = time.time() + 3
        self.hop_until = 0.0
        self.bubble = ""
        self.bubble_until = 0.0
        self.pending_report = None
        self._drag_from = None
        self._dragged = False

        bridge.mood.connect(self.set_mood)
        bridge.say.connect(self.speak)
        bridge.report_ready.connect(self.report_ready)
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
            self.hop_until = time.time() + 0.6
            QTimer.singleShot(12000, lambda: self.set_mood(self.prev_state) if self.state == "alert" else None)
        self.state = mood
        self.update()

    def speak(self, text: str, seconds: int = 5):
        self.bubble = text
        self.bubble_until = time.time() + seconds
        self.hop_until = time.time() + 0.4
        self.update()

    def report_ready(self, path: str):
        self.pending_report = path
        self.set_mood("happy")
        self.speak("Your daily report is ready! Click me to open it 📊", 30)

    def _tick(self):
        now = time.time()
        self.t += 0.033
        if now >= self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + random.uniform(2.5, 6)
        if self.bubble and now > self.bubble_until:
            self.bubble = ""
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
            hop = -18 * math.sin((1 - (self.hop_until - now) / 0.6) * math.pi)
        cx, base = W / 2, H - 22 + hop
        bw, bh = 120 + wobble * amp, 92 - wobble * amp  # squish

        # shadow
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QPointF(cx, H - 16), bw * 0.42 - hop * 0.3, 7)

        # body: a soft dumpling (flat bottom, round top)
        top = base - bh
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

        # little sprout on top
        p.setPen(QPen(QColor("#6FA86A"), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx, top + 2), QPointF(cx + 2, top - 10))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#8CC97F"))
        leaf_tilt = math.sin(self.t * speed * 0.7) * 6
        p.save()
        p.translate(cx + 2, top - 10)
        p.rotate(-30 + leaf_tilt)
        p.drawEllipse(QRectF(0, -5, 16, 9))
        p.restore()

        # face
        ey = base - bh * 0.52
        ex = 22
        blinking = now < self.blink_until
        p.setPen(QPen(INK, 3, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(INK)
        for side in (-1, 1):
            x = cx + side * ex
            if s == "sleep" or (blinking and s != "alert"):
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(x - 7, ey - 4, 14, 10), 200 * 16, 140 * 16)  # closed, smiling
                p.setBrush(INK)
            elif s == "happy":
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(x - 7, ey - 3, 14, 12), 20 * 16, 140 * 16)  # ^ ^
                p.setBrush(INK)
            elif s == "sleepy":
                p.drawLine(QPointF(x - 7, ey + 1), QPointF(x + 7, ey + 1))
            elif s == "pout":
                p.drawEllipse(QPointF(x, ey + 1), 4, 4)
                p.drawLine(QPointF(x - 7, ey - 7 + side * -2), QPointF(x + 7, ey - 7 + side * 2))  # brows
            else:
                r = 6.5 if s == "alert" else 5
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(x, ey), r, r + 1)
                p.setBrush(QColor("white"))
                p.drawEllipse(QPointF(x + 1.8, ey - 2), 1.8, 1.8)
                p.setBrush(INK)
                p.setPen(QPen(INK, 3, Qt.SolidLine, Qt.RoundCap))

        # blush
        p.setPen(Qt.NoPen)
        p.setBrush(BLUSH if s != "pout" else QColor(255, 110, 110, 140))
        for side in (-1, 1):
            p.drawEllipse(QPointF(cx + side * 38, ey + 13), 9, 5)

        # mouth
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

        # extras
        if s == "sleep":
            p.setPen(INK)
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

        if self.bubble:
            self._draw_bubble(p, top)
        p.end()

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
        rect = p.fontMetrics().boundingRect(0, 0, W - 34, 200, WRAP, self.bubble)
        bw, bh = rect.width() + 24, rect.height() + 16
        x = (W - bw) / 2
        y = max(2, pet_top - bh - 22)
        p.setPen(QPen(QColor("#D9CFC7"), 1.5))
        p.setBrush(QColor(255, 255, 255, 245))
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, bw, bh), 12, 12)
        tail = QPainterPath()
        tail.moveTo(W / 2 - 8, y + bh - 1)
        tail.lineTo(W / 2 + 2, y + bh + 12)
        tail.lineTo(W / 2 + 8, y + bh - 1)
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
            self.menu.popup(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag_from is not None and e.buttons() & Qt.LeftButton:
            self._dragged = True
            self.move(e.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag_from is not None and not self._dragged:
            self.on_click()
        self._drag_from = None

    def on_click(self):
        if self.pending_report:
            subprocess.run(["open", self.pending_report])
            self.pending_report = None
            self.bubble = ""
            return
        self.hop_until = time.time() + 0.6
        self.today_so_far()

    # ------------------------------------------------------------------ menu
    def _build_menu(self) -> QMenu:
        m = QMenu()
        m.addAction("Today so far", self.today_so_far)
        m.addAction("Add reminder…", self.add_reminder)
        self.rem_menu = m.addMenu("Upcoming reminders")
        self.rem_menu.aboutToShow.connect(self._fill_reminders)
        m.addSeparator()
        m.addAction("Write today's report now", self.report_now)
        m.addAction("Open reports folder", self.open_reports)
        m.addSeparator()
        self.pause_action = QAction("Pause watching (nap time)", m)
        self.pause_action.triggered.connect(self.toggle_pause)
        m.addAction(self.pause_action)
        m.addAction("Show / hide Mochi", lambda: self.setVisible(not self.isVisible()))
        m.addAction("Delete all my data…", self.delete_all)
        m.addSeparator()
        m.addAction("Quit Mochi", QApplication.quit)
        return m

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
        self.speak(f"Yay! '{text}' done ✅", 5)

    def today_so_far(self):
        st = report.compute_stats(self.db, self.cfg, datetime.now())
        if st["active"] < 60:
            self.speak(random.choice(["Hi! I'm Mochi 🍡 I just started watching. Go do great things!",
                                      "Nothing to report yet. Let's get going!"]), 6)
            return
        top = st["apps"][0][0] if st["apps"] else "?"
        nxt = self.db.upcoming_reminders(1)
        msg = f"Focused {report.fmt_dur(st['focus'])} of {report.fmt_dur(st['active'])} today. Top app: {top}."
        if nxt and nxt[0]["due_ts"] > time.time():
            msg += f"\nNext: {nxt[0]['text']} at {datetime.fromtimestamp(nxt[0]['due_ts']):%H:%M}"
        self.speak(msg, 8)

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
            self.speak("Thinking… 🤔", 10)

            def work():
                res = self.brain.parse_reminder(text.strip(), datetime.now())
                if res:
                    self._save_reminder(*res)
                else:
                    self.bridge.say.emit("Hmm, I couldn't find a time. Try “tomorrow at 3pm”.", 7)
            threading.Thread(target=work, daemon=True).start()
        else:
            self.speak("I couldn't find a time in that. Try “tomorrow at 3pm” or “in 30 minutes”.", 7)

    def _save_reminder(self, task, due: datetime):
        if due.timestamp() < time.time() - 60:
            self.bridge.say.emit("That time is already in the past 🤔", 6)
            return
        self.db.add_reminder(task, due.timestamp())
        self.bridge.say.emit(f"Got it! “{task}” · {due:%a %d %b, %H:%M} 📌", 7)

    def report_now(self):
        self.speak("Writing today's report… ✍️ (the AI can take a minute)", 8)

        def work():
            try:
                self.scheduler.make_report()
            except Exception as e:
                self.bridge.say.emit(f"Oops, report failed: {e}", 8)
        threading.Thread(target=work, daemon=True).start()

    def open_reports(self):
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(REPORTS_DIR)])

    def toggle_pause(self):
        if self.watcher.paused.is_set():
            self.watcher.paused.clear()
            self.pause_action.setText("Pause watching (nap time)")
            self.set_mood("neutral")
            self.speak("I'm awake! Watching again 👀", 4)
        else:
            self.watcher.paused.set()
            self.pause_action.setText("Wake Mochi up (resume watching)")
            self.set_mood("sleep")
            self.speak("Napping. I won't look at anything until you wake me 😴", 5)

    def delete_all(self):
        self.activate()
        ans = QMessageBox.question(None, "Delete all data?",
                                   "This permanently deletes everything Mochi has recorded "
                                   f"(activity history and reminders in {APP_DIR}).\n\n"
                                   "Your saved reports in Documents are kept.")
        if ans == QMessageBox.Yes:
            self.db.wipe_everything()
            self.speak("Poof! All my memories are gone. Fresh start 🌱", 6)

    def showEvent(self, e):
        super().showEvent(e)
        try:  # follow you across all desktops (Spaces) and over full-screen apps
            import objc
            view = objc.objc_object(c_void_p=int(self.winId()))
            view.window().setCollectionBehavior_(1 | 256)
            view.window().setLevel_(3)  # floating
        except Exception:
            pass

    def activate(self):
        try:
            from AppKit import NSApp
            NSApp.activateIgnoringOtherApps_(True)
        except Exception:
            pass
