import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import database as db  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Isolated SQLite file so tests never touch data/neuronest.db."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    return db


# ---------------------------------------------------------------- fake Ollama
import json as _json  # noqa: E402
import threading  # noqa: E402
import time as _time  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class FakeOllama:
    """A tiny local HTTP server that speaks just enough of the Ollama API for tests."""

    def __init__(self):
        self.models = ["qwen2.5-coder:3b"]
        self.reply = '{"steps": ["Read the brief", "List materials", "Make a plan"]}'
        self.delay = 0.0
        self.status = 200
        self.raw_body = None      # send this instead of JSON (to test unreadable replies)
        self.requests = []
        self.headers_seen = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body):
                data = body if isinstance(body, bytes) else _json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.headers_seen.append({k.lower(): v for k, v in self.headers.items()})
                if self.path == "/api/tags":
                    self._send(200, {"models": [{"name": m} for m in outer.models]})
                else:
                    self._send(404, {})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = _json.loads(self.rfile.read(length) or b"{}")
                outer.requests.append((self.path, body))
                outer.headers_seen.append({k.lower(): v for k, v in self.headers.items()})
                _time.sleep(outer.delay)
                if outer.status != 200:
                    return self._send(outer.status, {"error": "x"})
                if outer.raw_body is not None:
                    return self._send(200, outer.raw_body)
                self._send(200, {"response": outer.reply})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_ollama():
    server = FakeOllama()
    yield server
    server.close()
