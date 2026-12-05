#!/usr/bin/env python3
"""Benchmark local LLMs on Mochi's real job: labeling 10 minutes of screen activity.

    ~/.mochi/venv/bin/python tools/eval_models.py --models llama3.2:3b qwen2.5:7b gemma2:2b
    ... --data eval/activities.jsonl ~/.mochi/labeled.jsonl      # add your own labels (tools/label.py)

Measures, per model, using the exact prompt Mochi uses in production (Brain.summarize):
  accuracy, macro-F1, per-category recall, valid-JSON rate, latency p50/p95, and model memory.
Compares against the rules-only baseline (no AI). Writes docs/EVAL.md and docs/eval.json.
Everything runs locally through Ollama.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mochi.brain import Brain  # noqa: E402
from mochi.config import load  # noqa: E402

CATS = ["Deep work", "Learning", "Communication", "Meetings", "Distraction", "Browsing", "Admin"]


def load_examples(paths):
    out = []
    for p in paths:
        p = Path(p).expanduser()
        if p.exists():
            out += [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    return out


def rows_for(ex):
    return [{**s, "idle": 0, "private": 0, "dur": 600 / len(ex["samples"])} for s in ex["samples"]]


def metrics(gold, pred):
    acc = sum(g == p for g, p in zip(gold, pred)) / len(gold)
    f1s, recall = [], {}
    for c in CATS:
        tp = sum(g == c and p == c for g, p in zip(gold, pred))
        fp = sum(g != c and p == c for g, p in zip(gold, pred))
        fn = sum(g == c and p != c for g, p in zip(gold, pred))
        if tp + fn:
            recall[c] = tp / (tp + fn)
            prec = tp / (tp + fp) if tp + fp else 0.0
            f1s.append(2 * prec * recall[c] / (prec + recall[c]) if prec + recall[c] else 0.0)
    return acc, sum(f1s) / len(f1s), recall


def model_memory_gb(url, model):
    try:
        with urllib.request.urlopen(url + "/api/ps", timeout=3) as r:
            for m in json.load(r).get("models", []):
                if m.get("name", "").split(":")[0] == model.split(":")[0]:
                    return m.get("size", 0) / 1e9
    except Exception:
        pass
    return None


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else 0.0


def machine():
    chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
    mem = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip()
    ram = f"{int(mem) / 2**30:.0f} GB" if mem.isdigit() else "?"
    return f"{chip or platform.machine()}, {ram} RAM, macOS {platform.mac_ver()[0] or platform.system()}"


def evaluate(models, examples, cfg, log=print):
    gold = [e["label"] for e in examples]
    results = []
    rules = Brain(cfg)
    rule_pred = [rules.summarize(rows_for(e), use_ai=False)["category"] for e in examples]
    acc, f1, rec = metrics(gold, rule_pred)
    results.append({"model": "rules only (no AI)", "accuracy": acc, "macro_f1": f1, "recall": rec,
                    "valid_json": None, "p50_s": 0.0, "p95_s": 0.0, "memory_gb": 0.0})
    for model in models:
        brain = Brain({**cfg, "ollama_model": model})
        if not brain.available():
            log(f"skipping {model}: not installed (ollama pull {model})")
            continue
        brain.summarize(rows_for(examples[0]), use_ai=True)        # warm-up: load the model
        pred, lat, valid = [], [], 0
        for i, e in enumerate(examples, 1):
            t0 = time.perf_counter()
            try:
                pred.append(brain.summarize(rows_for(e), use_ai=True, strict=True)["category"])
                valid += 1
            except Exception:
                pred.append("(invalid)")
            lat.append(time.perf_counter() - t0)
            log(f"  {model}: {i}/{len(examples)}", end="\r")
        acc, f1, rec = metrics(gold, pred)
        results.append({"model": model, "accuracy": acc, "macro_f1": f1, "recall": rec,
                        "valid_json": valid / len(examples), "p50_s": statistics.median(lat), "p95_s": pct(lat, 0.95),
                        "memory_gb": model_memory_gb(brain.url, model),
                        "confusions": Counter(f"{g} → {p}" for g, p in zip(gold, pred) if g != p).most_common(6)})
        log(f"  {model}: accuracy {acc:.0%}, p50 {statistics.median(lat):.2f}s" + " " * 20)
    return results


def to_markdown(results, n, where):
    lines = [f"# Model evaluation\n\n{n} labeled 10-minute activity snapshots · {where} · "
             f"{datetime.now():%Y-%m-%d}\n",
             "Same prompt Mochi uses in production. Invalid or off-list answers count as wrong.\n",
             "| Model | Accuracy | Macro-F1 | Valid JSON | Latency p50 | p95 | Memory |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        vj = "–" if r["valid_json"] is None else f"{r['valid_json']:.0%}"
        mem = "–" if not r["memory_gb"] else f"{r['memory_gb']:.1f} GB"
        lat = "instant" if r["p50_s"] == 0 else f"{r['p50_s']:.2f}s"
        p95 = "–" if r["p95_s"] == 0 else f"{r['p95_s']:.2f}s"
        lines.append(f"| {r['model']} | {r['accuracy']:.0%} | {r['macro_f1']:.2f} | {vj} | {lat} | {p95} | {mem} |")
    lines.append("\n## Recall per category\n")
    lines.append("| Model | " + " | ".join(CATS) + " |")
    lines.append("|---|" + "---|" * len(CATS))
    for r in results:
        lines.append(f"| {r['model']} | " + " | ".join(f"{r['recall'].get(c, 0):.0%}" for c in CATS) + " |")
    for r in results:
        if r.get("confusions"):
            lines.append(f"\n**Most common mistakes, {r['model']}:** " +
                         ", ".join(f"{k} ({v})" for k, v in r["confusions"]))
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--models", nargs="+", default=None)
    ap.add_argument("--data", nargs="+", default=[str(ROOT / "eval" / "activities.jsonl"), "~/.mochi/labeled.jsonl"])
    ap.add_argument("--out", default=str(ROOT / "docs" / "EVAL.md"))
    a = ap.parse_args()
    cfg = load()
    examples = load_examples(a.data)
    models = a.models or [cfg["ollama_model"]]
    print(f"Evaluating {', '.join(models)} on {len(examples)} examples…")
    results = evaluate(models, examples, cfg, log=lambda *x, **k: print(*x, **k, flush=True))
    md = to_markdown(results, len(examples), machine())
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    out.with_suffix(".json").write_text(json.dumps(results, indent=2, default=str))
    print("\n" + md + f"\nSaved to {out}")


if __name__ == "__main__":
    main()
