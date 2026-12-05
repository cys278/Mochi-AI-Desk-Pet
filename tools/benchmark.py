#!/usr/bin/env python3
"""Measure what Mochi actually costs on your Mac, and write docs/BENCHMARKS.md.

    1. Open Mochi and use your Mac normally.
    2. ~/.mochi/venv/bin/python tools/benchmark.py --minutes 15

Measures the running Mochi process (CPU %, memory, macOS energy impact), the capture pipeline
(screenshots, how many were skipped as unchanged, OCR time) from ~/.mochi/stats.json, how often
each adaptive mode ran, and the local AI's latency for one 10-minute summary and one embedding.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from mochi import config  # noqa: E402
from mochi.brain import Brain  # noqa: E402


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


def mochi_pid() -> int | None:
    for pattern in ("mochi/app/main.py", "Mochi-AI-Desk-Pet/main.py", "main.py"):
        out = run(["pgrep", "-f", pattern])
        if out:
            return int(out.split()[0])
    return None


def sample(pid):
    out = run(["ps", "-o", "%cpu=,rss=", "-p", str(pid)]).split()
    return (float(out[0]), int(out[1]) / 1024) if len(out) == 2 else None


def energy(pid):
    out = run(["top", "-l", "2", "-s", "2", "-stats", "pid,power", "-pid", str(pid)]).splitlines()
    vals = [line.split()[1] for line in out if line.strip().startswith(str(pid))]
    try:
        return float(vals[-1])
    except (IndexError, ValueError):
        return None


def ai_latency(cfg):
    import eval_models
    brain = Brain(cfg)
    if not brain.available():
        return None, None
    ex = eval_models.load_examples([ROOT / "eval" / "activities.jsonl"])[:6]
    brain.summarize(eval_models.rows_for(ex[0]), use_ai=True)     # warm-up
    lat = []
    for e in ex:
        t0 = time.perf_counter()
        brain.summarize(eval_models.rows_for(e), use_ai=True)
        lat.append(time.perf_counter() - t0)
    t0 = time.perf_counter()
    emb = brain.embed(["Configuring VLAN trunk ports in Packet Tracer"])
    emb_ms = (time.perf_counter() - t0) * 1000 if emb else None
    return statistics.median(lat), emb_ms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--out", default=str(ROOT / "docs" / "BENCHMARKS.md"))
    a = ap.parse_args()
    pid = mochi_pid()
    if not pid:
        sys.exit("Mochi isn't running. Open it, then run this again.")
    cfg = config.load()
    stats_path = config.APP_DIR / "stats.json"
    before = json.loads(stats_path.read_text()) if stats_path.exists() else {}
    print(f"Measuring Mochi (pid {pid}) for {a.minutes:g} minutes. Use your Mac normally…")
    cpu, rss, power = [], [], []
    end = time.time() + a.minutes * 60
    while time.time() < end:
        s = sample(pid)
        if s:
            cpu.append(s[0])
            rss.append(s[1])
        if len(cpu) % 15 == 1:
            e = energy(pid)
            if e is not None:
                power.append(e)
        left = int(end - time.time())
        print(f"  {left // 60:02d}:{left % 60:02d} left · CPU now {cpu[-1] if cpu else 0:.1f}%", end="\r", flush=True)
        time.sleep(2)
    after = json.loads(stats_path.read_text()) if stats_path.exists() else {}
    caps = after.get("captures", 0) - before.get("captures", 0)
    skipped = after.get("unchanged_skipped", 0) - before.get("unchanged_skipped", 0)
    ocr = after.get("ocr_runs", 0) - before.get("ocr_runs", 0)
    modes = {k: v - before.get("mode_seconds", {}).get(k, 0) for k, v in after.get("mode_seconds", {}).items()}
    total_mode = sum(modes.values()) or 1
    print("\nMeasuring local AI latency…")
    p50_summary, emb_ms = ai_latency(cfg)
    import eval_models
    md = f"""# Benchmarks

Measured on {eval_models.machine()} · {datetime.now():%Y-%m-%d} · {a.minutes:g} minutes of normal use.

| What | Result |
|---|---|
| Mochi CPU, average | {statistics.mean(cpu):.1f}% of one core |
| Mochi CPU, p95 | {sorted(cpu)[int(0.95 * (len(cpu) - 1))]:.1f}% |
| Mochi memory (RSS) | {statistics.median(rss):.0f} MB |
| macOS energy impact (avg) | {f"{statistics.mean(power):.1f}" if power else "n/a"} |
| Screenshots taken | {caps} ({caps / (a.minutes or 1):.1f}/min) |
| Skipped as unchanged (no OCR) | {skipped} ({skipped / max(1, caps):.0%}) |
| OCR runs | {ocr}, avg {after.get('avg_ocr_ms', 0):.0f} ms each |
| Screenshot + diff time | avg {after.get('avg_capture_ms', 0):.0f} ms |
| Adaptive modes | {", ".join(f"{k} {v / total_mode:.0%}" for k, v in sorted(modes.items(), key=lambda kv: -kv[1]))} |
| AI summary of 10 minutes ({cfg['ollama_model']}) | {f"{p50_summary:.2f}s median" if p50_summary else "Ollama not running"} |
| Embedding one memory ({cfg.get('embed_model')}) | {f"{emb_ms:.0f} ms" if emb_ms else "model not installed"} |

CPU and memory are for Mochi's own process. Ollama runs the AI in its own process, about once per
10 minutes for a few seconds, so its cost is the summary latency above, not a constant drain.
"""
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md + f"\nSaved to {out}")


if __name__ == "__main__":
    main()
