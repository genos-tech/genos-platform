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

It also answers Vertex AI embeddings (`.../models/<m>:predict`, for `GOOGLE_VERTEX_BASE_URL=http://<this>:8080`), and
fakes the Gemini REST API for the assistant (`GEMINI_API_KEY=fake GOOGLE_GEMINI_BASE_URL=http://<this>:8080`
on the scratch API): `models/<m>:generateContent` and `models/<m>:streamGenerateContent?alt=sse`.
  FAKE_LLM_TTFT_MS     time to the first chunk (default 1500)
  FAKE_LLM_CHUNKS      answer chunks per call (default 20), FAKE_LLM_CHUNK_GAP_MS between them (default 80)
  FAKE_LLM_TOOL_FIRST  1 = the first call of a run answers with a call to the first declared tool whose name
                       contains "search" (args {"query": <the question>}); the call after its result answers in text
  FAKE_LLM_429_RATE    share of LLM calls answered 429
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
TTFT = float(os.environ.get("FAKE_LLM_TTFT_MS", "1500")) / 1000
CHUNKS = int(os.environ.get("FAKE_LLM_CHUNKS", "20"))
CHUNK_GAP = float(os.environ.get("FAKE_LLM_CHUNK_GAP_MS", "80")) / 1000
TOOL_FIRST = os.environ.get("FAKE_LLM_TOOL_FIRST") == "1"
LLM_429 = float(os.environ.get("FAKE_LLM_429_RATE", "0"))
STATS = {"calls": 0, "status_429": 0, "inputs": 0, "llm_calls": 0, "llm_429": 0, "llm_tool_calls": 0}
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
        if ":generateContent" in self.path or ":streamGenerateContent" in self.path:
            self._llm(req, stream=":streamGenerateContent" in self.path)
            return
        if self.path.endswith(":predict"):  # Vertex AI embeddings (GOOGLE_VERTEX_BASE_URL=http://<this>:8080)
            self._vertex_embed(req)
            return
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

    def _vertex_embed(self, req):
        texts = [i.get("content", "") for i in req.get("instances") or []]
        dims = int((req.get("parameters") or {}).get("outputDimensionality") or DIMS)
        time.sleep(max(0.0, LATENCY * (1 + random.uniform(-JITTER, JITTER))))
        with LOCK:
            STATS["calls"] += 1
            STATS["inputs"] += len(texts)
            throttled = random.random() < RATE_429
            if throttled:
                STATS["status_429"] += 1
        if throttled:
            self._send(429, {"error": {"code": 429, "message": "fake quota", "status": "RESOURCE_EXHAUSTED"}})
            return
        self._send(200, {"predictions": [{"embeddings": {"values": vector(t)[:dims], "statistics": {"token_count": len(t) // 4}}}
                                         for t in texts]})

    def _llm(self, req, stream):
        with LOCK:
            STATS["llm_calls"] += 1
            throttled = random.random() < LLM_429
            if throttled:
                STATS["llm_429"] += 1
        if throttled:
            time.sleep(0.05)
            self._send(429, {"error": {"code": 429, "message": "fake quota", "status": "RESOURCE_EXHAUSTED"}})
            return
        contents = req.get("contents") or []
        answered_tool = any("functionResponse" in p for c in contents for p in c.get("parts", []))
        question = ""
        for c in contents:
            for part in c.get("parts", []):
                if c.get("role") == "user" and part.get("text"):
                    question = part["text"]
        tool = None
        if TOOL_FIRST and not answered_tool:
            for t in req.get("tools") or []:
                for d in t.get("functionDeclarations") or t.get("function_declarations") or []:
                    if tool is None and "search" in d.get("name", ""):
                        tool = d["name"]
        usage = {"promptTokenCount": 800, "candidatesTokenCount": 10 * CHUNKS, "totalTokenCount": 800 + 10 * CHUNKS}

        def chunk(parts, last):
            c = {"content": {"role": "model", "parts": parts}, "index": 0}
            if last:
                c["finishReason"] = "STOP"
            return {"candidates": [c], "usageMetadata": usage, "modelVersion": "fake"}

        time.sleep(max(0.0, TTFT * (1 + random.uniform(-JITTER, JITTER))))
        if tool:
            with LOCK:
                STATS["llm_tool_calls"] += 1
            bodies = [chunk([{"functionCall": {"name": tool, "args": {"query": question[:200] or "status"}}}], True)]
        else:
            bodies = [chunk([{"text": f"Fake answer part {i} about the question. "}], i == CHUNKS - 1) for i in range(CHUNKS)]
        if not stream:
            merged = "".join(b["candidates"][0]["content"]["parts"][0].get("text", "") for b in bodies)
            self._send(200, chunk([{"text": merged}], True) if not tool else bodies[0])
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for i, b in enumerate(bodies):
                if i:
                    time.sleep(CHUNK_GAP)
                self.wfile.write(b"data: " + json.dumps(b).encode() + b"\r\n\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True


if __name__ == "__main__":
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()
