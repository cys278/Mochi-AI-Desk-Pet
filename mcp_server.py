#!/usr/bin/env python3
"""Mochi MCP server: lets AI assistants (Claude Desktop, Cursor, or any MCP client) ask about your work.

Zero dependencies, so it runs on the same Python 3.9 as Mochi: JSON-RPC 2.0 over stdio, per the
Model Context Protocol spec. Tested against the official MCP Python SDK client (tests/test_mcp.py).

Privacy: this server never opens a network connection. But whatever it returns becomes part of your
conversation with the AI app that asked, and a cloud assistant sends that to its provider. So by
default it shares summaries only (no raw window titles, URLs or screen text); set
"mcp_detail": "full" in ~/.mochi/config.json to include window titles in history search.

Run:  ~/.mochi/venv/bin/python ~/.mochi/app/mcp_server.py      (your MCP client starts it for you)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mochi import config, insights, progress, report, timeparse  # noqa: E402
from mochi.brain import Brain  # noqa: E402
from mochi.db import DB  # noqa: E402
from mochi.memory import Memory  # noqa: E402

SERVER_INFO = {"name": "mochi", "title": "Mochi desk pet", "version": "1.0.0"}
SUPPORTED_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
INSTRUCTIONS = ("Mochi is the user's private desk pet that tracks their focus on this Mac. Use these tools to "
                "answer questions about what they worked on, their focus, deadlines, reminders, study time and job "
                "applications, and to add or complete reminders and deadlines.")

READ = {"readOnlyHint": True, "openWorldHint": False}
WRITE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}

TOOLS: list[dict] = [
    {"name": "get_day_summary", "title": "Day summary",
     "description": "Focus time, distractions, time by category, top apps and a timeline of what the user did on a day.",
     "inputSchema": {"type": "object", "properties": {
         "date": {"type": "string", "description": "YYYY-MM-DD; defaults to today"}}},
     "annotations": READ},
    {"name": "get_week_summary", "title": "Week summary",
     "description": "Focus per day for the last 7 days, goal streak, best day, top projects, study time per course, "
                    "job applications count and Mochi's level.",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": READ},
    {"name": "search_history", "title": "Search work history",
     "description": "Semantic + keyword search over the last 30 days of activity, e.g. 'when did I work on the VLAN "
                    "lab' or 'qt plugin error'. Returns matching moments with dates.",
     "inputSchema": {"type": "object", "required": ["query"], "properties": {
         "query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5}}},
     "annotations": READ},
    {"name": "list_tasks", "title": "Reminders and deadlines",
     "description": "Open reminders and deadlines with due dates and countdowns.",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": READ},
    {"name": "get_standup", "title": "Standup notes",
     "description": "Yesterday / Today / Blockers notes built from the user's real activity.",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": READ},
    {"name": "list_job_applications", "title": "Job applications",
     "description": "Job applications Mochi logged (company, role, site, date).",
     "inputSchema": {"type": "object", "properties": {
         "days": {"type": "integer", "minimum": 1, "maximum": 365, "default": 30}}}, "annotations": READ},
    {"name": "get_study_time", "title": "Study time per course",
     "description": "Time spent per course code (e.g. MATH 309) based on window titles.",
     "inputSchema": {"type": "object", "properties": {
         "days": {"type": "integer", "minimum": 1, "maximum": 30, "default": 7}}}, "annotations": READ},
    {"name": "add_reminder", "title": "Add a reminder",
     "description": "Add a reminder Mochi will announce on the Mac. Natural language, e.g. "
                    "'call mom at 6pm' or 'stretch in 30 minutes'.",
     "inputSchema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
     "annotations": WRITE},
    {"name": "add_deadline", "title": "Add a deadline",
     "description": "Add a deadline with countdown and warnings, e.g. 'MATH 309 final due Dec 20 9am'.",
     "inputSchema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
     "annotations": WRITE},
    {"name": "complete_task", "title": "Complete a reminder or deadline",
     "description": "Mark the open reminder or deadline that best matches the description as done.",
     "inputSchema": {"type": "object", "required": ["description"], "properties": {
         "description": {"type": "string"}}}, "annotations": WRITE},
]


class MochiTools:
    def __init__(self, db_path: Path, use_ai: bool):
        self.cfg = config.load()
        self.db = DB(db_path)
        self.brain = Brain(self.cfg) if use_ai else None
        self.memory = Memory(self.db, self.brain, self.cfg)
        self.full = self.cfg.get("mcp_detail") == "full"

    def get_day_summary(self, date: str | None = None) -> str:
        day = datetime.strptime(date, "%Y-%m-%d") if date else datetime.now()
        st = report.compute_stats(self.db, self.cfg, day)
        if st["active"] < 60:
            return f"No activity recorded on {st['day']}."
        return report.stats_as_text(st)

    def get_week_summary(self) -> str:
        wk = insights.week_summary(self.db, self.cfg)
        xp = float(self.db.get_meta("xp_min", 0) or 0)
        lvl, name, *_ = progress.progress(xp)
        days = ", ".join(f"{d} {report.fmt_dur(f)}" for d, f, *_ in wk["days"])
        courses = ", ".join(f"{c} {report.fmt_dur(t)}" for c, t in wk["courses"]) or "none detected"
        return (f"Last 7 days: {report.fmt_dur(wk['focus'])} focused, {report.fmt_dur(wk['distraction'])} distracted.\n"
                f"Per day: {days}\nBest day: {wk['best_day']}. Goal streak ({wk['goal_min']} min/day): "
                f"{wk['goal_streak']} days.\nTop projects: {', '.join(wk['projects']) or 'none'}\n"
                f"Study time: {courses}\nJob applications: {wk['jobs']}\nMochi level: {lvl} ({name})")

    def search_history(self, query: str, limit: int = 5) -> str:
        self.memory.index_pending()
        hits = self.memory.search(query, k=max(1, min(int(limit), 20)))
        if not hits:
            return "No matching activity in the last 30 days."
        out = []
        for h in hits:
            doc = h["doc"] if self.full else h["doc"].split(" Windows: ")[0]
            out.append(f"- (relevance {h['score']}) {doc}")
        return "\n".join(out)

    def _tasks(self):
        return sorted([("reminder", r["id"], r["text"], r["due_ts"]) for r in self.db.open_reminders()]
                      + [("deadline", d["id"], d["title"], d["due_ts"]) for d in self.db.open_deadlines()],
                      key=lambda i: i[3])

    def list_tasks(self) -> str:
        items = self._tasks()
        if not items:
            return "No open reminders or deadlines."
        return "\n".join(f"- [{k}] {t}: {datetime.fromtimestamp(d):%a %b %d %H:%M} ({insights.countdown(d)} left)"
                         for k, _i, t, d in items)

    def get_standup(self) -> str:
        return insights.standup_fallback(self.db, self.cfg)

    def list_job_applications(self, days: int = 30) -> str:
        rows = self.db.jobs(time.time() - int(days) * 86400)
        if not rows:
            return f"No job applications logged in the last {days} days."
        return "\n".join(f"- {datetime.fromtimestamp(r['ts']):%Y-%m-%d}: {r['role']} at {r['company']}"
                         f"{' via ' + r['site'] if r['site'] else ''} ({r['status']})" for r in rows)

    def get_study_time(self, days: int = 7) -> str:
        start = (datetime.now() - timedelta(days=int(days) - 1)).replace(hour=0, minute=0, second=0).timestamp()
        rows = insights.course_time(self.db, self.cfg, start, time.time())
        return "\n".join(f"- {c}: {report.fmt_dur(t)}" for c, t in rows) or "No course codes spotted in that period."

    def add_reminder(self, text: str) -> str:
        parsed = timeparse.parse(text)
        if not parsed:
            raise ValueError("Couldn't find a time. Include one, e.g. 'at 6pm', 'tomorrow 9am' or 'in 30 minutes'.")
        task, due = parsed
        if due.timestamp() < time.time() - 60:
            raise ValueError("That time has already passed.")
        self.db.add_reminder(task, due.timestamp())
        return f"Reminder added: “{task}” at {due:%a %b %d %H:%M}. Mochi will announce it on the Mac."

    def add_deadline(self, text: str) -> str:
        parsed = insights.parse_deadline(text)
        if not parsed:
            raise ValueError("Couldn't find a date. Use e.g. 'MATH 309 final due Dec 20 9am'.")
        title, due = parsed
        if due.timestamp() < time.time():
            raise ValueError("That date has already passed.")
        self.db.add_deadline(title, due.timestamp())
        return f"Deadline added: {title}, due {due:%a %b %d %H:%M} ({insights.countdown(due.timestamp())} from now)."

    def complete_task(self, description: str) -> str:
        items = self._tasks()
        matches = insights.match_tasks(description, items)
        if not matches:
            raise ValueError("No open reminder or deadline matches that. Use list_tasks to see them.")
        if len(matches) > 1:
            raise ValueError("Several tasks match: " + "; ".join(m[2] for m in matches) + ". Be more specific.")
        kind, iid, title, _ = matches[0]
        if kind == "reminder":
            self.db.mark_reminder(iid, "done")
        else:
            self.db.finish_deadline(iid)
        return f"Marked the {kind} “{title}” as done."


class Server:
    def __init__(self, tools: MochiTools, out=sys.stdout):
        self.tools, self.out = tools, out

    def send(self, msg: dict):
        self.out.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.out.flush()

    def handle(self, msg: dict):
        method, mid = msg.get("method"), msg.get("id")
        if method is None:
            return                               # a response to us; we never send requests
        if mid is None:
            return                               # notifications (initialized, cancelled, ...) need no reply
        try:
            if method == "initialize":
                asked = (msg.get("params") or {}).get("protocolVersion")
                version = asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
                result = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self.call((msg.get("params") or {}).get("name"), (msg.get("params") or {}).get("arguments"))
            else:
                self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Unknown method {method}"}})
                return
            self.send({"jsonrpc": "2.0", "id": mid, "result": result})
        except _InvalidParams as e:
            self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": str(e)}})
        except Exception as e:  # never crash the client's session
            traceback.print_exc(file=sys.stderr)
            self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"Internal error: {e}"}})

    def call(self, name, args) -> dict:
        tool = next((t for t in TOOLS if t["name"] == name), None)
        if tool is None:
            raise _InvalidParams(f"Unknown tool: {name}")
        args = args or {}
        missing = [k for k in tool["inputSchema"].get("required", []) if k not in args]
        if missing:
            raise _InvalidParams(f"Missing argument(s): {', '.join(missing)}")
        allowed = set(tool["inputSchema"]["properties"])
        try:
            text = getattr(self.tools, name)(**{k: v for k, v in args.items() if k in allowed})
            return {"content": [{"type": "text", "text": text}], "isError": False}
        except ValueError as e:      # tool-level problems go back to the model, not as protocol errors
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}

    def serve(self, stream=sys.stdin):
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self.send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                continue
            for m in (msg if isinstance(msg, list) else [msg]):
                if isinstance(m, dict):
                    self.handle(m)


class _InvalidParams(Exception):
    pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=config.DB_PATH)
    a = ap.parse_args(argv)
    if not a.db.exists():
        print(f"Mochi's database wasn't found at {a.db}. Open Mochi first.", file=sys.stderr)
    use_ai = not os.environ.get("MOCHI_NO_AI")
    Server(MochiTools(a.db, use_ai)).serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
