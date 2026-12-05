"""Semantic memory: "When did I last work on the VLAN lab?" over weeks of history, on-device.

Pipeline (local RAG):
  1. Index: every 10-minute activity becomes a short document: its AI summary, project, category and
     the distinct window titles from that period (titles carry the specifics: file names, Stack
     Overflow questions, doc names). Documents are encrypted at rest like everything else.
  2. Embed: a small local embedding model in Ollama (nomic-embed-text by default) turns each document
     into a vector. If that model isn't installed, search falls back to keywords only.
  3. Search: hybrid ranking = 0.7 x cosine similarity + 0.3 x keyword overlap (BM25-style), with a
     small recency bonus, so exact names ("CMPT 410") and fuzzy meaning ("network lab") both work.
  4. Answer: the top matches are given to the local LLM, which answers with dates. Without the LLM,
     Mochi lists the matches.
"""
from __future__ import annotations

import math
import re
import time
from array import array
from collections import Counter
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY,
    activity_id INTEGER UNIQUE,
    start_ts REAL, end_ts REAL,
    doc TEXT,              -- encrypted
    vec BLOB,              -- float32 embedding, NULL if no embedding model
    model TEXT
);
CREATE INDEX IF NOT EXISTS memory_ts ON memory(start_ts);
"""
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "to", "and", "in", "on", "for", "with", "my", "i", "did", "when", "last", "time",
         "work", "worked", "working", "what", "was", "that", "is", "it", "at", "do", "me", "find", "search"}


def _tokens(text: str) -> list[str]:
    return [t for t in _WORD.findall(text.lower()) if t not in _STOP and len(t) > 1]


def _cos(a, b, nb: float) -> float:
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * (nb or 1.0))


class Memory:
    def __init__(self, db, brain, cfg):
        self.db, self.brain, self.cfg = db, brain, cfg
        with db.lock:
            db.conn.executescript(SCHEMA)
            db.conn.commit()

    # ------------------------------------------------------------- indexing
    def _doc_for(self, act) -> str:
        rows = self.db.q("SELECT app, title FROM samples WHERE ts>=? AND ts<? AND idle=0 AND private=0",
                         (act["start_ts"], act["end_ts"]))
        titles, seen = [], set()
        for r in rows:
            t = (r["title"] or "").strip()
            key = t.lower()
            if t and key not in seen:
                seen.add(key)
                titles.append(f"{r['app']}: {t}" if r["app"] and r["app"].lower() not in key else t)
        when = datetime.fromtimestamp(act["start_ts"]).strftime("%a %b %d %Y %H:%M")
        parts = [f"{when}. {act['summary']}."]
        if act["project"]:
            parts.append(f"Project: {act['project']}.")
        parts.append(f"Category: {act['category']}.")
        if titles:
            parts.append("Windows: " + "; ".join(titles[:10]))
        return " ".join(parts)[:1500]

    def index_pending(self, limit: int = 200) -> int:
        acts = self.db.q(
            "SELECT a.* FROM activities a LEFT JOIN memory m ON m.activity_id = a.id "
            "WHERE m.id IS NULL AND a.category != 'Away' ORDER BY a.start_ts LIMIT ?", (limit,))
        if not acts:
            return 0
        docs = [self._doc_for(a) for a in acts]
        vecs = self.brain.embed(docs) if self.brain else None
        model = self.cfg.get("embed_model") if vecs else None
        from .db import _enc
        with self.db.lock:
            for a, doc, vec in zip(acts, docs, vecs or [None] * len(acts)):
                blob = array("f", vec).tobytes() if vec else None
                self.db.conn.execute(
                    "INSERT OR REPLACE INTO memory(activity_id,start_ts,end_ts,doc,vec,model) VALUES (?,?,?,?,?,?)",
                    (a["id"], a["start_ts"], a["end_ts"], _enc(doc), blob, model))
            self.db.conn.commit()
        return len(acts)

    def reindex_missing_vectors(self, limit: int = 200) -> int:
        """Embedding model installed later? Backfill vectors for keyword-only rows."""
        rows = self.db.q("SELECT id, doc FROM memory WHERE vec IS NULL ORDER BY start_ts DESC LIMIT ?", (limit,))
        if not rows:
            return 0
        vecs = self.brain.embed([r["doc"] for r in rows]) if self.brain else None
        if not vecs:
            return 0
        with self.db.lock:
            self.db.conn.executemany("UPDATE memory SET vec=?, model=? WHERE id=?",
                                     [(array("f", v).tobytes(), self.cfg.get("embed_model"), r["id"])
                                      for r, v in zip(rows, vecs)])
            self.db.conn.commit()
        return len(rows)

    # --------------------------------------------------------------- search
    def search(self, query: str, k: int = 5) -> list[dict]:
        rows = self.db.q("SELECT id, start_ts, end_ts, doc, vec FROM memory")
        if not rows:
            return []
        q_tokens = _tokens(query)
        df = Counter(t for r in rows for t in set(_tokens(r["doc"] or "")))
        n = len(rows)
        qvec = None
        if any(r["vec"] for r in rows) and self.brain:
            got = self.brain.embed([query])
            qvec = got[0] if got else None
        now = time.time()
        scored = []
        for r in rows:
            doc = r["doc"] or ""
            toks = Counter(_tokens(doc))
            kw = sum((1 + math.log(toks[t])) * math.log(1 + n / (1 + df[t])) for t in q_tokens if toks[t])
            kw_norm = kw / (1 + sum(math.log(1 + n / (1 + df[t])) for t in q_tokens)) if q_tokens else 0.0
            sem = 0.0
            if qvec is not None and r["vec"]:
                v = array("f")
                v.frombytes(r["vec"])
                if len(v) == len(qvec):
                    sem = _cos(v, qvec, math.sqrt(sum(x * x for x in qvec)))
            recency = 0.05 * math.exp(-(now - r["start_ts"]) / (14 * 86400))
            score = (0.7 * sem + 0.3 * kw_norm if qvec is not None else kw_norm) + recency
            if kw > 0 or sem > 0.35:
                scored.append((score, r))
        scored.sort(key=lambda x: -x[0])
        return [{"score": round(s, 3), "start_ts": r["start_ts"], "end_ts": r["end_ts"], "doc": r["doc"]}
                for s, r in scored[:k]]

    def answer(self, question: str, use_ai: bool) -> str:
        hits = self.search(question, k=5)
        if not hits:
            return "I couldn't find anything like that in your history yet 🔍 (I remember the last 30 days.)"
        listing = "\n".join(f"- {h['doc']}" for h in hits)
        if use_ai and self.brain:
            prompt = f"""Question: "{question}"

Matching moments from the user's computer history (most relevant first):
{listing}

Answer the question in 1-3 short sentences using only these moments. Always mention the day and time
(like "Tuesday Dec 3 around 2pm"). If none of them really answer it, say so. Plain text, no lists."""
            try:
                out = self.brain.generate(prompt, system="You answer questions about the user's own work history.",
                                          timeout=90).strip()
                if out:
                    return "🔍 " + out
            except Exception:
                pass
        best = hits[0]
        when = datetime.fromtimestamp(best["start_ts"]).strftime("%a %b %d around %H:%M")
        summary = best["doc"].split(". ", 1)[1] if ". " in best["doc"] else best["doc"]
        return f"🔍 Best match: {when}: {summary[:220]}"


QUESTION = re.compile(r"\b(when did i|when was i|last time i|have i (ever )?worked on|search (my )?history|"
                      r"find (when|the time)|what was (that|the) .*(fix|link|page|site|doc)|where did i see)\b", re.I)
