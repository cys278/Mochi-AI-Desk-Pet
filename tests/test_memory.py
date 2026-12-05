"""Semantic memory: indexing, hybrid search and the no-embedding-model fallback."""
import tempfile
import time
from pathlib import Path

from fake_ollama import fake_ollama
from mochi.brain import Brain
from mochi.config import DEFAULTS
from mochi.db import DB
from mochi.memory import QUESTION, Memory


def _db_with_history():
    db = DB(Path(tempfile.mkdtemp()) / "mem.db")
    t = time.time() - 5 * 86400
    plan = [("Configuring VLAN trunk ports in Packet Tracer", "CMPT 471 VLAN lab", "Packet Tracer", "vlan-lab.pkt"),
            ("Fixing Qt platform plugin error", "Mochi", "Brave Browser", "Qt cocoa plugin not found - Stack Overflow"),
            ("Studying eigenvalues for the final", "MATH 309", "Preview", "MATH309_Lecture12.pdf"),
            ("Applying to backend internships", "", "Google Chrome", "Backend Intern - Shopify | Greenhouse")]
    for i, (summary, project, app, title) in enumerate(plan):
        start = t + i * 86400
        for j in range(30):
            db.add_sample(start + j * 20, 20, app, title, "", None)
        db.add_activity(start, start + 600, summary, "Deep work", project, 4)
    return db


def test_semantic_search_finds_the_right_moment():
    db = _db_with_history()
    with fake_ollama() as url:
        brain = Brain({**DEFAULTS, "ollama_url": url})
        mem = Memory(db, brain, DEFAULTS)
        assert mem.index_pending() == 4
        assert "VLAN" in mem.search("when did I last work on the vlan lab")[0]["doc"]
        assert "cocoa" in mem.search("that stack overflow fix for the qt plugin")[0]["doc"]
        assert "MATH 309" in mem.search("eigenvalues")[0]["doc"]
        assert "🔍" in mem.answer("when did I study MATH 309?", use_ai=True)


def test_keyword_fallback_without_embedding_model():
    db = _db_with_history()
    brain = Brain({**DEFAULTS, "ollama_url": "http://127.0.0.1:9"})   # nothing listening
    mem = Memory(db, brain, DEFAULTS)
    mem.index_pending()
    hits = mem.search("shopify internship")
    assert hits and "Shopify" in hits[0]["doc"]
    assert "Best match" in mem.answer("when did I apply to shopify", use_ai=False)


def test_memory_documents_are_encrypted():
    import sqlite3
    db = _db_with_history()
    Memory(db, None, DEFAULTS).index_pending()
    raw = sqlite3.connect(db.path).execute("SELECT doc FROM memory").fetchone()[0]
    assert raw.startswith("enc1:")


def test_history_questions_are_recognised():
    for q in ("When did I last work on the VLAN lab?", "what was that fix for the qt error",
              "search my history for shopify", "have I worked on MATH 309 this week"):
        assert QUESTION.search(q.lower()), q
    assert not QUESTION.search("remind me to call mom")
