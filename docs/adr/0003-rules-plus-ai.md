# 3. Rules decide live, the AI labels afterwards

**Context.** Moods and nudges must react within seconds; LLM calls take seconds each and can be wrong.

**Decision.** A deterministic keyword engine (user-editable focus/distraction lists) drives everything live:
moods, XP, nudges and the doomscroll blocker. The LLM labels each 10-minute block afterwards, and the report
uses its label only where the rules are unsure (generic browsing/admin).

**Consequences.** Predictable, testable behavior and a measurable baseline (rules-only scores 83% on the
seed dataset); the AI improves the ambiguous cases rather than owning everything.
