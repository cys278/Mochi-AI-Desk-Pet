# Model evaluation

60 labeled 10-minute activity snapshots · rules engine (no AI) · 2026-12-04

Same prompt Mochi uses in production. Invalid or off-list answers count as wrong.

| Model | Accuracy | Macro-F1 | Valid JSON | Latency p50 | p95 | Memory |
|---|---|---|---|---|---|---|
| rules only (no AI) | 83% | 0.81 | – | instant | – | – |

## Recall per category

| Model | Deep work | Learning | Communication | Meetings | Distraction | Browsing | Admin |
|---|---|---|---|---|---|---|---|
| rules only (no AI) | 100% | 55% | 100% | 80% | 78% | 100% | 60% |

## Run the model comparison on your Mac

```bash
ollama pull qwen2.5:7b && ollama pull gemma2:2b        # plus llama3.2:3b, Mochi's default
~/.mochi/venv/bin/python ~/.mochi/app/tools/eval_models.py --models llama3.2:3b qwen2.5:7b gemma2:2b
```

That rewrites this file with accuracy, macro-F1, valid-JSON rate, latency and memory for each model.
Add your own labeled data first with `tools/label.py` for numbers that reflect your real day.
