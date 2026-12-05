"""Chat with Mochi: a small cream-and-pink panel that sits beside the pet.

- Ask anything about your day ("what did I work on this morning?")
- Add reminders by typing "remind me to call Sam friday 3pm"
- The "–" button tucks the panel down to a small bar; click the bar to open it again
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import insights, progress, report, skins, sounds, style, timeparse, voice

W, FULL_H, MIN_H = 340, 470, 58
CHIPS = [("Where was I?", None), ("Standup notes", None),
         ("Add deadline…", "deadline: "), ("Remind me…", "remind me to ")]
REMIND_WORDS = ("remind me", "reminder", "don't forget", "dont forget")


def face_pixmap(size: int, skin: str = "mochi") -> QPixmap:
    """Tiny face of the current character, for the chat header and the menu bar."""
    look = skins.get(skin)
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 30
    edge, body = QColor(look["edge"]), QColor(look["body"])
    if skin == "cat":
        for side in (-1, 1):
            ear = QPainterPath(QPointF(15 * s + side * 12 * s, 9 * s))
            ear.lineTo(QPointF(15 * s + side * 11 * s, 0.5 * s))
            ear.lineTo(QPointF(15 * s + side * 4 * s, 7 * s))
            ear.closeSubpath()
            p.setPen(QPen(edge, 1.2 * s))
            p.setBrush(body)
            p.drawPath(ear)
    p.setPen(QPen(edge, 1.5 * s))
    p.setBrush(body)
    p.drawRoundedRect(QRectF(1.5 * s, 5 * s, 27 * s, 23 * s), 11 * s, 11 * s)
    if skin == "dog":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#C98A3E"))
        p.drawEllipse(QRectF(0, 7 * s, 7 * s, 15 * s))
        p.drawEllipse(QRectF(23 * s, 7 * s, 7 * s, 15 * s))
        p.setBrush(QColor("#FDEBCB"))
        p.drawEllipse(QRectF(10 * s, 17 * s, 10 * s, 8 * s))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(style.COCOA))
    p.drawEllipse(QRectF(9 * s, 14 * s, 3.4 * s, 3.8 * s))
    p.drawEllipse(QRectF(17.6 * s, 14 * s, 3.4 * s, 3.8 * s))
    if skin == "dog":
        p.drawEllipse(QRectF(13.3 * s, 18 * s, 3.4 * s, 2.6 * s))
    elif skin == "cat":
        p.setBrush(QColor("#F28AA0"))
        p.drawEllipse(QRectF(14 * s, 19 * s, 2.2 * s, 1.8 * s))
    p.setBrush(QColor(255, 140, 160, 120))
    p.drawEllipse(QRectF(5 * s, 19 * s, 4.5 * s, 2.6 * s))
    p.drawEllipse(QRectF(20.5 * s, 19 * s, 4.5 * s, 2.6 * s))
    p.setPen(QPen(QColor("#6FA86A"), 1.6 * s))
    p.drawLine(QPointF(15 * s, 5 * s), QPointF(16 * s, 1.5 * s))
    p.end()
    return pm


class ChatPanel(QWidget):
    reply_ready = Signal(str)

    def __init__(self, pet):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.pet = pet
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(style.CHAT)
        self.history: list[tuple[str, str]] = []
        self.last_item = None          # (kind, id, title) of the task we last talked about
        self.pending_choice = None     # (action, [items]) while Mochi asks "which one?"
        self.minimized = False
        self.attached = True          # follows the pet until you drag it somewhere
        self._typing = None
        self._dots = 0
        self._drag_from = None
        self._dragged = False
        self.resize(W, FULL_H)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame(objectName="card")
        outer.addWidget(self.card)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 11, 12, 14)
        lay.setSpacing(10)

        # header
        self.header = QWidget()
        head = QHBoxLayout(self.header)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(9)
        self.avatar = QLabel()
        self.avatar.setPixmap(face_pixmap(30, pet.skin))
        head.addWidget(self.avatar)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(QLabel("Mochi", objectName="title"))
        self.status = QLabel("", objectName="status")
        names.addWidget(self.status)
        head.addLayout(names, 1)
        self.min_btn = QPushButton("–", objectName="hbtn")
        self.min_btn.setToolTip("Minimize")
        self.min_btn.clicked.connect(self.toggle_minimize)
        close_btn = QPushButton("×", objectName="hbtn")
        close_btn.setToolTip("Close")
        close_btn.clicked.connect(self.hide)
        for b in (self.min_btn, close_btn):
            b.setCursor(Qt.PointingHandCursor)
            head.addWidget(b)
        lay.addWidget(self.header)

        # body: messages, suggestion chips, input
        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(9)
        self.scroll = QScrollArea(objectName="scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.msgs = QWidget(objectName="msgs")
        self.msg_lay = QVBoxLayout(self.msgs)
        self.msg_lay.setContentsMargins(0, 0, 4, 0)
        self.msg_lay.setSpacing(7)
        self.msg_lay.addStretch(1)
        self.scroll.setWidget(self.msgs)
        body.addWidget(self.scroll, 1)

        self.chips = QWidget()
        chips = QVBoxLayout(self.chips)
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(6)
        for row in (CHIPS[:2], CHIPS[2:]):
            r = QHBoxLayout()
            r.setSpacing(6)
            for label, prefill in row:
                b = QPushButton(label, objectName="chip")
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, t=label, pf=prefill: self.prefill(pf) if pf else self.send(t))
                r.addWidget(b)
            r.addStretch(1)
            chips.addLayout(r)
        body.addWidget(self.chips)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.input = QLineEdit(objectName="input")
        self.input.setPlaceholderText("Ask Mochi, or “remind me to…”")
        self.input.returnPressed.connect(self.send)
        self.mic_btn = QPushButton("🎙", objectName="mic")
        self.mic_btn.setCursor(Qt.PointingHandCursor)
        self.mic_btn.setToolTip("Talk to Mochi (on-device speech, nothing leaves your Mac)")
        self.mic_btn.clicked.connect(self.toggle_mic)
        self.voice = voice.VoiceInput()
        self.voice.partial.connect(lambda t: self.input.setText(t))
        self.voice.final.connect(self._voice_final)
        self.voice.failed.connect(lambda msg: (self._mic_ui(False), self.add_msg("mochi", msg)))
        self.voice.listening.connect(self._mic_ui)
        self._voice_timer = QTimer(self)
        self._voice_timer.setSingleShot(True)
        self._voice_timer.timeout.connect(self.voice.stop)
        self.send_btn = QPushButton("↑", objectName="send")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self.send)
        row.addWidget(self.mic_btn)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_btn)
        body.addLayout(row)
        lay.addWidget(self.body, 1)

        self.reply_ready.connect(self._on_reply)
        self._typing_timer = QTimer(self)
        self._typing_timer.timeout.connect(self._animate_typing)
        self._refresh_status()
        self.add_msg("mochi", "Hi! 🍡 Ask me about your day, or tell me what to remind you about.")

    # ------------------------------------------------------------ open/close
    def open(self, prefill: str = ""):
        if not self.isVisible():
            self.attached = True
            self.follow_pet()
            self.show()
            self._mac_setup()
        if self.minimized:
            self.toggle_minimize()
        self._refresh_status()
        self.raise_()
        self.activateWindow()
        self.pet.activate()
        if prefill:
            self.prefill(prefill)
        else:
            self.input.setFocus()

    def prefill(self, text: str):
        self.input.setText(text)
        self.input.setFocus()
        self.input.end(False)

    def follow_pet(self):
        """Sit to the left of the pet, bottoms lined up, kept on screen."""
        if not self.attached:
            return
        h = MIN_H if self.minimized else FULL_H
        pg = self.pet.frameGeometry()
        x = pg.left() - W + 30
        y = pg.bottom() - h - 8
        scr = (QApplication.screenAt(pg.center()) or QApplication.primaryScreen()).availableGeometry()
        if x < scr.left() + 8:
            x = pg.right() - 30  # not enough room on the left: go to the right
        x = max(scr.left() + 8, min(x, scr.right() - W - 8))
        y = max(scr.top() + 8, min(y, scr.bottom() - h - 8))
        self.setGeometry(x, y, W, h)

    def toggle_minimize(self):
        """Tuck down to just the header bar (bottom edge stays put), or open back up."""
        g = self.geometry()
        bottom = g.bottom()
        self.minimized = not self.minimized
        if self.minimized:
            self.body.hide()
            target = QRect(g.x(), bottom - MIN_H + 1, W, MIN_H)
            self.min_btn.setText("+")
            self.min_btn.setToolTip("Open")
        else:
            target = QRect(g.x(), bottom - FULL_H + 1, W, FULL_H)
            self.min_btn.setText("–")
            self.min_btn.setToolTip("Minimize")
        self._anim = QPropertyAnimation(self, b"geometry")
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.setStartValue(g)
        self._anim.setEndValue(target)
        if not self.minimized:
            self._anim.finished.connect(self._after_expand)
        self._anim.start()

    def _after_expand(self):
        self.body.show()
        self._scroll_bottom()
        self.input.setFocus()

    # ------------------------------------------------- dragging by the header
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 52:
            self._drag_from = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._dragged = False

    def mouseMoveEvent(self, e):
        if self._drag_from is not None and e.buttons() & Qt.LeftButton:
            self._dragged = True
            self.attached = False
            self.move(e.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, e):
        if self._drag_from is not None and not self._dragged and self.minimized:
            self.toggle_minimize()  # click the little bar to open it again
        self._drag_from = None

    # --------------------------------------------------------------- messages
    def add_msg(self, who: str, text: str) -> QLabel:
        label = QLabel(text, objectName="mochi_msg" if who == "mochi" else "user_msg")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setMaximumWidth(236)
        label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if who == "mochi":
            row.addWidget(label)
            row.addStretch(1)
        else:
            row.addStretch(1)
            row.addWidget(label)
        self.msg_lay.addLayout(row)
        self._scroll_bottom()
        return label

    def _scroll_bottom(self):
        QTimer.singleShot(30, lambda: self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()))

    def _start_typing(self):
        self._typing = self.add_msg("mochi", "•")
        self._dots = 1
        self._typing_timer.start(350)
        self.send_btn.setEnabled(False)
        self.status.setText("thinking…")

    def _animate_typing(self):
        if self._typing:
            self._dots = self._dots % 3 + 1
            self._typing.setText(" ".join("•" * self._dots))

    def refresh_avatar(self):
        self.avatar.setPixmap(face_pixmap(30, self.pet.skin))

    # ------------------------------------------------------------- voice input
    def toggle_mic(self):
        if self.voice.active:
            self.voice.stop()
            return
        ok, why = voice.supported()
        if not ok:
            self.add_msg("mochi", why)
            return
        self.voice.start()

    def _mic_ui(self, on: bool):
        self.mic_btn.setText("■" if on else "🎙")
        self.mic_btn.setProperty("live", on)
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
        self.input.setPlaceholderText("Listening… click ■ when you're done" if on else "Ask Mochi, or “remind me to…”")
        if on:
            self.input.clear()
            self._voice_timer.start(12000)  # stop after 12s at most
        else:
            self._voice_timer.stop()

    def _voice_final(self, text: str):
        if text:
            self.send(text)

    def _on_reply(self, text: str):
        self._typing_timer.stop()
        if self._typing:
            self._typing.setText(text)
            self._typing = None
        else:
            self.add_msg("mochi", text)
        self.history.append(("mochi", text))
        if getattr(self, "_copy_next", False):
            self._copy_next = False
            QApplication.clipboard().setText(text.replace("\n\n📋 Copied to your clipboard.", ""))
        self.send_btn.setEnabled(True)
        self._refresh_status()
        self._scroll_bottom()
        self.pet.hop(0.5)
        sounds.play("answer", self.pet.cfg)
        sounds.say(text, self.pet.cfg)

    def _refresh_status(self):
        lvl, name, *_ = progress.progress(self.pet.watcher.xp_min)
        brain = "online" if self.pet.scheduler.ai_ok else "simple mode"
        self.status.setText(f"Lv {lvl} {name} · {brain}")

    # ------------------------------------------------------------------ send
    def send(self, text=None):
        text = (text if isinstance(text, str) else self.input.text()).strip()
        if not text or self._typing:
            return
        self.input.clear()
        self.chips.hide()
        self.add_msg("user", text)
        self.history.append(("user", text))

        low = text.lower().strip(" ?!.")
        if self.pending_choice and self._answer_choice(text, low):
            return
        self.pending_choice = None
        if low.startswith(REMIND_WORDS):
            self._handle_reminder(text)
            return
        if self._handle_task_update(text, low) or self._handle_command(text, low):
            return
        if not self.pet.scheduler.ai_ok:
            self.reply_ready.emit("My AI brain is asleep 😴 Open the Ollama app, then ask me again in a minute. "
                                  "I can still set reminders, just say “remind me to…”.")
            return
        self._start_typing()
        threading.Thread(target=self._think, args=(text,), daemon=True).start()

    # ------------------------------------------ finishing / removing tasks by chat
    def _open_tasks(self):
        db = self.pet.db
        return ([("reminder", r["id"], r["text"], r["due_ts"]) for r in db.open_reminders()]
                + [("deadline", d["id"], d["title"], d["due_ts"]) for d in db.open_deadlines()])

    def _handle_task_update(self, text: str, low: str) -> bool:
        """'I submitted the quiz' / 'remove the call mom reminder' / 'done with it'."""
        action = insights.task_intent(text)
        if not action:
            return False
        asks = text.strip().endswith("?") or re.match(
            r"(what|when|did|do|does|is|are|how|why|which|have i|has|was|were|will)\b", low)
        if asks and not re.match(r"(can|could|would) you|please|pls|mark", low):
            return False          # a question about a task, not a request to change it
        if action == "done" and insights.NOT_DONE.search(low):
            return False          # "I need to finish...", "haven't submitted yet"
        items = self._open_tasks()
        talks_about_task = bool(insights.TASK_WORDS.search(text)) or len(low.split()) <= 2
        if not items:
            if talks_about_task:
                self.reply_ready.emit("You don't have any open reminders or deadlines right now 🎉")
                return True
            return False
        matches = insights.match_tasks(text, items)
        if not matches:
            last = self.last_item or getattr(self.pet, "last_created", None)
            if not talks_about_task:
                return False          # e.g. "I'm done for today": just chat about it
            if last and any(i[0] == last[0] and i[1] == last[1] for i in items):
                matches = [i for i in items if i[0] == last[0] and i[1] == last[1]]
            elif len(items) == 1:
                matches = items
            else:
                matches = items
        if len(matches) > 1:
            self._ask_which(action, matches)
            return True
        self._apply(action, matches[0])
        return True

    def _ask_which(self, action, items):
        self.pending_choice = (action, items[:9])
        verb = "mark done" if action == "done" else "remove"
        lines = [f"Which one should I {verb}?"]
        for n, (kind, _id, title, due) in enumerate(items[:9], 1):
            lines.append(f"{n}. {title} ({kind}, {datetime.fromtimestamp(due):%a %b %d %H:%M})")
        lines.append("Reply with the number, or “all”.")
        self.reply_ready.emit("\n".join(lines))

    def _answer_choice(self, text: str, low: str) -> bool:
        action, items = self.pending_choice
        picks = []
        if low in ("all", "both", "all of them"):
            picks = items
        else:
            nums = [int(n) for n in re.findall(r"\d+", low) if 1 <= int(n) <= len(items)]
            picks = [items[n - 1] for n in nums]
            if not picks:
                picks = insights.match_tasks(text, items)
                if len(picks) > 1:
                    return False
        if not picks:
            if low in ("no", "nevermind", "never mind", "cancel", "none"):
                self.pending_choice = None
                self.reply_ready.emit("Okay, I left everything as it is 👍")
                return True
            return False      # not an answer: treat it as a new message
        self.pending_choice = None
        for item in picks:
            self._apply(action, item, quiet=len(picks) > 1)
        if len(picks) > 1:
            done = "Marked done" if action == "done" else "Removed"
            self.reply_ready.emit(f"✅ {done}: " + ", ".join(i[2] for i in picks) + ".")
        return True

    def _apply(self, action, item, quiet=False):
        kind, iid, title, _due = item
        db, pet = self.pet.db, self.pet
        if kind == "reminder":
            if action == "done":
                db.mark_reminder(iid, "done")
            else:
                db.delete_reminder(iid)
        else:
            if action == "done":
                db.finish_deadline(iid)
            else:
                db.delete_deadline(iid)
        pet._dl_checked = 0               # refresh the countdown badge
        self.last_item = None
        if action == "done":
            pet.bridge.event.emit("celebrate", None)
            pet.bridge.mood.emit("happy")
        if not quiet:
            msg = (f"✅ Marked “{title}” as done! No more nudges for it. Great job 🎉" if action == "done"
                   else f"🗑 Removed the {kind} “{title}”. I won't bring it up again.")
            self.reply_ready.emit(msg)

    def _list_tasks(self) -> str:
        items = sorted(self._open_tasks(), key=lambda i: i[3])
        if not items:
            return "Nothing on your list right now 🎉 Add one with “remind me to…” or “… due Friday 5pm”."
        lines = ["Here's what's coming up:"]
        for kind, _id, title, due in items[:10]:
            icon = "⏳" if kind == "deadline" else "📌"
            lines.append(f"{icon} {title} · {datetime.fromtimestamp(due):%a %b %d %H:%M} "
                         f"({insights.countdown(due)})")
        lines.append("Tell me when you finish one, like “I submitted the quiz”.")
        return "\n".join(lines)

    def _handle_command(self, text: str, low: str) -> bool:
        """Built-in commands that work without the AI. Returns True if handled."""
        pet, db, cfg = self.pet, self.pet.db, self.pet.cfg
        if re.search(r"\b(what|which|show|list|any)\b.*\b(reminders?|deadlines?|tasks?|to-?dos?)\b", low) or \
                re.search(r"\bwhat('?s| is) (coming up|due|on my (list|plate))", low):
            self.reply_ready.emit(self._list_tasks())
            return True
        question = text.strip().endswith("?") or low.startswith(
            ("what", "when", "is ", "are ", "do ", "does ", "how", "which", "any", "show", "list"))
        wants_deadline = not question and (re.search(r"\bdeadlines?\b", low) or
                                           (" due " in f" {low} " and insights.parse_deadline(text)))
        if wants_deadline:
            parsed = insights.parse_deadline(text)
            if not parsed:
                self.reply_ready.emit("Sure! When is it due? Say it like “MATH 309 final due Dec 20 9am” "
                                      "or “309 HW due tomorrow” ⏳")
                return True
            title, due = parsed
            if due.timestamp() < time.time():
                self.reply_ready.emit("That date has already passed 🤔 Want to give me a later one?")
                return True
            did = db.add_deadline(title, due.timestamp())
            self.last_item = ("deadline", did, title)
            pet._dl_checked = 0  # refresh the badge now
            self.reply_ready.emit(f"⏳ Added deadline: {title}, due {due:%a %b %d at %H:%M} "
                                  f"({insights.countdown(due.timestamp())} from now). "
                                  f"I'll warn you 24h, 3h and 1h before. When you're done, just tell me "
                                  f"“I submitted {title}” 🎉")
            return True
        manual = insights.parse_manual_application(text)
        if manual:
            company, role = manual
            db.add_job(company, role or "a role", "", "", source="manual")
            pet.bridge.event.emit("celebrate", None)
            n = len(db.jobs(time.time() - 7 * 86400))
            self.reply_ready.emit(f"💼 Logged: {role or 'a role'} at {company}! That's #{n} this week. Fingers crossed 🤞")
            return True
        from .memory import QUESTION
        if QUESTION.search(low):
            self._start_typing()
            mem, ai = self.pet.scheduler.memory, self.pet.scheduler.ai_ok
            threading.Thread(target=lambda: self.reply_ready.emit(mem.answer(text, ai)), daemon=True).start()
            return True
        if "where was i" in low or "what was i doing" in low:
            ctx = pet.watcher.break_context or insights.where_was_i(db, cfg)
            self.reply_ready.emit(f"📍 {ctx}")
            return True
        if "standup" in low or "stand-up" in low or "stand up" in low:
            self._standup()
            return True
        if low in ("my week", "weekly card", "week card", "share my week") or "weekly card" in low:
            pet.make_weekly_card()
            self.reply_ready.emit("🖼 Made your weekly card! It's open now, and saved in Documents → Mochi Reports.")
            return True
        if low in ("jobs", "my applications", "job applications", "applications") or "job tracker" in low:
            pet.open_jobs()
            n = len(db.jobs(time.time() - 7 * 86400))
            self.reply_ready.emit(f"💼 Opened your job tracker. {n} application{'s' if n != 1 else ''} in the last 7 days!")
            return True
        if any(k in low for k in ("study time", "course time", "how much did i study", "study tracker")):
            self.reply_ready.emit(pet.study_summary())
            return True
        return False

    def _standup(self):
        db, cfg = self.pet.db, self.pet.cfg
        notes = insights.standup_fallback(db, cfg)
        if not self.pet.scheduler.ai_ok:
            self._copy_next = True
            self.reply_ready.emit(notes + "\n\n📋 Copied to your clipboard.")
            return
        self._start_typing()

        def work():
            prompt = f"""Rewrite these work notes as a short, natural daily standup update the person can paste into
Slack. Keep the three sections exactly: "Yesterday:", "Today:", "Blockers:", each with 1-3 bullet points using "•".
Be specific, merge duplicates, no extra commentary.

{notes}"""
            try:
                out = self.pet.brain.generate(prompt, timeout=90).strip()
            except Exception:
                out = ""
            self._copy_next = True
            self.reply_ready.emit((out or notes) + "\n\n📋 Copied to your clipboard.")
        threading.Thread(target=work, daemon=True).start()

    def _handle_reminder(self, text: str):
        parsed = timeparse.parse(text)
        if parsed:
            self.reply_ready.emit(self.pet.create_reminder(*parsed))
            self.last_item = getattr(self.pet, "last_created", None)
            return
        if not self.pet.scheduler.ai_ok:
            self.reply_ready.emit("When should I remind you? Try “tomorrow at 3pm” or “in 30 minutes” 🕒")
            return
        self._start_typing()

        def work():
            res = self.pet.brain.parse_reminder(text, datetime.now())
            self.reply_ready.emit(self.pet.create_reminder(*res) if res else
                                  "Hmm, I couldn't find a time in that. Try “friday 3pm” or “in 20 minutes” 🕒")
        threading.Thread(target=work, daemon=True).start()

    def _think(self, question: str):
        cfg, db = self.pet.cfg, self.pet.db
        now = datetime.now()
        q = question.lower()
        # Small local models get confused by big prompts, so only include what this question needs.
        about_day = re.search(r"\b(today|day|focus|work(ed)?|did i|doing|productive|distract|time|hours?|study|"
                              r"progress|streak|yesterday|morning|afternoon|week)\b", q)
        try:
            st = report.compute_stats(db, cfg, now)
            quick = (f"Today so far: {report.fmt_dur(st['focus'])} focused out of {report.fmt_dur(st['active'])} "
                     f"at the computer, {report.fmt_dur(st['distraction'])} distracted.")
            day = report.stats_as_text(st) if about_day else quick
        except Exception:
            day = "(no activity data yet)"
        tasks = "\n".join(
            f"- {'deadline' if k == 'deadline' else 'reminder'}: {t} — {datetime.fromtimestamp(d):%a %b %d %H:%M} "
            f"({insights.countdown(d)} left)" for k, _i, t, d in sorted(self._open_tasks(), key=lambda i: i[3])[:8]
        ) or "(none)"
        jobs = db.jobs(time.time() - 14 * 86400)
        jobs_txt = ", ".join(f"{j['role']} at {j['company']}" for j in jobs[:6]) or "(none)"
        turns = self.history[-7:-1]
        convo = "\n".join(f"{'Human' if w == 'user' else 'Mochi'}: {t[:300]}" for w, t in turns) or "(this is the first message)"
        lvl, name, *_ = progress.progress(self.pet.watcher.xp_min)

        system = f"""You are Mochi, {skins.get(self.pet.skin)["describe"]}, living on the user's Mac.
You see what apps they use (privately, on this computer only) and cheer them on. Warm, playful, honest, brief.
You are level {lvl} ({name}). It is {now:%A %b %d, %H:%M}.

RULES
1. Reply to the human's LATEST message. Use the conversation for context (e.g. what "it" refers to).
2. Never repeat or paraphrase your previous replies. Don't recap their day unless they ask about it.
3. You cannot change anything yourself. NEVER say you added, removed, scheduled or marked something.
   The app does that when the human uses these phrases, so tell them the phrase if they want an action:
   - add a reminder: "remind me to <task> <time>"   (e.g. "remind me to call mom at 6pm")
   - add a deadline: "<thing> due <day/time>"        (e.g. "MATH 309 final due Dec 12 9am")
   - finish one: "I submitted <task>" / "done with <task>"
   - delete one: "remove <task>"
   - see the list: "what's coming up?"
   - log a job application: "applied to <company> for <role>"
   If the human seems to want one of these actions, start your reply with "Try saying:" and the phrase.
4. Only use the facts below. If they don't answer the question, say you don't know.
5. Under 60 words. Plain text, no markdown, no lists, no actions in asterisks. At most one emoji."""
        prompt = f"""FACTS
{day}
Open reminders and deadlines:
{tasks}
Job applications (last 2 weeks): {jobs_txt}
Currently using: {self.pet.watcher.current_app or 'unknown'}

CONVERSATION
{convo}

Human: {question}
Mochi:"""
        try:
            ans = self.pet.brain.generate(prompt, system=system, timeout=120).strip().strip('"')
            ans = re.sub(r"^\s*mochi:\s*", "", ans, flags=re.I)
        except Exception:
            ans = ""
        self.reply_ready.emit(ans or "Oops, my brain got tangled 🍡 Try asking again?")

    # ------------------------------------------------------------ macOS bits
    def _mac_setup(self):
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
            win.setCollectionBehavior_(1 | 256)
        except Exception:
            pass
