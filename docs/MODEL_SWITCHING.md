# Switching Models / Providers

Operator runbook for changing the embedding model and the LLM (Agent) model used by the search engine. Both choices are env-driven and decoupled — you can swap one without touching the other.

| Layer | Env var | Options | Where it's used |
|---|---|---|---|
| Embedding | `EMBEDDING_PROVIDER` | `openai` (default), `vertex` | Chunk indexing + query embedding |
| LLM (Agent) | `LLM_PROVIDER` | `gemini` (default), `claude` | Agent answer/tool-use loop, reranker, query rewriter |

All commands assume the dockerised dev setup. In production (Railway), set the same env vars on the service and redeploy — no extra commands are required beyond the reindex (only relevant for embedding changes).

---

## A. Switching the embedding model

The embedding model affects every chunk stored in OpenSearch. Two flavours of change:

| Change | Index recreate? | Reindex? |
|---|---|---|
| Same dim, different model name (e.g. OpenAI → Vertex at 1536, or `text-embedding-3-small` → `gemini-embedding-001`) | No | **Yes** — every chunk re-embeds |
| Different dim (e.g. 1536 → 768 or 3072) | **Yes** — bump `OPENSEARCH_INDEX` suffix | **Yes** |

The reindex is automatic: `RagChunk.embedding_model` is checked at ingestion time and any mismatch triggers a re-embed of the chunk ([ingestion.py:144](../backend_django/origin/search_engine/ingestion.py#L144)).

### A1. Switch from OpenAI to Vertex AI (same 1536 dim — no index recreate)

```bash
# .env (or Railway env)
EMBEDDING_PROVIDER=vertex
VERTEX_EMBEDDING_MODEL=gemini-embedding-001      # default; truncated via Matryoshka
VERTEX_EMBEDDING_DIMENSIONS=1536                  # default; matches existing index

# Reuse the same Vertex auth that the Gemini LLM uses:
GEMINI_USE_VERTEX=true
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1                       # or your region
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json      # or use GOOGLE_APPLICATION_CREDENTIALS
```

Then re-embed all existing chunks:

```bash
docker exec python bash -c "cd /home/django && python manage.py opensearch_reindex"
```

Expected output: `chunks_changed` ≈ `chunks_total` (every chunk's `embedding_model` differs from the previous run, so they all re-embed).

### A2. Switch back to OpenAI

```bash
# .env
EMBEDDING_PROVIDER=openai     # or just unset
OPENAI_API_KEY=sk-...
# OPENAI_EMBEDDING_MODEL and OPENAI_EMBEDDING_DIMENSIONS keep their defaults

docker exec python bash -c "cd /home/django && python manage.py opensearch_reindex"
```

### A3. Same provider, different model with the same dim

Example: stay on OpenAI but switch from `text-embedding-3-small` (1536) to `text-embedding-3-large` (3072).

```bash
# .env
OPENAI_EMBEDDING_MODEL=text-embedding-3-large
OPENAI_EMBEDDING_DIMENSIONS=3072

# Bump the physical index so the new dim takes effect:
OPENSEARCH_INDEX=knowledge_chunks_v2

# Recreate the index, then reindex:
docker exec python bash -c "cd /home/django && python manage.py opensearch_setup --recreate"
docker exec python bash -c "cd /home/django && python manage.py opensearch_reindex"
```

The `--recreate` wipes the old physical index and rebuilds it with the new `knn_vector.dimension`. The `OPENSEARCH_ALIAS` (`knowledge_chunks_current`) is repointed to the new physical index, so the query path picks it up with no code change.

### A4. Vertex with a different dimension

`gemini-embedding-001` is natively 3072-dim, truncatable via Matryoshka to any size:

```bash
EMBEDDING_PROVIDER=vertex
VERTEX_EMBEDDING_MODEL=gemini-embedding-001
VERTEX_EMBEDDING_DIMENSIONS=3072        # or 768, etc.
OPENSEARCH_INDEX=knowledge_chunks_v2    # bump because dim changed
```

Then run `opensearch_setup --recreate` + `opensearch_reindex` as in A3.

### Vertex batch-size gotcha

If you see `HTTP 400 "instances must contain at most 1 element"` during reindex, the Vertex model you picked has a per-request batch limit lower than the default `EMBEDDING_BATCH_SIZE=100`. Fix:

```bash
SEARCH_EMBEDDING_BATCH_SIZE=1
```

`gemini-embedding-001` is fine with batches in the current `asia-northeast1` region; this is mostly a concern if you swap to `gemini-embedding-2-preview` or a regionally restricted model. See [`vertex_embedder.py`](../backend_django/origin/search_engine/embeddings/vertex_embedder.py) docstring.

---

## B. Switching the LLM (Agent) model

The LLM model affects the agent answer loop, the optional reranker, and the optional query rewriter. **No reindex needed** — only ephemeral request-time calls change.

### B1. Switch from Gemini to Claude

```bash
LLM_PROVIDER=claude
CLAUDE_API_KEY=sk-ant-...
CLAUDE_MODEL=claude-sonnet-4-6        # default; override per release
CLAUDE_MAX_TOKENS=4096                # default
```

Restart the Django container so the worker process re-reads env:

```bash
docker restart python
```

No reindex, no setup command — the next `/api/v2/agent/ask` request uses Claude.

### B2. Switch back to Gemini (AI Studio)

```bash
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIza...                # from https://aistudio.google.com/apikey
GEMINI_USE_VERTEX=false               # or unset

docker restart python
```

### B3. Switch Gemini auth from AI Studio to Vertex AI

Same model family, different auth/billing. Useful when moving to GCP-native deployment.

```bash
LLM_PROVIDER=gemini
GEMINI_USE_VERTEX=true
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json    # or GOOGLE_APPLICATION_CREDENTIALS
# GEMINI_API_KEY is ignored when GEMINI_USE_VERTEX=true

docker restart python
```

Note: the service account must have `roles/aiplatform.user`.

### B4. Same provider, different model version

Example: bump `GEMINI_MODEL=gemini-2.5-flash` → `gemini-2.5-pro`, or `CLAUDE_MODEL=claude-sonnet-4-6` → `claude-opus-4-7`.

```bash
GEMINI_MODEL=gemini-2.5-pro
# or
CLAUDE_MODEL=claude-opus-4-7

docker restart python
```

---

## C. Switching both embedding and LLM together

Just stack the env vars from sections A and B. Order: set env, then run the embedding-side commands (`opensearch_setup --recreate` if dim changed, then `opensearch_reindex`), then restart Django.

```bash
# Example: move everything to Vertex AI / GCP-native
EMBEDDING_PROVIDER=vertex
LLM_PROVIDER=gemini
GEMINI_USE_VERTEX=true
GEMINI_PROJECT=<gcp-project-id>
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json

docker exec python bash -c "cd /home/django && python manage.py opensearch_reindex"
docker restart python
```

---

## Verification

After any switch, smoke-test inside the container:

```bash
# 1. Confirm the active embedding model + dim
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.embeddings import (
    get_active_embedding_model_name,
    get_active_embedding_dimensions,
)
print('embedding model:', get_active_embedding_model_name())
print('embedding dim:', get_active_embedding_dimensions())
"

# 2. Confirm a real query embedding works end-to-end
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.embeddings import embed_one
v = embed_one('hello world')
print('got vector of dim:', len(v))
"

# 3. Hit the search endpoint to confirm OpenSearch returns hits with the new index
curl -s -X POST http://localhost:8890/api/v2/search/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <jwt>" \
  -d '{"query": "any seeded query string"}' | jq '.'

# 4. Hit the agent endpoint to confirm the LLM swap
curl -s -X POST http://localhost:8890/api/v2/agent/ask \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <jwt>" \
  -d '{"query": "what tasks do I have?"}' | jq '.'
```

### What to watch out for

- **Empty search results after embedding switch** → the reindex didn't run or didn't finish. Check `RagChunk` rows still have the old `embedding_model` value: `docker exec python bash -c "cd /home/django && python manage.py shell -c \"from origin.search_engine.models import RagChunk; from collections import Counter; print(Counter(RagChunk.objects.values_list('embedding_model', flat=True)))\""`
- **HTTP 400 from Vertex during reindex** → batch size; see Section A's "Vertex batch-size gotcha".
- **`RuntimeError: Unknown EMBEDDING_PROVIDER ...`** → typo in env var; valid values are `openai` or `vertex` ([embeddings/__init__.py](../backend_django/origin/search_engine/embeddings/__init__.py)).
- **`RuntimeError: Unknown LLM_PROVIDER ...`** → typo in env var; valid values are `gemini` or `claude` ([llm/__init__.py](../backend_django/origin/search_engine/llm/__init__.py)).
- **Vertex auth errors** (`PermissionDenied`, `Unauthenticated`) → service account missing `roles/aiplatform.user`, or `GEMINI_SERVICE_ACCOUNT_FILE` path not mounted into the container.

---

## Reference: full env-var matrix

```bash
# --- Embedding ---
EMBEDDING_PROVIDER=openai|vertex                  # default: openai

# OpenAI path
OPENAI_API_KEY=sk-...
OPENAI_EMBEDDING_MODEL=text-embedding-3-small     # default
OPENAI_EMBEDDING_DIMENSIONS=1536                  # default

# Vertex path (requires GEMINI_USE_VERTEX=true)
VERTEX_EMBEDDING_MODEL=gemini-embedding-001       # default
VERTEX_EMBEDDING_DIMENSIONS=1536                  # default (Matryoshka-truncated from 3072)

# Shared
SEARCH_EMBEDDING_BATCH_SIZE=100                   # lower if Vertex returns 400

# --- LLM (Agent) ---
LLM_PROVIDER=gemini|claude                        # default: gemini

# Gemini path — Mode A (AI Studio)
GEMINI_API_KEY=AIza...
GEMINI_MODEL=gemini-2.5-flash                     # default

# Gemini path — Mode B (Vertex AI). Also used by EMBEDDING_PROVIDER=vertex.
GEMINI_USE_VERTEX=true|false                      # default: false
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1                       # default
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json      # or GOOGLE_APPLICATION_CREDENTIALS

# Claude path
CLAUDE_API_KEY=sk-ant-...
CLAUDE_MODEL=claude-sonnet-4-6                    # default
CLAUDE_MAX_TOKENS=4096                            # default

# --- Index (only relevant when changing embedding dim) ---
OPENSEARCH_INDEX=knowledge_chunks_v1              # bump suffix on dim change
OPENSEARCH_ALIAS=knowledge_chunks_current         # stable; what the app queries
```
