"""Local SQLite storage. One file, on your Mac, readable only by your user.

What Mochi saw on screen (window titles, URLs, screen text, activity summaries, history search
text) is encrypted per field before it's written (see crypto.py), and decrypted transparently
by the row factory, so the rest of the app reads plain dicts."""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

try:
    from . import crypto
except Exception:  # cryptography missing: keep working unencrypted (doctor reports it)
    crypto = None  # type: ignore[assignment]

ENCRYPTED = {"title", "url", "ocr", "summary", "project", "doc"}


def _enc(v):
    return crypto.enc(v) if crypto else v


def _row_factory(cursor, row):
    out = {}
    for (name, *_), value in zip(cursor.description, row):
        out[name] = crypto.dec(value) if crypto and name in ENCRYPTED else value
    return out

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    dur REAL NOT NULL,
    app TEXT, title TEXT, url TEXT,
    ocr TEXT,               -- wiped once summarized
    idle INTEGER DEFAULT 0,
    private INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS samples_ts ON samples(ts);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY,
    start_ts REAL, end_ts REAL,
    summary TEXT, category TEXT, project TEXT, focus INTEGER
);
CREATE INDEX IF NOT EXISTS activities_ts ON activities(start_ts);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    due_ts REAL NOT NULL,
    created_ts REAL,
    heads_up INTEGER DEFAULT 0,
    notified INTEGER DEFAULT 0,
    done INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    due_ts REAL NOT NULL,
    created_ts REAL,
    done INTEGER DEFAULT 0,
    warned INTEGER DEFAULT 0      -- bit flags: 1 = 24h, 2 = 3h, 4 = 1h warning sent
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    company TEXT, role TEXT, site TEXT, url TEXT,
    status TEXT DEFAULT 'Applied',
    source TEXT DEFAULT 'auto'    -- auto = detected on screen, manual = told Mochi
);
CREATE TABLE IF NOT EXISTS reports (
    day TEXT PRIMARY KEY,
    path TEXT, created_ts REAL
);
"""


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self._open()

    def _open(self):
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = _row_factory
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def q(self, sql: str, args: tuple = ()) -> list:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # ---- samples -------------------------------------------------------
    def add_sample(self, ts, dur, app, title, url, ocr, idle=False, private=False):
        self.x(
            "INSERT INTO samples(ts,dur,app,title,url,ocr,idle,private) VALUES (?,?,?,?,?,?,?,?)",
            (ts, dur, app, _enc(title), _enc(url), _enc(ocr), int(idle), int(private)),
        )

    def samples_between(self, start, end):
        return self.q("SELECT * FROM samples WHERE ts>=? AND ts<? ORDER BY ts", (start, end))

    def wipe_ocr_before(self, ts):
        self.x("UPDATE samples SET ocr=NULL WHERE ts<?", (ts,))

    # ---- activities ----------------------------------------------------
    def add_activity(self, start, end, summary, category, project, focus):
        self.x(
            "INSERT INTO activities(start_ts,end_ts,summary,category,project,focus) VALUES (?,?,?,?,?,?)",
            (start, end, _enc(summary), category, _enc(project), focus),
        )

    def last_activity_end(self):
        r = self.q("SELECT MAX(end_ts) AS m FROM activities")
        return r[0]["m"] if r and r[0]["m"] else None

    def activities_between(self, start, end):
        return self.q(
            "SELECT * FROM activities WHERE start_ts>=? AND start_ts<? ORDER BY start_ts", (start, end)
        )

    # ---- reminders -----------------------------------------------------
    def add_reminder(self, text, due_ts):
        return self.x(
            "INSERT INTO reminders(text,due_ts,created_ts) VALUES (?,?,?)", (text, due_ts, time.time())
        )

    def upcoming_reminders(self, limit=10):
        return self.q(
            "SELECT * FROM reminders WHERE done=0 AND due_ts>=? ORDER BY due_ts LIMIT ?",
            (time.time() - 3600, limit),
        )

    def open_reminders(self, limit=30):
        """Not done yet, including ones that went off in the last 2 days."""
        return self.q("SELECT * FROM reminders WHERE done=0 AND due_ts>=? ORDER BY due_ts LIMIT ?",
                      (time.time() - 2 * 86400, limit))

    def delete_reminder(self, rid):
        self.x("DELETE FROM reminders WHERE id=?", (rid,))

    def reminders_between(self, start, end):
        return self.q("SELECT * FROM reminders WHERE due_ts>=? AND due_ts<? ORDER BY due_ts", (start, end))

    def mark_reminder(self, rid, field):
        assert field in ("heads_up", "notified", "done")
        self.x(f"UPDATE reminders SET {field}=1 WHERE id=?", (rid,))

    # ---- small key/value store (XP etc.) ---------------------------------
    def get_meta(self, key, default=None):
        r = self.q("SELECT value FROM meta WHERE key=?", (key,))
        return r[0]["value"] if r else default

    def set_meta(self, key, value):
        self.x("INSERT OR REPLACE INTO meta(key,value) VALUES (?,?)", (key, str(value)))

    def latest_activity(self):
        r = self.q("SELECT * FROM activities WHERE category!='Away' ORDER BY end_ts DESC LIMIT 1")
        return r[0] if r else None

    # ---- deadlines ---------------------------------------------------------
    def add_deadline(self, title, due_ts):
        return self.x("INSERT INTO deadlines(title,due_ts,created_ts) VALUES (?,?,?)", (title, due_ts, time.time()))

    def open_deadlines(self, limit=20):
        return self.q("SELECT * FROM deadlines WHERE done=0 ORDER BY due_ts LIMIT ?", (limit,))

    def finish_deadline(self, did):
        self.x("UPDATE deadlines SET done=1 WHERE id=?", (did,))

    def delete_deadline(self, did):
        self.x("DELETE FROM deadlines WHERE id=?", (did,))

    def set_deadline_warned(self, did, flags):
        self.x("UPDATE deadlines SET warned=? WHERE id=?", (flags, did))

    # ---- job applications --------------------------------------------------
    def add_job(self, company, role, site="", url="", source="auto", ts=None):
        return self.x("INSERT INTO jobs(ts,company,role,site,url,source) VALUES (?,?,?,?,?,?)",
                      (ts or time.time(), company, role, site, url, source))

    def recent_job(self, company, role, within_sec=86400):
        r = self.q("SELECT id FROM jobs WHERE lower(company)=lower(?) AND lower(role)=lower(?) AND ts>=?",
                   (company, role, time.time() - within_sec))
        return bool(r)

    def jobs(self, since_ts=0):
        return self.q("SELECT * FROM jobs WHERE ts>=? ORDER BY ts DESC", (since_ts,))

    def set_job_status(self, jid, status):
        self.x("UPDATE jobs SET status=? WHERE id=?", (status, jid))

    # ---- one-time migration: encrypt history saved by older versions -------
    def migrate_encryption(self, batch=2000):
        if not crypto or self.get_meta("encrypted_v1") == "1":
            return 0
        done = 0
        for table, cols in (("samples", ("title", "url", "ocr")), ("activities", ("summary", "project"))):
            last_id = 0
            while True:
                with self.lock:
                    rows = self.conn.execute(
                        f"SELECT id, {', '.join(cols)} FROM {table} WHERE id>? ORDER BY id LIMIT ?",
                        (last_id, batch)).fetchall()
                if not rows:
                    break
                # the row factory already decrypted these, so re-encrypting is idempotent
                updates = [tuple(_enc(r[c]) for c in cols) + (r["id"],) for r in rows]
                with self.lock:
                    self.conn.executemany(
                        f"UPDATE {table} SET {', '.join(c + '=?' for c in cols)} WHERE id=?", updates)
                    self.conn.commit()
                last_id = rows[-1]["id"]
                done += len(rows)
        self.set_meta("encrypted_v1", "1")
        return done

    # ---- reports & housekeeping -----------------------------------------
    def report_exists(self, day):
        return bool(self.q("SELECT 1 FROM reports WHERE day=?", (day,)))

    def save_report(self, day, path):
        self.x("INSERT OR REPLACE INTO reports(day,path,created_ts) VALUES (?,?,?)", (day, str(path), time.time()))

    def prune(self, keep_days):
        cutoff = time.time() - keep_days * 86400
        self.x("DELETE FROM samples WHERE ts<?", (cutoff,))
        self.x("DELETE FROM activities WHERE end_ts<?", (cutoff,))
        try:
            self.x("DELETE FROM memory WHERE end_ts<?", (cutoff,))
        except sqlite3.OperationalError:
            pass  # memory table not created yet

    def wipe_everything(self):
        with self.lock:
            self.conn.close()
            for suffix in ("", "-wal", "-shm", "-journal"):
                p = Path(str(self.path) + suffix)
                if p.exists():
                    p.unlink()
            self._open()
