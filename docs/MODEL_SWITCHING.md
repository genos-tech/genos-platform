# Switching Models / Providers

Operator runbook for changing the embedding model and the LLM (Agent) model used by the search engine. Both choices are env-driven and decoupled — you can swap one without touching the other.

| Layer | Env var | Options | Where it's used |
|---|---|---|---|
| Embedding | `EMBEDDING_PROVIDER` | `openai` (default), `vertex` | Chunk indexing + query embedding |
| LLM (Agent) | `LLM_PROVIDER` | `gemini` (default), `claude` | Agent answer/tool-use loop, reranker, query rewriter |

`docker exec` commands assume the local dockerised stack (`genos-platform/docker`), where the Django service container is **`genos-api`** and the app lives at `/app` (so `docker exec genos-api python manage.py <cmd>`).

## Environments at a glance

The provider is chosen **per environment** (and per service — see the reindexer notes in `RAILWAY_DEPLOY.md`). The one rule that must hold **everywhere**: the embedding provider/model used to **index** must match the one used to **query**, or document and query vectors land in different spaces and search returns noise. Keep each environment internally consistent, and **reindex whenever you switch** the embedding provider.

| Env | Embedding | LLM | Vertex auth |
|---|---|---|---|
| **Local** (docker) | `openai` *or* `vertex` | `gemini` (AI Studio key), `vertex`, or `claude` | SA **key file** mounted into `genos-api`; set `GEMINI_SA_HOST_FILE` (host path) + `GEMINI_SERVICE_ACCOUNT_FILE=/secrets/gcp-sa.json` in `docker/.env` |
| **Railway** | `openai` *or* `vertex` | same options | SA JSON base64 → `GEMINI_SA_BASE64`, decoded to a file at container start (see `RAILWAY_DEPLOY.md`) |
| **GCP** (Cloud Run) | `vertex` | `vertex` (`gemini`) | runtime **service account** via ADC — no key file |

To run **the same models everywhere** (Vertex `gemini-embedding-001` + Vertex Gemini in all three), set `EMBEDDING_PROVIDER=vertex` + `GEMINI_USE_VERTEX=true` in each; only the *auth* differs (key file locally / Railway, ADC on GCP). The embedding **model** defines the vector space, **not the region** — a chunk embedded by any env with `gemini-embedding-001@1536` is comparable everywhere, so the index stays consistent across local/Railway/GCP.

### Region gotcha (Vertex): embeddings and the LLM can need different regions

Vertex serves models **per region**, and the sets don't overlap for every model (verified July 2026 on project `amplified-album-496413-t2`):

- `gemini-embedding-001` → `us-central1`, `asia-northeast1` (regional; **not** on `global`).
- `gemini-3.5-flash` → `asia-northeast1` and the **`global`** endpoint — but **NOT `us-central1`**.
- `*-preview` LLM models (e.g. `gemini-3.1-pro-preview`) → typically **`global`** only.

`GEMINI_LOCATION` drives BOTH the embedder and the LLM. When no single region serves both, set **`GEMINI_LLM_LOCATION`** to override the LLM region only (it falls back to `GEMINI_LOCATION`), keeping embeddings on a region that serves `gemini-embedding-001`. A combo that works for everything: **`GEMINI_LOCATION=us-central1`** (embeddings) + **`GEMINI_LLM_LOCATION=global`** (flash + preview). GCP prod uses `asia-northeast1` + `global` the same way (`vertex_location` + `vertex_llm_location` in `infra/gcp`).

---

## A. Switching the embedding model

The embedding model affects every chunk stored in OpenSearch. Two flavours of change:

| Change | Index recreate? | Reindex? |
|---|---|---|
| Same dim, different model name (e.g. OpenAI → Vertex at 1536, or `text-embedding-3-small` → `gemini-embedding-001`) | No | **Yes** — every chunk re-embeds |
| Different dim (e.g. 1536 → 768 or 3072) | **Yes** — bump `OPENSEARCH_INDEX` suffix | **Yes** |

The reindex is automatic: `RagChunk.embedding_model` is checked at ingestion time and any mismatch triggers a re-embed of the chunk ([ingestion.py:144](../../genos-api/origin/search_engine/ingestion.py#L144)).

### A1. Switch from OpenAI to Vertex AI (same 1536 dim — no index recreate)

```bash
# .env (or Railway env)
EMBEDDING_PROVIDER=vertex
VERTEX_EMBEDDING_MODEL=gemini-embedding-001      # default; truncated via Matryoshka
VERTEX_EMBEDDING_DIMENSIONS=1536                  # default; matches existing index

# Reuse the same Vertex auth that the Gemini LLM uses:
GEMINI_USE_VERTEX=true
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1                       # serves gemini-embedding-001
GEMINI_LLM_LOCATION=global                        # if your LLM model isn't in
                                                  #   GEMINI_LOCATION (see region gotcha)
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json      # or use GOOGLE_APPLICATION_CREDENTIALS
```

> **Local docker:** the compose `api` service forwards these vars from `docker/.env` and bind-mounts the key read-only. Set `GEMINI_SA_HOST_FILE=/abs/host/path/sa.json` (host path, kept out of git) and `GEMINI_SERVICE_ACCOUNT_FILE=/secrets/gcp-sa.json` (the in-container path it's mounted to), then `docker compose up -d api`.

Then re-embed all existing chunks:

```bash
docker exec genos-api python manage.py opensearch_reindex
```

Expected output: `chunks_changed` ≈ `chunks_total` (every chunk's `embedding_model` differs from the previous run, so they all re-embed).

### A2. Switch back to OpenAI

```bash
# .env
EMBEDDING_PROVIDER=openai     # or just unset
OPENAI_API_KEY=sk-...
# OPENAI_EMBEDDING_MODEL and OPENAI_EMBEDDING_DIMENSIONS keep their defaults

docker exec genos-api python manage.py opensearch_reindex
```

### A3. Same provider, different model with the same dim

Example: stay on OpenAI but switch from `text-embedding-3-small` (1536) to `text-embedding-3-large` (3072).

```bash
# .env
OPENAI_EMBEDDING_MODEL=text-embedding-3-large
OPENAI_EMBEDDING_DIMENSIONS=3072

# Bump the physical index so the new dim takes effect:
OPENSEARCH_INDEX=knowledge_chunks_v3

# Recreate the index, then reindex:
docker exec genos-api python manage.py opensearch_setup --recreate
docker exec genos-api python manage.py opensearch_reindex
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

`gemini-embedding-001` is fine with batches in the current `asia-northeast1` region; this is mostly a concern if you swap to `gemini-embedding-2-preview` or a regionally restricted model. See [`vertex_embedder.py`](../../genos-api/origin/search_engine/embeddings/vertex_embedder.py) docstring.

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
docker compose up -d api    # recreate so the container re-reads docker/.env
```

No reindex, no setup command — the next `/api/v2/agent/ask` request uses Claude.

### B2. Switch back to Gemini (AI Studio)

```bash
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIza...                # from https://aistudio.google.com/apikey
GEMINI_USE_VERTEX=false               # or unset

docker compose up -d api    # recreate so the container re-reads docker/.env
```

### B3. Switch Gemini auth from AI Studio to Vertex AI

Same model family, different auth/billing. Useful when moving to GCP-native deployment.

```bash
LLM_PROVIDER=gemini
GEMINI_USE_VERTEX=true
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1
GEMINI_LLM_LOCATION=global                      # if GEMINI_MODEL isn't served in
                                                #   GEMINI_LOCATION (region gotcha)
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json    # or GOOGLE_APPLICATION_CREDENTIALS
# GEMINI_API_KEY is ignored when GEMINI_USE_VERTEX=true

docker compose up -d api    # recreate so the container re-reads docker/.env
```

Note: the service account must have `roles/aiplatform.user`.

### B4. Same provider, different model version

Example: bump `GEMINI_MODEL=gemini-3.5-flash` → `gemini-3.1-pro-preview`, or `CLAUDE_MODEL=claude-sonnet-4-6` → `claude-opus-4-7`. (Both must exist in `MODEL_CATALOG` if user-selectable.)

```bash
GEMINI_MODEL=gemini-3.1-pro-preview
GEMINI_LLM_LOCATION=global   # *-preview models are typically global-only on Vertex
# or
CLAUDE_MODEL=claude-opus-4-7

docker compose up -d api    # recreate so the container re-reads docker/.env
```

---

## C. Switching both embedding and LLM together

Just stack the env vars from sections A and B. **Order matters locally:** set env → **recreate the container so it has the new env** → run the embedding-side commands (`opensearch_setup --recreate` if dim changed, then `opensearch_reindex`). The reindex runs *inside* the container via `docker exec`, so it uses whatever env the container booted with — reindex before recreating and it re-embeds under the OLD provider.

```bash
# Example: move everything to Vertex AI / GCP-native (mirrors GCP prod)
EMBEDDING_PROVIDER=vertex
LLM_PROVIDER=gemini
GEMINI_USE_VERTEX=true
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1                  # embeddings region
GEMINI_LLM_LOCATION=global                   # LLM region (flash + preview)
GEMINI_SERVICE_ACCOUNT_FILE=/secrets/gcp-sa.json
GEMINI_SA_HOST_FILE=/abs/host/path/sa.json   # local docker: host path to mount

docker compose up -d api                             # 1. recreate: pick up new env
docker exec genos-api python manage.py opensearch_reindex   # 2. re-embed under Vertex
```

---

## Verification

After any switch, smoke-test inside the container:

```bash
# 1. Confirm the active embedder + a real query embedding end-to-end.
#    Prints e.g. "OpenAIEmbedder" or "VertexEmbedder"; a 200 from the
#    provider proves auth/region are good before you reindex.
docker exec genos-api python manage.py shell -c "
from origin.search_engine.embeddings import embed_one, _get_embedder
print('embedder:', type(_get_embedder()).__name__)
print('dims:', len(embed_one('hello world')))
"

# 2. (Vertex LLM) Confirm the Gemini model is served in the LLM region.
#    A 404 'Publisher model ... was not found' means the model isn't in
#    GEMINI_LLM_LOCATION (or GEMINI_LOCATION) — see the region gotcha above.
docker exec genos-api python manage.py shell -c "
from django.conf import settings
from origin.search_engine.llm.gemini_client import _get_client
m = settings.SEARCH_ENGINE['GEMINI_MODEL']
print(m, '->', (_get_client().models.generate_content(model=m, contents='Reply OK').text or '').strip())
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

- **Empty search results after embedding switch** → the reindex didn't run or didn't finish, OR the index vectors are from a different provider than the query path. Check the `RagChunk.embedding_model` distribution — after a clean switch every row should show the new model: `docker exec genos-api python manage.py shell -c "from origin.search_engine.models import RagChunk; from collections import Counter; print(Counter(RagChunk.objects.values_list('embedding_model', flat=True)))"`
- **HTTP 400 from Vertex during reindex** → batch size; see Section A's "Vertex batch-size gotcha".
- **`RuntimeError: Unknown EMBEDDING_PROVIDER ...`** → typo in env var; valid values are `openai` or `vertex` ([embeddings/__init__.py](../../genos-api/origin/search_engine/embeddings/__init__.py)).
- **`RuntimeError: Unknown LLM_PROVIDER ...`** → typo in env var; valid values are `gemini` or `claude` ([llm/__init__.py](../../genos-api/origin/search_engine/llm/__init__.py)).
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
GEMINI_MODEL=gemini-3.5-flash                     # default (also in MODEL_CATALOG)

# Gemini path — Mode B (Vertex AI). Also used by EMBEDDING_PROVIDER=vertex.
GEMINI_USE_VERTEX=true|false                      # default: false
GEMINI_PROJECT=<gcp-project-id>
GEMINI_LOCATION=us-central1                       # default; drives EMBEDDINGS + LLM
GEMINI_LLM_LOCATION=                              # optional: LLM-only region override
                                                  #   (falls back to GEMINI_LOCATION).
                                                  #   Set to `global` for a *-preview
                                                  #   or a flash not served in your
                                                  #   embedding region — see region gotcha.
GEMINI_SERVICE_ACCOUNT_FILE=/path/to/sa.json      # or GOOGLE_APPLICATION_CREDENTIALS
# Local docker only: host path of the SA key, bind-mounted read-only to
# GEMINI_SERVICE_ACCOUNT_FILE by docker-compose. Keep out of git.
GEMINI_SA_HOST_FILE=/abs/host/path/sa.json
# Railway only: base64 of the SA JSON, decoded to a file at container start.
GEMINI_SA_BASE64=<base64>

# Claude path
CLAUDE_API_KEY=sk-ant-...
CLAUDE_MODEL=claude-sonnet-4-6                    # default
CLAUDE_MAX_TOKENS=4096                            # default

# --- Index (only relevant when changing embedding dim) ---
OPENSEARCH_INDEX=knowledge_chunks_v1              # bump suffix on dim change
OPENSEARCH_ALIAS=knowledge_chunks_current         # stable; what the app queries
```
