# 2. Cheap signals first, AI last

**Context.** Capturing every 5 seconds means ~5,700 screenshots a day. Sending each to a vision model would
be slow and burn battery.

**Decision.** Layered pipeline: window title and URL (free) → perceptual diff on a 96×60 grayscale thumbnail
(skip unchanged frames) → Apple Vision OCR (fast, on the Neural Engine) → one LLM call per 10 minutes on a
compact text log. Capture itself is adaptive: 5s while typing, 15s while reading, 30s when away, and titles-only
under 20% battery.

**Consequences.** We use OCR text, not pixels, so visual-only context (diagrams, video content) is invisible to
the model. Measured cost is in `docs/BENCHMARKS.md` (`tools/benchmark.py`).
