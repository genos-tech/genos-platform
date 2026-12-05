"""A fake embedding provider for load tests (MIP-636). LOCAL SCRATCH STACK ONLY, never a real AI call.

Speaks the OpenAI embeddings wire format (POST /v1/embeddings), so the scratch API runs its real search
code with `EMBEDDING_PROVIDER=openai OPENAI_BASE_URL=http://<this>:8080/v1 OPENAI_API_KEY=fake`, and every
query embedding costs only the latency set here. Vectors are deterministic per input text (the same query
gets the same vector), unit length, `FAKE_AI_DIMS` long.

Env:
  FAKE_AI_LATENCY_MS   median latency of one call (default 250); FAKE_AI_JITTER (0.3 = +-30 %, uniform)
  FAKE_AI_429_RATE     share of calls answered 429 (quota) instead, 0..1 (default 0)
  FAKE_AI_DIMS         vector length (default 1536, as production's VERTEX_EMBEDDING_DIMENSIONS)
GET /stats returns the call counts since start (calls, 429s, inputs), for the run's notes.
"""

import hashlib
import json
import math
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LATENCY = float(os.environ.get("FAKE_AI_LATENCY_MS", "250")) / 1000
JITTER = float(os.environ.get("FAKE_AI_JITTER", "0.3"))
RATE_429 = float(os.environ.get("FAKE_AI_429_RATE", "0"))
DIMS = int(os.environ.get("FAKE_AI_DIMS", "1536"))
STATS = {"calls": 0, "status_429": 0, "inputs": 0}
LOCK = threading.Lock()


def vector(text: str) -> list:
    rnd = random.Random(hashlib.sha256(text.encode("utf-8")).digest())
    v = [rnd.gauss(0, 1) for _ in range(DIMS)]
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/stats"):
            with LOCK:
                self._send(200, dict(STATS))
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(length) or b"{}")
        if not self.path.endswith("/embeddings"):
            self._send(404, {"error": {"message": "only /v1/embeddings is faked"}})
            return
        inputs = req.get("input") or []
        if isinstance(inputs, str):
            inputs = [inputs]
        time.sleep(max(0.0, LATENCY * (1 + random.uniform(-JITTER, JITTER))))
        with LOCK:
            STATS["calls"] += 1
            STATS["inputs"] += len(inputs)
            throttled = random.random() < RATE_429
            if throttled:
                STATS["status_429"] += 1
        if throttled:
            self._send(429, {"error": {"message": "fake quota exceeded", "type": "rate_limit_exceeded"}})
            return
        self._send(
            200,
            {
                "object": "list",
                "model": req.get("model", "fake"),
                "data": [{"object": "embedding", "index": i, "embedding": vector(t)} for i, t in enumerate(inputs)],
                "usage": {"prompt_tokens": sum(len(t) // 4 for t in inputs), "total_tokens": sum(len(t) // 4 for t in inputs)},
            },
        )


if __name__ == "__main__":
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()
