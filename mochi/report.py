"""End-of-day report: numbers from the database + feedback from the local AI."""
from __future__ import annotations

import html
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from .brain import rule_category

CAT_COLORS = {
    "Deep work": "#5B8DEF", "Learning": "#8E6CEF", "Meetings": "#F2A93B", "Communication": "#46B7A8",
    "Browsing": "#9AA5B1", "Admin": "#C4B69C", "Distraction": "#E8685F", "Private": "#6E7781",
}


def day_bounds(day: datetime):
    start = datetime(day.year, day.month, day.day)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def fmt_dur(sec: float) -> str:
    m = int(round(sec / 60))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def compute_stats(db, cfg, day: datetime) -> dict:
    start, end = day_bounds(day)
    samples = db.samples_between(start, end)
    acts = db.activities_between(start, end)

    def act_for(ts):
        for a in acts:
            if a["start_ts"] <= ts < a["end_ts"] + 1:
                return a
        return None

    cat_time: defaultdict[str, float] = defaultdict(float)
    app_time: defaultdict[str, float] = defaultdict(float)
    active = idle = 0.0
    focus_run = best_run = 0.0
    last_focus_ts = None
    first_ts = last_ts = None
    for s in samples:
        if s["idle"]:
            idle += s["dur"]
            continue
        active += s["dur"]
        first_ts = first_ts or s["ts"]
        last_ts = s["ts"]
        if s["private"]:
            cat = "Private"
            app_time["Private window"] += s["dur"]
        else:
            app_time[s["app"] or "?"] += s["dur"]
            a = act_for(s["ts"])
            rule = rule_category(s["app"], s["title"], s["url"], cfg["distracting_keywords"],
                                 cfg.get("focus_keywords", []))
            # rules are reliable for known apps; the AI summary decides the vague ones
            # (e.g. a browser tab could be research or shopping)
            cat = a["category"] if a and rule in ("Browsing", "Admin") and a["category"] != "Away" else rule
        cat_time[cat] += s["dur"]
        if cat in ("Deep work", "Learning"):
            if last_focus_ts and s["ts"] - last_focus_ts <= 120:
                focus_run += s["ts"] - last_focus_ts
            else:
                focus_run = 0.0
            last_focus_ts = s["ts"]
            best_run = max(best_run, focus_run)

    reminders = db.reminders_between(start, end)
    now = datetime.now().timestamp()
    return {
        "day": day.strftime("%A, %B %d, %Y"),
        "active": active, "idle": idle,
        "first": datetime.fromtimestamp(first_ts).strftime("%H:%M") if first_ts else None,
        "last": datetime.fromtimestamp(last_ts).strftime("%H:%M") if last_ts else None,
        "categories": sorted(cat_time.items(), key=lambda kv: -kv[1]),
        "apps": sorted(app_time.items(), key=lambda kv: -kv[1])[:8],
        "focus": cat_time.get("Deep work", 0) + cat_time.get("Learning", 0),
        "distraction": cat_time.get("Distraction", 0),
        "best_streak": best_run,
        "timeline": [(datetime.fromtimestamp(a["start_ts"]).strftime("%H:%M"), a["summary"], a["category"],
                      a["project"]) for a in acts if a["category"] != "Away"],
        "done": [r["text"] for r in reminders if r["done"]],
        "missed": [r["text"] for r in reminders if not r["done"] and r["due_ts"] < now],
        "pending": [r["text"] for r in reminders if not r["done"] and r["due_ts"] >= now],
    }


def stats_as_text(st: dict) -> str:
    lines = [f"Day: {st['day']}",
             f"Active at computer: {fmt_dur(st['active'])} (from {st['first']} to {st['last']}), away: {fmt_dur(st['idle'])}",
             f"Focused work: {fmt_dur(st['focus'])}, longest focus streak: {fmt_dur(st['best_streak'])}",
             f"Distraction: {fmt_dur(st['distraction'])}",
             "Time by category: " + ", ".join(f"{c} {fmt_dur(t)}" for c, t in st["categories"]),
             "Top apps: " + ", ".join(f"{a} {fmt_dur(t)}" for a, t in st["apps"])]
    if st["done"] or st["missed"] or st["pending"]:
        lines.append(f"Planned tasks done: {st['done'] or 'none'}; missed: {st['missed'] or 'none'}; "
                     f"still upcoming today: {st['pending'] or 'none'}")
    lines.append("Timeline:")
    projects = Counter(p for *_, p in st["timeline"] if p)
    for t, summary, cat, proj in st["timeline"][-40:]:
        lines.append(f"  {t} [{cat}] {summary}" + (f" ({proj})" if proj else ""))
    if projects:
        lines.append("Projects touched: " + ", ".join(p for p, _ in projects.most_common(6)))
    return "\n".join(lines)


def fallback_feedback(st: dict) -> str:
    msg = [f"You were at your desk for {fmt_dur(st['active'])} and spent {fmt_dur(st['focus'])} in focused work."]
    if st["best_streak"] >= 25 * 60:
        msg.append(f"Your best streak was {fmt_dur(st['best_streak'])} without breaking focus. Nice!")
    if st["distraction"] >= 20 * 60:
        msg.append(f"Distractions took {fmt_dur(st['distraction'])}. Try parking those sites until after lunch tomorrow.")
    if st["missed"]:
        msg.append(f"You still have {len(st['missed'])} planned task(s) to carry over.")
    msg.append("Tomorrow: pick your single most important task and start with it before opening chat apps.")
    return "\n\n".join(msg)


def build_html(st: dict, feedback: str) -> str:
    total = sum(t for _, t in st["categories"]) or 1
    bar = "".join(
        f'<div title="{html.escape(c)} {fmt_dur(t)}" style="width:{t / total * 100:.2f}%;background:{CAT_COLORS.get(c, "#999")}"></div>'
        for c, t in st["categories"])
    legend = "".join(
        f'<li><span class="dot" style="background:{CAT_COLORS.get(c, "#999")}"></span>{html.escape(c)} <b>{fmt_dur(t)}</b></li>'
        for c, t in st["categories"])
    apps = "".join(f"<li>{html.escape(a)} <b>{fmt_dur(t)}</b></li>" for a, t in st["apps"])
    timeline = "".join(
        f'<li><time>{t}</time><span class="dot" style="background:{CAT_COLORS.get(c, "#999")}"></span>'
        f'{html.escape(s)}{" <em>· " + html.escape(p) + "</em>" if p else ""}</li>'
        for t, s, c, p in st["timeline"]) or "<li>No activity summaries yet.</li>"
    tasks = "".join([*(f"<li>✅ {html.escape(x)}</li>" for x in st["done"]),
                     *(f"<li>⏰ {html.escape(x)} <em>(missed)</em></li>" for x in st["missed"]),
                     *(f"<li>🕒 {html.escape(x)}</li>" for x in st["pending"])]) or "<li>No planned tasks today.</li>"
    fb = "".join(f"<p>{html.escape(p)}</p>" for p in feedback.split("\n") if p.strip())
    hours = f" · {st['first']}–{st['last']}" if st["first"] else ""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Mochi · {html.escape(st['day'])}</title>
<style>
body{{font:15px/1.55 -apple-system,BlinkMacSystemFont,sans-serif;background:#FBF8F3;color:#2B2A28;max-width:760px;margin:40px auto;padding:0 20px}}
h1{{font-size:26px;margin:0}} .sub{{color:#7A746B;margin:4px 0 28px}}
.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:24px}}
.card{{background:#fff;border-radius:14px;padding:14px 16px;box-shadow:0 1px 3px #0001}}
.card b{{display:block;font-size:22px}} .card span{{color:#7A746B;font-size:13px}}
.bar{{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:8px 0 12px}}
section{{background:#fff;border-radius:14px;padding:18px 22px;margin-bottom:16px;box-shadow:0 1px 3px #0001}}
h2{{font-size:16px;margin:0 0 10px}} ul{{list-style:none;padding:0;margin:0}} li{{padding:3px 0}}
.legend{{display:flex;flex-wrap:wrap;gap:6px 18px}} .dot{{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px}}
time{{color:#7A746B;font-variant-numeric:tabular-nums;margin-right:10px}} em{{color:#7A746B}}
.feedback{{background:#FFF4E0}} .feedback p{{margin:0 0 10px}}
</style></head><body>
<h1>🍡 Mochi's daily report</h1><div class="sub">{html.escape(st['day'])}{hours}</div>
<div class="cards">
<div class="card"><b>{fmt_dur(st['active'])}</b><span>at the desk</span></div>
<div class="card"><b>{fmt_dur(st['focus'])}</b><span>focused work</span></div>
<div class="card"><b>{fmt_dur(st['best_streak'])}</b><span>best focus streak</span></div>
<div class="card"><b>{fmt_dur(st['distraction'])}</b><span>distracted</span></div>
</div>
<section class="feedback"><h2>Mochi says</h2>{fb}</section>
<section><h2>Where your time went</h2><div class="bar">{bar}</div><ul class="legend">{legend}</ul></section>
<section><h2>Planned tasks</h2><ul>{tasks}</ul></section>
<section><h2>Timeline</h2><ul>{timeline}</ul></section>
<section><h2>Top apps</h2><ul>{apps}</ul></section>
<p class="sub">Made on your Mac by Mochi. Nothing in this report left your computer.</p>
</body></html>"""


def generate(db, brain, cfg, reports_dir: Path, day: datetime | None = None, use_ai: bool = True) -> Path:
    day = day or datetime.now()
    st = compute_stats(db, cfg, day)
    feedback = (brain.coach_feedback(stats_as_text(st)) if use_ai else None) or fallback_feedback(st)
    reports_dir.mkdir(parents=True, exist_ok=True)
    path = reports_dir / f"{day:%Y-%m-%d}.html"
    path.write_text(build_html(st, feedback), encoding="utf-8")
    db.save_report(f"{day:%Y-%m-%d}", path)
    return path
