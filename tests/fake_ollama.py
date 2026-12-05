"""A tiny stand-in for Ollama on 127.0.0.1, so tests exercise the real AI code paths offline."""
from __future__ import annotations

import hashlib
import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def fake_embedding(text: str, dims: int = 64) -> list[float]:
    """Deterministic bag-of-words vector: texts sharing words get similar vectors."""
    vec = [0.0] * dims
    for word in text.lower().split():
        h = int(hashlib.md5(word.strip(".,!?").encode()).hexdigest(), 16)
        vec[h % dims] += 1.0
    return vec


class _Handler(BaseHTTPRequestHandler):
    replies: dict = {}

    def log_message(self, *args):
        pass

    def _send(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send({"models": [{"name": "llama3.2:3b"}, {"name": "nomic-embed-text:latest"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/generate":
            if data.get("format") == "json":
                reply = self.replies.get("json") or {"summary": "Writing code in VS Code", "category": "Deep work",
                                                     "project": "Mochi", "focus": 4}
                self._send({"response": json.dumps(reply)})
            else:
                self._send({"response": self.replies.get("text", "You did great today! 🍡")})
        elif self.path == "/api/embed":
            inputs = data["input"] if isinstance(data["input"], list) else [data["input"]]
            self._send({"embeddings": [fake_embedding(t) for t in inputs]})
        else:
            self.send_error(404)


@contextmanager
def fake_ollama(replies: dict | None = None):
    _Handler.replies = replies or {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
