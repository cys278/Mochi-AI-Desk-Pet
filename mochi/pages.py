"""The job application tracker page (HTML) plus a CSV you can open in Excel or Google Sheets."""
from __future__ import annotations

import csv
import html
from datetime import datetime, timedelta
from pathlib import Path


def write_jobs(db, out_dir: Path) -> Path:
    rows = db.jobs(0)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "job-applications.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Company", "Role", "Site", "Status", "Link", "Logged"])
        for r in rows:
            w.writerow([f"{datetime.fromtimestamp(r['ts']):%Y-%m-%d %H:%M}", r["company"], r["role"], r["site"],
                        r["status"], r["url"], "automatically" if r["source"] == "auto" else "by you"])

    week = sum(1 for r in rows if r["ts"] >= (datetime.now() - timedelta(days=7)).timestamp())
    companies = len({(r["company"] or "").lower() for r in rows})
    body = "".join(
        f"<tr><td>{datetime.fromtimestamp(r['ts']):%b %d}</td><td><b>{html.escape(r['company'] or '')}</b></td>"
        f"<td>{html.escape(r['role'] or '')}</td><td>{html.escape(r['site'] or '')}</td>"
        f"<td><span class='pill'>{html.escape(r['status'] or 'Applied')}</span></td>"
        f"<td>{'auto' if r['source'] == 'auto' else 'you'}</td></tr>" for r in rows
    ) or "<tr><td colspan=6 class='empty'>No applications yet. Mochi logs them automatically when it sees a " \
         "“thank you for applying” page, or tell it in chat: “applied to Shopify for Backend Intern”.</td></tr>"
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Mochi · Job applications</title>
<style>
body{{font:15px/1.5 -apple-system,BlinkMacSystemFont,sans-serif;background:#FBF8F3;color:#2B2A28;max-width:900px;margin:40px auto;padding:0 20px}}
h1{{font-size:26px;margin:0}} .sub{{color:#7A746B;margin:4px 0 24px}}
.cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:20px}}
.card{{background:#fff;border-radius:14px;padding:14px 16px;box-shadow:0 1px 3px #0001}}
.card b{{display:block;font-size:24px}} .card span{{color:#7A746B;font-size:13px}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 1px 3px #0001}}
th,td{{text-align:left;padding:10px 14px;border-bottom:1px solid #F3EDE6}} th{{background:#FFF1F4;font-size:13px;color:#7A5C66}}
.pill{{background:#FFE1EA;color:#9C3D58;border-radius:10px;padding:2px 10px;font-size:13px}}
.empty{{color:#7A746B;text-align:center;padding:30px}}
</style></head><body>
<h1>💼 Job applications</h1><div class="sub">Tracked privately on your Mac by Mochi · also saved as job-applications.csv</div>
<div class="cards"><div class="card"><b>{len(rows)}</b><span>applications total</span></div>
<div class="card"><b>{week}</b><span>in the last 7 days</span></div>
<div class="card"><b>{companies}</b><span>companies</span></div></div>
<table><tr><th>Date</th><th>Company</th><th>Role</th><th>Site</th><th>Status</th><th>Logged</th></tr>{body}</table>
</body></html>"""
    path = out_dir / "job-applications.html"
    path.write_text(page, encoding="utf-8")
    return path
