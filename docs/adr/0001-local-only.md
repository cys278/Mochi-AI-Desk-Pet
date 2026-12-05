# 1. Local-only, enforced in code

**Context.** Mochi sees everything on screen. Sending that to a cloud API would be easier and smarter, but
it's the one thing users can't take back.

**Decision.** All AI runs in Ollama on `localhost`. `Brain` rejects any other host at construction time, and
`tests/test_privacy.py` fails CI if any code path connects anywhere else or if networking imports appear
outside the two modules allowed to talk to Ollama.

**Consequences.** Smaller models (3B by default) and lower accuracy than frontier APIs. That's why the eval
harness exists: to pick the best local model on evidence, and to keep the rules engine as a strong baseline.
