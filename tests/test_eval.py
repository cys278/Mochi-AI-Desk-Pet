"""The evaluation harness runs end-to-end against a local (fake) model."""
import json
import sys
from pathlib import Path

from fake_ollama import fake_ollama

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import eval_models  # noqa: E402
from mochi.config import DEFAULTS  # noqa: E402


def test_dataset_is_well_formed():
    rows = [json.loads(line) for line in (ROOT / "eval" / "activities.jsonl").read_text().splitlines()]
    assert len(rows) >= 60
    assert {r["label"] for r in rows} == set(eval_models.CATS)
    assert len({r["id"] for r in rows}) == len(rows)


def test_harness_measures_models_and_rules_baseline():
    examples = eval_models.load_examples([ROOT / "eval" / "activities.jsonl"])[:12]
    with fake_ollama({"json": {"summary": "x", "category": "Deep work", "project": "", "focus": 4}}) as url:
        results = eval_models.evaluate(["llama3.2:3b", "not-installed:1b"], examples,
                                       {**DEFAULTS, "ollama_url": url}, log=lambda *a, **k: None)
    names = [r["model"] for r in results]
    assert names == ["rules only (no AI)", "llama3.2:3b"]           # missing model skipped
    fake = results[1]
    deep = sum(e["label"] == "Deep work" for e in examples) / len(examples)
    assert abs(fake["accuracy"] - deep) < 1e-9 and fake["valid_json"] == 1.0
    md = eval_models.to_markdown(results, len(examples), "test machine")
    assert "| llama3.2:3b |" in md and "Recall per category" in md
