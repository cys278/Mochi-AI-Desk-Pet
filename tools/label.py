#!/usr/bin/env python3
"""Label your own recent activity for the model evaluation (stays on your Mac, never in the repo).

    ~/.mochi/venv/bin/python tools/label.py --count 40

Shows each 10-minute block's window titles; press a number for the right category. Saved to
~/.mochi/labeled.jsonl, which tools/eval_models.py picks up automatically.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mochi import config  # noqa: E402
from mochi.db import DB  # noqa: E402

CATS = ["Deep work", "Learning", "Communication", "Meetings", "Distraction", "Browsing", "Admin"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=30)
    a = ap.parse_args()
    db = DB(config.DB_PATH)
    out = config.APP_DIR / "labeled.jsonl"
    done = {json.loads(line)["id"] for line in out.read_text().splitlines()} if out.exists() else set()
    acts = [x for x in db.q("SELECT * FROM activities WHERE category != 'Away' ORDER BY start_ts DESC LIMIT 400")
            if f"real-{int(x['start_ts'])}" not in done]
    print("Categories: " + "  ".join(f"{i}={c}" for i, c in enumerate(CATS, 1)) + "  s=skip  q=quit\n")
    n = 0
    for act in acts:
        rows = db.q("SELECT app, title, url FROM samples WHERE ts>=? AND ts<? AND idle=0 AND private=0",
                    (act["start_ts"], act["end_ts"]))
        seen, samples = set(), []
        for r in rows:
            key = (r["app"], r["title"])
            if key not in seen and r["title"]:
                seen.add(key)
                samples.append({"app": r["app"], "title": r["title"], "url": r["url"] or "", "ocr": ""})
        if not samples:
            continue
        print("—" * 60)
        for s in samples[:8]:
            print(f"  {s['app']}: {s['title']}")
        choice = input("category? ").strip().lower()
        if choice == "q":
            break
        if not choice.isdigit() or not 1 <= int(choice) <= len(CATS):
            continue
        with open(out, "a") as f:
            f.write(json.dumps({"id": f"real-{int(act['start_ts'])}", "label": CATS[int(choice) - 1],
                                "samples": samples[:8], "note": "real"}) + "\n")
        n += 1
        if n >= a.count:
            break
    print(f"\nSaved {n} labels to {out}")


if __name__ == "__main__":
    main()
