"""Smart helpers that turn raw activity into something useful.

Everything here is plain Python over the local database, so it works without the AI
(the AI only makes some of the wording nicer) and is easy to unit-test.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlparse

from . import report, timeparse
from .brain import rule_category

# ---------------------------------------------------------------- deadlines
_DUE = re.compile(r"\b(?:is\s+)?due\b(?:\s+(?:on|by|at|for))?", re.I)
# "add a deadline for", "set deadline:", "new deadline -", "deadline for"... anywhere in the message
_DEADLINE_CMD = re.compile(r"\b(?:please\s+|pls\s+|can you\s+|could you\s+)?(?:add|set|create|make|put|save)?\s*"
                           r"(?:me\s+)?(?:a|an|the|new|my)?\s*deadline\s*(?:for|of|:|-)?\s*", re.I)
_SPLIT = re.compile(r"\s+(?:is\s+)?(?:on|by|before)\s+(?=\S)", re.I)
_ORD = r"(?:st|nd|rd|th)?"
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MONTH_RE = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_TIME_WORDS = re.compile(
    r"\b\d{1,2}(:\d{2})?\s*(am|pm)\b|\b\d{1,2}:\d{2}\b|\b(on|at|by|in|this|next|the|of)\b|"
    r"\b(today|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
    rf"\b{_MONTH_RE}\s+\d{{1,2}}{_ORD}\b|\b\d{{1,2}}{_ORD}\s+(of\s+)?{_MONTH_RE}|\b\d{{1,2}}(st|nd|rd|th)\b|"
    r"\b\d{1,2}/\d{1,2}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d+\s*(minutes?|mins?|hours?|days?)\b", re.I)


def parse_deadline(text: str, now: datetime | None = None):
    """Understands things like:
    'CMPT 410 A2 due Friday 11:59pm' · 'deadline: thesis draft dec 14 5pm' · '309 HW due tonight'
    'add a deadline for math 309 final on 20th Dec' · 'MATH 309 final on 20th. Add a deadline'
    -> (title, datetime). A date without a time means 11:59pm that day."""
    now = now or datetime.now()
    body = re.sub(r"\s+", " ", _DEADLINE_CMD.sub(" ", text)).strip(" .,:;-!")
    m = _DUE.search(body)
    if m:
        title, when = body[:m.start()], body[m.end():]
    else:
        sp = _SPLIT.search(body)
        title, when = (body[:sp.start()], body[sp.end():]) if sp else ("", body)
    when = when.strip(" .,")
    explicit_time = re.search(r"\b\d{1,2}(:\d{2})?\s*(am|pm)\b|\b\d{1,2}:\d{2}\b|\bnoon\b|\bmidnight\b", when, re.I)
    due = _parse_date(when, now)
    if due is None:
        t = timeparse.parse(when, now)
        if not t:
            return None
        due = t[1]
        if not explicit_time and re.search(r"\b(tonight|today|tomorrow|monday|tuesday|wednesday|thursday|friday|"
                                          r"saturday|sunday)\b", when, re.I):
            due = due.replace(hour=23, minute=59)  # "due tonight/friday" means end of that day
    if not title.strip():  # title is whatever isn't a date or time word
        title = _TIME_WORDS.sub(" ", body)
    title = re.sub(r"\s{2,}", " ", title).strip(" ,:;.-")
    title = re.sub(r"\b(is|on|by|for|the)$", "", title, flags=re.I).strip(" ,:;.-")
    title = re.sub(r"\b([a-z]{2,5})\s?(\d{3}[a-z]?)\b", lambda g: f"{g.group(1).upper()} {g.group(2).upper()}",
                   title)  # "math 309" -> "MATH 309"
    return (title[:1].upper() + title[1:] if title else "Deadline"), due


def _with_time(base: datetime, rest: str) -> datetime:
    """Apply a time like '5pm' / '17:30' found in `rest` to the date in `base` (default 11:59pm)."""
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b|\b(noon|midnight)\b", rest, re.I)
    if not m:
        return base.replace(hour=23, minute=59)
    if m.group(6):
        return base.replace(hour=12 if m.group(6).lower() == "noon" else 23, minute=0 if m.group(6).lower() == "noon" else 59)
    if m.group(1):
        h, mi = int(m.group(1)) % 12, int(m.group(2) or 0)
        if m.group(3).lower() == "pm":
            h += 12
    else:
        h, mi = int(m.group(4)), int(m.group(5))
    return base.replace(hour=min(h, 23), minute=min(mi, 59))


def _parse_date(text: str, now: datetime) -> datetime | None:
    """Calendar dates: 'dec 20', '20th dec', '20 december', 'the 20th', '12/20', '2026-12-20'."""
    year = now.year
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = (re.search(rf"\b{_MONTH_RE}\s+(\d{{1,2}}){_ORD}\b", text, re.I)
             or re.search(rf"\b(\d{{1,2}}){_ORD}\s+(?:of\s+)?{_MONTH_RE}", text, re.I))
        if m:
            g = m.groups()
            mon_word, day_txt = (g[0], g[1]) if not g[0].isdigit() else (g[1], g[0])
            mo, d = _MONTHS[mon_word.lower()[:3]], int(day_txt)
        else:
            m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", text)          # 12/20 (month/day)
            if m:
                mo, d = int(m.group(1)), int(m.group(2))
            else:
                m = re.search(r"\b(?:the\s+)?(\d{1,2})(st|nd|rd|th)\b", text, re.I)  # 'the 20th'
                if not m:
                    return None
                d, mo = int(m.group(1)), now.month
                if d < now.day:
                    mo = now.month % 12 + 1
                    year += 1 if mo == 1 else 0
        y = year + (1 if (mo, d) < (now.month, now.day) and year == now.year else 0)
    try:
        base = datetime(y, mo, d)
    except ValueError:
        return None
    return _with_time(base, text[:m.start()] + " " + text[m.end():])


def countdown(due_ts: float, now: float | None = None) -> str:
    left = due_ts - (now if now is not None else datetime.now().timestamp())
    if left <= 0:
        return "overdue"
    d, rem = divmod(int(left), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m"


# ------------------------------------------------------------ job applications
JOB_SITES = {
    "myworkdayjobs": "Workday", "workday": "Workday", "greenhouse.io": "Greenhouse", "lever.co": "Lever",
    "linkedin.com/jobs": "LinkedIn", "indeed.com": "Indeed", "glassdoor": "Glassdoor",
    "joinhandshake": "Handshake", "wellfound": "Wellfound", "ashbyhq": "Ashby", "smartrecruiters": "SmartRecruiters",
    "icims": "iCIMS", "jobvite": "Jobvite", "bamboohr": "BambooHR", "taleo": "Taleo", "successfactors": "SuccessFactors",
}
SUBMITTED = re.compile(
    r"thank(s| you) for (your )?(applying|application|interest)|application (has been |was )?"
    r"(submitted|received|sent|complete)|successfully (submitted|applied)|you('ve| have) applied|"
    r"we('ve| have) received your application|your application is (on its way|in)", re.I)


def job_site(title: str, url: str) -> str | None:
    hay = f"{title} {url}".lower()
    for key, name in JOB_SITES.items():
        if key in hay:
            return name
    return None


def looks_submitted(text: str) -> bool:
    return bool(text and SUBMITTED.search(text))


_TITLE_SPLIT = re.compile(r"\s+[|\-–—@]\s+|\s+at\s+", re.I)
_NOISE = {"workday", "greenhouse", "lever", "linkedin", "indeed", "glassdoor", "handshake", "jobs", "careers",
          "job application", "apply", "application", "home", "job details", "wellfound", "ashby"}


_ROLE_LEAD = re.compile(r"^(job application for|application for|apply for|apply to|apply:)\s+", re.I)


def guess_company_role(title: str, url: str, site: str = "") -> tuple[str, str]:
    """Best-effort guess from the tab title and URL, e.g.
    'Software Engineer Intern - Acme | Greenhouse' -> ('Acme', 'Software Engineer Intern')."""
    parts = [p.strip() for p in _TITLE_SPLIT.split(title or "") if p.strip()]
    parts = [p for p in parts if p.lower() not in _NOISE and not p.lower().endswith(" careers")]
    if site == "Lever" and len(parts) > 1:  # Lever titles are "Company - Role"
        parts = [parts[1], parts[0]] + parts[2:]
    role = _ROLE_LEAD.sub("", parts[0]) if parts else ""
    company = parts[1] if len(parts) > 1 else ""
    if not company and url:
        host = urlparse(url if "://" in url else "https://" + url)
        bits = [b for b in (host.hostname or "").split(".") if b not in ("www", "jobs", "careers", "boards", "apply",
                                                                          "com", "io", "co", "ca", "net", "org")]
        path = [b for b in host.path.split("/") if b]
        if "greenhouse" in (host.hostname or "") or "lever" in (host.hostname or "") or "ashbyhq" in (host.hostname or ""):
            company = path[0] if path else ""
        elif "myworkdayjobs" in (host.hostname or ""):
            company = bits[0] if bits else ""
        elif bits:
            company = bits[0]
    def clean(x):
        return re.sub(r"\s+", " ", x.replace("-", " ") if " " not in x else x).strip(" -|·")[:80]
    company = clean(company)
    return (company.title() if company.islower() else company), clean(role)


_APPLIED = re.compile(r"^\s*(?:i\s+)?(?:just\s+)?applied\s+(?:to|at|for)\s+(.+)$", re.I)


def parse_manual_application(text: str):
    """'applied to Google for SWE intern' / 'I applied at Shopify - Backend Developer' -> (company, role)."""
    m = _APPLIED.match(text)
    if not m:
        return None
    rest = m.group(1).strip(" .!")
    for sep in (" for ", " as ", " - ", " – ", ", ", " — "):
        if sep in rest:
            a, b = rest.split(sep, 1)
            return a.strip(), b.strip()
    return rest, ""


# -------------------------------------------------------------------- courses
COURSE = re.compile(r"(?<![A-Z])([A-Z]{2,5})[\s\-_]?(\d{3}[A-Z]?)(?![0-9])")


def find_courses(text: str, prefixes: list[str]) -> list[str]:
    ok = {p.upper() for p in prefixes}
    return sorted({f"{a} {b}" for a, b in COURSE.findall(text or "") if a in ok})


def course_time(db, cfg, start_ts: float, end_ts: float) -> list[tuple[str, float]]:
    """Seconds per course code seen in window titles, URLs or activity summaries."""
    prefixes = cfg.get("course_prefixes", [])
    totals: defaultdict[str, float] = defaultdict(float)
    for s in db.samples_between(start_ts, end_ts):
        if s["idle"] or s["private"]:
            continue
        hay = f"{s['title'] or ''} {(s['url'] or '').replace('%20', ' ')}".upper()
        for c in find_courses(hay, prefixes):
            totals[c] += s["dur"]
    for a in db.activities_between(start_ts, end_ts):
        found = find_courses(f"{a['summary']} {a['project']}".upper(), prefixes)
        for c in found:
            if totals.get(c, 0) < 60:  # only fill gaps; don't double count
                totals[c] += (a["end_ts"] - a["start_ts"]) * 0.5
    return sorted(totals.items(), key=lambda kv: -kv[1])


# ---------------------------------------------------------------- weekly stats
def week_summary(db, cfg, end: datetime | None = None, days: int = 7) -> dict:
    end = end or datetime.now()
    goal = cfg.get("daily_goal_min", 120) * 60
    per_day = []
    for i in range(days - 1, -1, -1):
        day = end - timedelta(days=i)
        st = report.compute_stats(db, cfg, day)
        per_day.append((day.strftime("%a"), st["focus"], st["active"], st["distraction"], st["best_streak"]))
    streak = 0
    for idx, row in enumerate(reversed(per_day)):
        if row[1] >= goal:
            streak += 1
        elif idx == 0:
            continue  # today isn't over yet, so it can't break the streak
        else:
            break
    start_ts = (end - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    projects: Counter[str] = Counter()
    for a in db.activities_between(start_ts, end.timestamp() + 1):
        if a["project"] and a["category"] in ("Deep work", "Learning"):
            projects[a["project"]] += a["end_ts"] - a["start_ts"]
    best = max(per_day, key=lambda d: d[1])
    return {
        "days": per_day,
        "focus": sum(d[1] for d in per_day),
        "active": sum(d[2] for d in per_day),
        "distraction": sum(d[3] for d in per_day),
        "best_day": best[0] if best[1] > 0 else "-",
        "best_streak": max(d[4] for d in per_day),
        "goal_streak": streak,
        "goal_min": cfg.get("daily_goal_min", 120),
        "projects": [p for p, _ in projects.most_common(3)],
        "courses": course_time(db, cfg, start_ts, end.timestamp() + 1)[:4],
        "jobs": len(db.jobs(start_ts)),
    }


# ------------------------------------------------------- where was I / standup
def where_was_i(db, cfg, before_ts: float | None = None) -> str:
    """What you were doing just before your last break (or right now)."""
    before_ts = before_ts or datetime.now().timestamp()
    acts = db.q("SELECT * FROM activities WHERE end_ts<=? AND category NOT IN ('Away') "
                "ORDER BY end_ts DESC LIMIT 3", (before_ts + 1,))
    last = db.q("SELECT * FROM samples WHERE ts<=? AND idle=0 AND private=0 ORDER BY ts DESC LIMIT 1", (before_ts,))
    bits = []
    if last:
        s = last[0]
        where = s["title"] or s["app"] or "something"
        bits.append(f"You were in {s['app']}: “{where[:70]}”")
    if acts:
        bits.append(f"Before that: {acts[0]['summary']}")
    return ". ".join(bits) + "." if bits else "I don't have anything from before your break yet."


def standup_fallback(db, cfg, now: datetime | None = None) -> str:
    now = now or datetime.now()
    def day_lines(day):
        s, e = report.day_bounds(day)
        seen, out = set(), []
        for a in db.activities_between(s, e):
            if a["category"] in ("Away", "Distraction") or a["summary"] in seen:
                continue
            seen.add(a["summary"])
            out.append(a["summary"])
        return out[-5:]
    y = day_lines(now - timedelta(days=1))
    t = day_lines(now)
    upcoming = [d["title"] for d in db.open_deadlines(3)]
    lines = ["Yesterday:"] + [f"• {x}" for x in (y or ["(nothing recorded)"])]
    lines += ["Today:"] + [f"• {x}" for x in (t or ["Planning my day"])]
    if upcoming:
        lines += [f"• Working toward: {', '.join(upcoming)}"]
    lines += ["Blockers:", "• None so far"]
    return "\n".join(lines)


def briefing(db, cfg, now: datetime | None = None) -> str:
    """Good-morning summary: yesterday, today's reminders, closest deadlines."""
    now = now or datetime.now()
    y = report.compute_stats(db, cfg, now - timedelta(days=1))
    parts = []
    hello = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"
    if y["active"] > 300:
        parts.append(f"{hello}! Yesterday you focused {report.fmt_dur(y['focus'])}"
                     + (f", mostly on {y['timeline'][-1][3]}" if y["timeline"] and y["timeline"][-1][3] else "") + ".")
    else:
        parts.append(f"{hello}! Let's make today a good one.")
    s, e = report.day_bounds(now)
    rem = [r for r in db.reminders_between(s, e) if not r["done"] and r["due_ts"] > now.timestamp()]
    if rem:
        parts.append("Today: " + ", ".join(f"{r['text']} at {datetime.fromtimestamp(r['due_ts']):%H:%M}"
                                           for r in rem[:3]) + ".")
    dls = [d for d in db.open_deadlines(3)]
    if dls:
        parts.append("Deadlines: " + ", ".join(f"{d['title']} in {countdown(d['due_ts'], now.timestamp())}"
                                               for d in dls) + ".")
    return " ".join(parts)


# -------------------------------------------------------------- tab hopping
class SwitchCounter:
    """Counts app switches in a sliding window (for the tab-hopping nudge)."""

    def __init__(self, window_sec=600):
        self.window = window_sec
        self.events: list[float] = []
        self.last_app = None

    def add(self, ts: float, app: str) -> int:
        if app and self.last_app and app != self.last_app:
            self.events.append(ts)
        if app:
            self.last_app = app
        cutoff = ts - self.window
        while self.events and self.events[0] < cutoff:
            self.events.pop(0)
        return len(self.events)


def focus_category(app, title, url, cfg) -> str:
    return rule_category(app, title, url, cfg["distracting_keywords"], cfg.get("focus_keywords", []))


# ------------------------------------------- "I submitted the quiz" -> which task?
DONE_WORDS = re.compile(r"\b(done|did it|finished|finish|completed?|submitted|submit(ted)? it|handed in|turned in|"
                        r"sent it|paid|called|took care of|check(ed)? (it )?off|mark(ed)? (it |that |as )?(done|complete))\b",
                        re.I)
REMOVE_WORDS = re.compile(r"\b(remove|delete|cancel|forget( about)?|clear|drop|get rid of|don'?t need|no longer need|"
                          r"not needed)\b", re.I)
NOT_DONE = re.compile(r"\b(need to|needs to|have to|has to|got to|gotta|will|i'?ll|gonna|going to|should|must|want to|"
                      r"plan(ning)? to|about to|trying to|try to|haven'?t|hasn'?t|didn'?t|not yet|still|almost|"
                      r"before|until|remind)\b", re.I)
TASK_WORDS = re.compile(r"\b(reminders?|deadlines?|tasks?|it|that|this|one)\b", re.I)
_STOP = {"the", "a", "an", "of", "to", "for", "my", "i", "have", "has", "it", "is", "was", "and", "on", "at", "in",
         "that", "this", "me", "pls", "please", "from", "reminder", "reminders", "deadline", "deadlines", "mean",
         "just", "already", "now", "remove", "delete", "done", "with", "submitted", "finished", "completed", "task"}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and (len(t) > 1 or t.isdigit())}


def task_intent(text: str) -> str | None:
    """'done' (finished it), 'remove' (don't need it) or None."""
    if REMOVE_WORDS.search(text):
        return "done" if DONE_WORDS.search(text) else "remove"
    if DONE_WORDS.search(text):
        return "done"
    return None


def match_tasks(text: str, items: list[tuple]) -> list[tuple]:
    """Best matches among (kind, id, title, due_ts) items by shared words.
    'I submitted the quiz of 322' matches 'submit the quiz of 322' via 'quiz' and '322'."""
    words = _tokens(text)
    if not words:
        return []
    scored = []
    for item in items:
        mine = _tokens(item[2])
        score: float = len(words & mine)
        # loose match on word stems: "submitted" ~ "submit", "presentations" ~ "presentation"
        score += 0.5 * sum(1 for w in words for m in mine if w != m and len(w) >= 4 and len(m) >= 4 and w[:4] == m[:4])
        if score:
            scored.append((score, item))
    if not scored:
        return []
    top = max(s for s, _ in scored)
    return [item for s, item in scored if s == top]
