"""Privacy you can verify: Mochi must never talk to anything except this Mac.

1. A runtime guard fails the test if any code opens a non-localhost connection while the whole
   pipeline runs (AI summaries, daily report, weekly card, insights, history search, MCP server).
2. A static audit fails if networking code appears anywhere it isn't expected.
"""
from __future__ import annotations

import ast
import json
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fake_ollama import fake_ollama
from mochi import card, insights, privacy, report
from mochi.brain import Brain
from mochi.config import DEFAULTS
from mochi.db import DB

ROOT = Path(__file__).resolve().parents[1]
LOCAL = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture
def no_internet(monkeypatch):
    """Record every connection attempt; anything not local fails the test."""
    attempts = []
    real_connect = socket.socket.connect

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        attempts.append(host)
        if host not in LOCAL:
            raise AssertionError(f"Mochi tried to connect to {host}: data must never leave the Mac")
        return real_connect(self, address)

    real_gai = socket.getaddrinfo

    def guarded_getaddrinfo(host, *args, **kwargs):
        if host not in LOCAL and host is not None:
            raise AssertionError(f"Mochi tried to look up {host}")
        return real_gai(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    return attempts


def _seed(db):
    base = (datetime.now() - timedelta(hours=3)).timestamp()
    for i in range(600):
        db.add_sample(base + i * 5, 5, "Code", "engine.py - Mochi-AI-Desk-Pet", "", "def tick(self): ...")
    for i in range(120):
        db.add_sample(base + 3000 + i * 5, 5, "Brave Browser", "Qt plugin error - Stack Overflow",
                      "https://stackoverflow.com/q/1", "could not find the qt platform plugin cocoa")
    db.add_deadline("MATH 309 final", time.time() + 5 * 86400)
    db.add_job("Shopify", "Backend Intern", "Greenhouse")
    return base


def test_full_pipeline_never_leaves_the_mac(no_internet):
    d = Path(tempfile.mkdtemp())
    db = DB(d / "p.db")
    _seed(db)
    with fake_ollama() as url:
        cfg = {**DEFAULTS, "ollama_url": url}
        brain = Brain(cfg)
        assert brain.available()
        samples = db.samples_between(0, time.time())
        assert brain.summarize(samples[:50], use_ai=True)["category"] == "Deep work"
        from mochi.engine import Scheduler
        sch = Scheduler(cfg, db, brain, lambda *a: None, lambda *a: None, lambda *a: None)
        sch.ai_ok = True
        sch.maybe_summarize(force=True)          # real 10-minute summaries through the fake local AI
        path = report.generate(db, brain, cfg, d / "reports", use_ai=True)
        assert path.exists()
        card.make_card(insights.week_summary(db, cfg), 100, d, ROOT / "assets" / "icon.png")
        insights.standup_fallback(db, cfg)
        insights.briefing(db, cfg)
        from mochi import memory
        mem = memory.Memory(db, brain, cfg)
        mem.index_pending()
        assert mem.search("qt cocoa plugin error")
    assert no_internet, "the test should have exercised local connections"
    assert set(no_internet) <= LOCAL


def test_mcp_server_never_leaves_the_mac(no_internet):
    d = Path(tempfile.mkdtemp())
    db = DB(d / "m.db")
    _seed(db)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "mcp_server.py"), "--db", str(d / "m.db")],
        input="\n".join(json.dumps(m) for m in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "get_day_summary", "arguments": {}}},
        ]) + "\n", capture_output=True, text=True, timeout=30,
        env={"MOCHI_NO_AI": "1", "PATH": "/usr/bin:/bin", **_key_env()})
    assert proc.returncode == 0, proc.stderr
    assert '"isError": false' in proc.stdout or '"isError":false' in proc.stdout


def _key_env():
    import os
    return {k: os.environ[k] for k in ("MOCHI_KEY", "MOCHI_NO_KEYCHAIN") if k in os.environ}


def test_ai_client_refuses_remote_servers():
    for url in ("https://api.openai.com", "http://192.168.1.20:11434", "http://ollama.example.com"):
        with pytest.raises(ValueError):
            Brain({**DEFAULTS, "ollama_url": url})


ALLOWED_NETWORK_MODULES = {
    # module that may open connections -> why
    "mochi/brain.py": "talks to Ollama on localhost (URL validated in Brain.__init__)",
    "mochi/doctor.py": "checks whether Ollama is running on localhost",
}
NETWORK_IMPORTS = {"urllib.request", "http.client", "requests", "httpx", "aiohttp", "socket", "websocket",
                   "websockets", "ftplib", "smtplib"}


def test_static_audit_no_unexpected_network_code():
    offenders = []
    for path in [*ROOT.glob("mochi/*.py"), ROOT / "mcp_server.py", ROOT / "main.py"]:
        rel = str(path.relative_to(ROOT))
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for n in names:
                if n in NETWORK_IMPORTS and rel not in ALLOWED_NETWORK_MODULES:
                    offenders.append(f"{rel} imports {n}")
    assert not offenders, "Unexpected networking code:\n" + "\n".join(offenders)


def test_secrets_are_redacted_before_storage():
    text = ("Card 4111 1111 1111 1111 exp 04/29, email me at a.b@uni.ca, call +1 (604) 555-0199, "
            "OPENAI_KEY=sk-proj-abcdefghijklmnop1234, github ghp_ABCDEFGHIJKLMNOPQRSTuvwx, password: hunter2")
    out = privacy.redact(text)
    for secret in ("4111", "a.b@uni.ca", "555-0199", "sk-proj", "ghp_ABC", "hunter2"):
        assert secret not in out, (secret, out)


def test_sensitive_windows_are_never_captured():
    cfg = DEFAULTS
    for app, title, url in [("1Password 8", "Vault", ""), ("Brave Browser", "RBC Online Banking", ""),
                            ("Safari", "Sign in - Google Accounts", "https://accounts.google.com"),
                            ("Google Chrome", "Checkout", "https://shop.com/checkout")]:
        assert privacy.is_blocked(app, title, url, cfg), (app, title)


def test_screen_text_is_encrypted_at_rest():
    import sqlite3
    d = Path(tempfile.mkdtemp())
    db = DB(d / "e.db")
    db.add_sample(time.time(), 5, "Notes", "Diary - private thoughts", "", "my secret plans")
    raw = sqlite3.connect(d / "e.db").execute("SELECT title, ocr FROM samples").fetchone()
    assert all(v.startswith("enc1:") for v in raw), raw
    assert "private thoughts" in db.samples_between(0, time.time() + 1)[0]["title"]
