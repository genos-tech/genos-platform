# OpenSearch MVP Search Engine — Implementation Notes

Companion to [`02_opensearch_mvp_search_engine_design.md`](./02_opensearch_mvp_search_engine_design.md). That doc is the design intent; this doc describes what was actually built, where the code lives, and how to operate / verify it.

---

## 1. What was built

A chunk-based hybrid search engine over **chats** (DM / GM / MDM / PM, including threads), **tasks** (with comments), and **notes** (Chat / Task / Personal). Single search API returns entity IDs — no LLM answers yet, but the index is shaped for future RAG.

```
User query
  ↓
POST /api/v2/search/
  ↓
embed query (OpenAI)        ┐
keyword search (BM25)       ├── OpenSearch
vector search (k-NN, HNSW)  ┘
  ↓
Reciprocal Rank Fusion (RRF, k=60)
  ↓
Group by entity (chat / task / note)
  ↓
Return top N
```

### Architectural decisions (and how they differ from the design doc)

| Topic | What we did | Why |
|---|---|---|
| Hybrid implementation | App-side RRF | Easier to debug; design doc Option B |
| Chat chunking | `chat_message` + `chat_thread_window` | Skip LLM-generated `chat_thread_summary` for MVP |
| Task chunking | `task_title_content` + `task_comment` | Skip `task_metadata_summary` / `task_timeline_summary` |
| Note chunking | One `note_title_body` chunk per note | Skip section parsing — note bodies are BlockNote JSON without strong heading metadata |
| ACL | Denormalized `acl_user_ids: [uuid]` per chunk | Single `terms` filter at query time, no joins |
| Embedding model | OpenAI `text-embedding-3-small` (1536-dim) | Cheap, multilingual-decent |
| Ingestion | Django management command (cron-friendly) | Will migrate to Kafka later |

---

## 2. Code layout

```
backend_django/origin/search_engine/
├── __init__.py                       # Django sub-app
├── apps.py                           # SearchEngineConfig (label="search_engine")
├── models.py                         # RagChunk tracking table
├── migrations/0001_initial.py
├── opensearch_client.py              # opensearchpy client singleton
├── index_config.py                   # index settings + mapping (INDEX_SCHEMA_VERSION="v1")
├── text_extraction.py                # BlockNote JSONField → plaintext
├── embeddings.py                     # OpenAI embedding wrapper (batched + retried)
├── chunkers/
│   ├── base.py                       # Chunk dataclass + chat/note type codes
│   ├── chat_chunker.py               # iter_all_chat_chunks(since=...)
│   ├── task_chunker.py               # iter_task_chunks(since=...)
│   └── note_chunker.py               # iter_all_note_chunks(since=...)
├── ingestion.py                      # orchestrator: diff against RagChunk, embed, bulk-index, delete stale
├── search.py                         # hybrid search + RRF + entity grouping
├── views.py                          # POST /api/v2/search/
├── urls.py
└── management/commands/
    ├── opensearch_setup.py           # create index + alias (idempotent; --recreate to wipe)
    └── opensearch_reindex.py         # full / incremental ingestion; --dry-run, --since-minutes
```

Touched outside the sub-app:

- [`backend_django/apis/settings.py`](../backend_django/apis/settings.py) — added `"origin.search_engine"` to `INSTALLED_APPS` and a new `SEARCH_ENGINE` config dict (env-driven)
- [`backend_django/apis/urls.py`](../backend_django/apis/urls.py) — included `origin.search_engine.urls`
- [`docker/python/Dockerfile`](../docker/python/Dockerfile) and [`backend_django/docs/requirements.txt`](../backend_django/docs/requirements.txt) — added `opensearch-py==3.0.0`, `openai==2.5.0`
- [`docker/docker-compose.yml`](../docker/docker-compose.yml) — OpenSearch 3.6 + OpenSearch Dashboards services (already in place)

---

## 3. Index design

Physical index: **`knowledge_chunks_v1`**
Alias the app queries: **`knowledge_chunks_current`** → `knowledge_chunks_v1`

Each OpenSearch document = one searchable chunk. The fields you'll care about most:

| Field | Purpose |
|---|---|
| `chunk_id` | doc `_id`; e.g. `chat:dm:5:thread:9:window`, `task:123:comment:4` |
| `entity_type` | `"chat"` / `"task"` / `"note"` — grouping key |
| `entity_id` | API-level group; e.g. `pm:1`, `pm:1:thread:3`, `task:123`, `note:personal:42` |
| `chunk_type` | `chat_message` / `chat_thread_window` / `task_title_content` / `task_comment` / `note_title_body` |
| `team_id` | tenant boundary (UUID) — **mandatory filter** |
| `acl_user_ids` | list of user UUIDs allowed to read this chunk — **mandatory filter** |
| `title`, `search_text`, `snippet_text` | text fields (BM25) |
| `embedding` | 1536-dim k-NN vector (HNSW, cosine) |
| `related_entity_ids` | cross-references; e.g. a task chunk includes its linked chat thread, a chat-message chunk includes any `task:N` the message was promoted to |
| `chat_type`, `chat_id`, `thread_id`, `task_id`, `note_id`, `note_type`, `project_id` | denormalized for filtering / response shaping |
| `text_hash`, `embedding_model`, `index_schema_version`, `source_version`, `created_at`, `updated_at` | bookkeeping |

Tracking table in Postgres: `search_engine_ragchunk` (one row per OpenSearch document). The ingestion pipeline uses `text_hash` and `embedding_model` columns to decide whether a re-embed is needed; it tracks per-entity chunk-id sets to detect stale chunks that need to be deleted from OpenSearch.

---

## 4. Setup runbook

### 4.1 First-time setup

1. **Set the OpenAI API key.** Add to the `python` service environment in [`docker/docker-compose.yml`](../docker/docker-compose.yml) (or pass via `docker exec -e`):

   ```yaml
   backend:
     environment:
       OPENAI_API_KEY: "sk-..."
   ```

   Restart the container after editing compose.

2. **Create the index + alias** (idempotent; safe to re-run):

   ```bash
   docker exec -w /home/django python python manage.py opensearch_setup
   ```

   Use `--recreate` to wipe and rebuild the physical index (e.g. when changing the mapping or the embedding dimension).

3. **Apply migrations** (the `RagChunk` model migration is already in the repo):

   ```bash
   docker exec -w /home/django python python manage.py migrate
   ```

4. **First reindex.** This walks every chat / task / note in Postgres, embeds them via OpenAI, and bulk-indexes to OpenSearch:

   ```bash
   docker exec -w /home/django python python manage.py opensearch_reindex
   ```

   You can dry-run first to see what *would* happen without spending OpenAI quota:

   ```bash
   docker exec -w /home/django python python manage.py opensearch_reindex --dry-run
   ```

### 4.2 Crontab for incremental updates

Run every 5 minutes; re-process anything that changed in the last 10 minutes (10-minute window gives a 5-minute overlap that's harmless because hash-based dedup skips unchanged chunks):

```cron
*/5 * * * * docker exec -w /home/django python python manage.py opensearch_reindex --since-minutes 10
```

Other useful flags:

```bash
# only re-ingest tasks
python manage.py opensearch_reindex --entity-types task

# explicit lower bound
python manage.py opensearch_reindex --since 2026-05-15T00:00:00+00:00
```

---

## 5. Verifying it works

Two parts:

1. **Operational health** — is OpenSearch up? Does the index exist with the right mapping and document count?
2. **Functional correctness** — does ingestion produce the expected chunks? Does a query come back with the right hits?

### 5.1 Operational health (talk to OpenSearch directly)

OpenSearch is exposed at `http://opensearch:9200` inside the docker network and on `http://localhost:9200` from the host. Easiest to `docker exec` into the opensearch container:

```bash
# Cluster up + version
docker exec opensearch curl -s "http://localhost:9200/" | head -20

# What indexes exist? (the one you want is knowledge_chunks_v1)
docker exec opensearch curl -s "http://localhost:9200/_cat/indices?v"

# Aliases — confirm knowledge_chunks_current → knowledge_chunks_v1
docker exec opensearch curl -s "http://localhost:9200/_cat/aliases?v"

# How many docs are in the index?
docker exec opensearch curl -s "http://localhost:9200/knowledge_chunks_current/_count?pretty"

# What does the mapping look like? (confirm embedding dimension matches OPENAI_EMBEDDING_DIMENSIONS)
docker exec opensearch curl -s "http://localhost:9200/knowledge_chunks_current/_mapping?pretty"

# Peek at sample docs
docker exec opensearch curl -s "http://localhost:9200/knowledge_chunks_current/_search?pretty&size=3"

# Same view in a browser: OpenSearch Dashboards
#   http://localhost:5601  → Dev Tools → run any of the above queries
```

A healthy state right after `opensearch_setup` + `opensearch_reindex`:

- `_cat/indices` shows `green open knowledge_chunks_v1` with `docs.count` matching the number of chunks reported by the reindex command.
- `_cat/aliases` shows `knowledge_chunks_current → knowledge_chunks_v1`.
- `_mapping` shows `embedding` of type `knn_vector` with `dimension: 1536` (or whatever `OPENAI_EMBEDDING_DIMENSIONS` is set to).
- Sample `_search` results contain `embedding` arrays of floats — proof embeddings made it in.

### 5.2 Functional verification

#### A. Dry-run the chunkers (no OpenAI, no OpenSearch writes)

Useful for catching schema regressions or text-extraction bugs against real Postgres data:

```bash
docker exec -w /home/django python python manage.py opensearch_reindex --dry-run
```

Output looks like:

```
Full reindex starting...
(dry-run: no embeddings, no writes)
Reindex complete.
{
  "entities_processed": 12,
  "chunks_total": 23,
  "chunks_new": 23,
  "chunks_changed": 0,
  "chunks_unchanged": 0,
  "chunks_deleted": 0,
  "errors": []
}
```

If you see `errors: [...]`, a specific entity failed — the error string identifies which one, and the pipeline continues past it.

#### B. Real reindex

```bash
docker exec -w /home/django python python manage.py opensearch_reindex
```

The same stats block prints. After two reindexes in a row with no DB changes, you should see `chunks_unchanged` jump and `chunks_new` / `chunks_changed` drop to zero — that's the hash-based skip working.

#### C. Search from the Django shell (no HTTP needed)

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.search import search

# Pick a real team_id + user_id from your data.
res = search(
    query='Status WIP',
    team_id='6f9de2de-faac-4eff-9034-e5a8e1764da2',
    user_id='a153988d-7221-4acb-b1ca-9e778ceedec5',
    use_vector=False,   # set True once OPENAI_API_KEY is configured
)
for r in res['results'][:5]:
    print(r['entity_type'], r['entity_id'], 'score=%.3f' % r['score'])
    print('  ', r['snippet'][:100])
"
```

Useful flags on `search(...)`:
- `use_vector=False` → keyword-only mode (works without an OpenAI key).
- `entity_types=['chat']` → narrow to one type.
- `date_from='2026-05-01T00:00:00Z'`, `date_to='...'` → time-bounded search.

#### D. Search via the REST endpoint

```bash
# 1. Get a JWT for the user (signin endpoint already exists in the app)
TOKEN=$(curl -sS -X POST http://localhost:8889/api/v2/user/signin/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"..."}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access'])")

# 2. Search
curl -sS -X POST http://localhost:8889/api/v2/search/ \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "payment retry failure",
    "team_id": "<your team uuid>",
    "entity_types": ["chat","task","note"],
    "limit": 20
  }' | python -m json.tool
```

The endpoint resolves `user_id` from the JWT and uses it for ACL filtering — clients do not pass it explicitly.

#### E. Smoke-test the embedding pipeline in isolation

If a reindex fails, the most common cause is a bad `OPENAI_API_KEY`. Isolate that:

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.embeddings import embed_one
print('len:', len(embed_one('hello world')))   # should print 1536
"
```

If this prints `1536`, OpenAI access is good. If it raises `RuntimeError: OPENAI_API_KEY is not configured`, fix the env var. Other OpenAI errors (`401 invalid_api_key`, rate limits, etc.) surface here too with a clear message.

### 5.3 Common failure modes

| Symptom | Likely cause | Fix |
|---|---|---|
| `RuntimeError: OPENAI_API_KEY is not configured` | Env var missing | Set `OPENAI_API_KEY` in `docker-compose.yml` `backend.environment`, restart container |
| Reindex says `errors: ["chat/dm:5:thread:9: ..."]` | One entity blew up the chunker — others continued | Check log for the traceback; usually a bad JSONField in source data |
| Search returns `[]` even though docs exist | `team_id` or `user_id` filter rejects everything (ACL is mandatory) | Confirm `acl_user_ids` on a sample doc with `_search` query; user must be in the list |
| `_cat/indices` doesn't show `knowledge_chunks_v1` | Setup wasn't run | `python manage.py opensearch_setup` |
| Embedding dimension mismatch error from OpenSearch | Mapping `dimension` ≠ embedding output | Bump `OPENSEARCH_INDEX` suffix (e.g. `_v2`), run `opensearch_setup`, full reindex |
| `helpers.bulk` reports errors | Usually doc rejected by mapping (e.g. wrong field type) | Inspect logged error; the pipeline continues, but those chunks are missing |

---

## 6. Settings reference

All env vars (with defaults) — see [`SEARCH_ENGINE` block in `settings.py`](../backend_django/apis/settings.py):

| Env var | Default | Purpose |
|---|---|---|
| `OPENSEARCH_HOST` | `opensearch` | Hostname inside the docker network |
| `OPENSEARCH_PORT` | `9200` | |
| `OPENSEARCH_USE_SSL` | `false` | Set to `true` in production |
| `OPENSEARCH_INDEX` | `knowledge_chunks_v1` | Physical index name — bump suffix for mapping or model changes |
| `OPENSEARCH_ALIAS` | `knowledge_chunks_current` | Stable alias the app queries |
| `OPENAI_API_KEY` | *(required)* | OpenAI account key |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | Bump alongside `OPENSEARCH_INDEX` if you change this |
| `OPENAI_EMBEDDING_DIMENSIONS` | `1536` | Must match the model's output dimension and the mapping |
| `SEARCH_BULK_BATCH_SIZE` | `200` | OpenSearch `_bulk` chunk size |
| `SEARCH_EMBEDDING_BATCH_SIZE` | `100` | Max texts per OpenAI `/v1/embeddings` call |

---

## 7. Future evolution

Hooks already in place for the next phases of the design doc (Search → Detail Fetch → Relationship-Aware RAG → RAG Assistant → Agentic AI):

- **Detail fetch:** each search result carries `entity_id` already in the shape expected by the existing detail endpoints (e.g. `entity_id="task:123"` ↔ `GET /api/v2/task/123`).
- **Relationships:** every chunk stores `related_entity_ids`. A chat-message chunk that was promoted to a task carries `["task:N"]`; a task chunk that lives under a chat thread carries `["chat:pm:5:thread:9"]`. Two-hop expansion is a `terms` query away.
- **Schema migration:** index alias decouples client code from the physical index name; bumping the embedding model is a `OPENSEARCH_INDEX=knowledge_chunks_v2` + setup + full reindex + atomic alias repoint.
- **Migration to Kafka:** `origin.search_engine.ingestion.ingest_all(...)` is the single entry point; a Kafka consumer would call the same function (or its inner per-entity helper) with a `since` derived from the event.

What's **not** done and intentionally deferred:

- LLM answer generation, reranking, agents.
- Japanese-specific analyzer (the current `text` fields use OpenSearch defaults; the design doc flags this for later).
- Chat thread / task timeline LLM summaries.
- Note section / heading-aware chunking.
- Click-through logging and search evaluation harness.
