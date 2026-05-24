# OpenSearch Operator Commands

Quick reference for inspecting the chunk index from the dockerised dev setup. The security plugin is disabled locally ([docker-compose.yml](../docker/docker-compose.yml) — `DISABLE_SECURITY_PLUGIN=true`), so plain `curl` works with no auth. In production, prepend `-u <user>:<pass>` and use `https://`.

| What | Where |
|---|---|
| OpenSearch HTTP API | `http://localhost:9200` (host) or `http://opensearch:9200` (other containers) |
| OpenSearch Dashboards (GUI) | `http://localhost:5601` — Dev Tools tab is the equivalent of these curls |
| Physical index name | `knowledge_chunks_v1` (env `OPENSEARCH_INDEX`) |
| Stable alias the app queries | `knowledge_chunks_current` (env `OPENSEARCH_ALIAS`) |
| Postgres tracking table | `RagChunk` rows mirror what's in OpenSearch — see "Cross-check" below |

All examples below use `localhost:9200` from the host. To run from inside the python container instead, swap to `http://opensearch:9200`:

```bash
docker exec python curl -s http://opensearch:9200/_cat/indices?v
```

---

## 1. Health and connectivity

```bash
# Is OpenSearch up?
curl -s localhost:9200 | jq

# Cluster health (look for "status": "green" or "yellow")
curl -s localhost:9200/_cluster/health | jq

# Node info
curl -s localhost:9200/_cat/nodes?v
```

---

## 2. List indices and aliases

```bash
# All indices with doc count + size
curl -s 'localhost:9200/_cat/indices?v&s=index'

# Just our chunk indices
curl -s 'localhost:9200/_cat/indices/knowledge_chunks*?v'

# All aliases — which alias points to which physical index
curl -s 'localhost:9200/_cat/aliases?v'

# Where does the app's stable alias currently point?
curl -s 'localhost:9200/_alias/knowledge_chunks_current' | jq
```

The app always queries the alias, so the "current" physical index is whatever shows up under `knowledge_chunks_current`. After an embedding-dim change you'll see it repointed from `knowledge_chunks_v1` → `knowledge_chunks_v2`.

---

## 3. Document counts

```bash
# Total chunks in the active index
curl -s 'localhost:9200/knowledge_chunks_current/_count' | jq

# Same, with a filter — e.g. only chat chunks
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_count' \
  -H 'Content-Type: application/json' \
  -d '{"query": {"term": {"entity_type": "chat"}}}' | jq
```

### Breakdown by entity_type / chunk_type / embedding_model

```bash
# Count by entity_type (chat / task / note)
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search?size=0' \
  -H 'Content-Type: application/json' \
  -d '{"aggs": {"by_entity": {"terms": {"field": "entity_type", "size": 20}}}}' \
  | jq '.aggregations.by_entity.buckets'

# Count by chunk_type (chat_message, task_title_content, note_title_body, etc.)
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search?size=0' \
  -H 'Content-Type: application/json' \
  -d '{"aggs": {"by_chunk_type": {"terms": {"field": "chunk_type", "size": 20}}}}' \
  | jq '.aggregations.by_chunk_type.buckets'

# Which embedding model(s) are present — useful mid-reindex to confirm progress
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search?size=0' \
  -H 'Content-Type: application/json' \
  -d '{"aggs": {"by_model": {"terms": {"field": "embedding_model", "size": 10}}}}' \
  | jq '.aggregations.by_model.buckets'

# Count chunks per team_id (rough tenant size check)
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search?size=0' \
  -H 'Content-Type: application/json' \
  -d '{"aggs": {"by_team": {"terms": {"field": "team_id", "size": 50}}}}' \
  | jq '.aggregations.by_team.buckets'
```

---

## 4. Inspect chunks

```bash
# Peek at any 3 documents (full source)
curl -s 'localhost:9200/knowledge_chunks_current/_search?size=3' | jq '.hits.hits'

# Drop the giant embedding vector from the output for readability
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search' \
  -H 'Content-Type: application/json' \
  -d '{"size": 3, "_source": {"excludes": ["embedding"]}}' | jq '.hits.hits'

# Fetch a specific chunk by its chunk_id
curl -s 'localhost:9200/knowledge_chunks_current/_doc/<chunk_id>' | jq '._source | del(.embedding)'

# All chunks for a specific entity (e.g. one task)
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search?size=20' \
  -H 'Content-Type: application/json' \
  -d '{
        "query": {"bool": {"must": [
          {"term": {"entity_type": "task"}},
          {"term": {"entity_id": "<task-uuid>"}}
        ]}},
        "_source": {"excludes": ["embedding"]}
      }' | jq '.hits.hits'
```

---

## 5. View the index mapping (schema)

```bash
# Full mapping — useful to confirm the knn_vector dimension matches the active embedding model
curl -s 'localhost:9200/knowledge_chunks_current/_mapping' | jq

# Just the embedding field dim
curl -s 'localhost:9200/knowledge_chunks_current/_mapping' \
  | jq '.. | objects | select(.embedding?) | .embedding'

# Index settings (shard count, replicas, knn flag)
curl -s 'localhost:9200/knowledge_chunks_current/_settings' | jq
```

---

## 6. Test search behaviour

```bash
# Keyword (BM25) search over search_text
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search' \
  -H 'Content-Type: application/json' \
  -d '{
        "size": 5,
        "_source": ["entity_type", "entity_id", "chunk_type", "title"],
        "query": {"match": {"search_text": "deployment incident"}}
      }' | jq '.hits.hits'

# ACL-filtered search (only chunks visible to a specific user)
curl -s -X POST 'localhost:9200/knowledge_chunks_current/_search' \
  -H 'Content-Type: application/json' \
  -d '{
        "size": 5,
        "_source": ["entity_type", "entity_id", "title"],
        "query": {"bool": {
          "must": {"match": {"search_text": "deployment"}},
          "filter": {"term": {"acl_user_ids": "<user-uuid>"}}
        }}
      }' | jq '.hits.hits'

# k-NN vector search — you'll need a query vector of the right dim. The app
# does this end-to-end via embed_one(); for ad-hoc testing, generate one in Python:
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
import json
from origin.search_engine.embeddings import embed_one
print(json.dumps(embed_one('your query string')))
" | head -c 200
```

---

## 7. Cross-check OpenSearch vs Postgres `RagChunk`

`RagChunk` (Postgres) is the source of truth for "what we've already embedded"; OpenSearch is the queryable mirror. They should agree.

```bash
# OpenSearch count
curl -s 'localhost:9200/knowledge_chunks_current/_count' | jq '.count'

# Postgres count
docker exec python bash -c "cd /home/django && python manage.py shell -c \"
from origin.search_engine.models import RagChunk
print(RagChunk.objects.count())
\""

# What embedding_model values does RagChunk think are live?
docker exec python bash -c "cd /home/django && python manage.py shell -c \"
from collections import Counter
from origin.search_engine.models import RagChunk
print(Counter(RagChunk.objects.values_list('embedding_model', flat=True)))
\""
```

If the counts diverge significantly, the last `opensearch_reindex` was interrupted or one of the bulk batches errored. Re-run it: `docker exec python bash -c "cd /home/django && python manage.py opensearch_reindex"`.

---

## 8. Index lifecycle operations

```bash
# Delete a physical index (DESTRUCTIVE — loses all vectors; you'll need to reindex)
curl -s -X DELETE 'localhost:9200/knowledge_chunks_v1'

# Manually repoint the alias (atomic swap — used during embedding-dim migrations)
curl -s -X POST 'localhost:9200/_aliases' \
  -H 'Content-Type: application/json' \
  -d '{"actions": [
        {"remove": {"index": "knowledge_chunks_v1", "alias": "knowledge_chunks_current"}},
        {"add":    {"index": "knowledge_chunks_v2", "alias": "knowledge_chunks_current"}}
      ]}'

# Prefer the management command for normal use — it also clears stale RagChunk rows:
docker exec python bash -c "cd /home/django && python manage.py opensearch_setup --recreate"
```

Note: `opensearch_setup --recreate` does more than the raw curl — it deletes the physical index, recreates it with the current mapping, repoints the alias, AND truncates the Postgres `RagChunk` table so the next `opensearch_reindex` treats every chunk as new. Skipping the `RagChunk` cleanup leads to the empty-index-but-no-changes bug noted in [opensearch_setup.py:71-84](../backend_django/origin/search_engine/management/commands/opensearch_setup.py#L71-L84).

---

## 9. OpenSearch Dashboards (GUI)

Open <http://localhost:5601> → **Dev Tools** (left sidebar). Paste any of the above bodies as a Console request:

```
GET knowledge_chunks_current/_count

POST knowledge_chunks_current/_search?size=0
{
  "aggs": {"by_entity": {"terms": {"field": "entity_type", "size": 20}}}
}
```

Dashboards also has **Discover** (raw doc browser, filterable) and **Index Management** (visual index/alias/shards view) for click-driven exploration.

---

## 10. Reference: useful field names

From [index_config.py:21-63](../backend_django/origin/search_engine/index_config.py#L21-L63) — the mapped fields on each chunk doc:

| Field | Type | Notes |
|---|---|---|
| `chunk_id` | keyword | Also the OpenSearch `_id` |
| `entity_type` | keyword | `chat` / `task` / `note` |
| `entity_id` | keyword | UUID of the source entity |
| `chunk_type` | keyword | e.g. `chat_message`, `task_title_content`, `note_title_body` |
| `team_id` | keyword | Tenant scope |
| `acl_user_ids` | keyword | Denormalised ACL — filter with `term` |
| `chat_type` / `chat_id` / `thread_id` | keyword | Chat-only, nullable |
| `task_id` / `note_id` / `note_type` / `project_id` | keyword | Per-entity nullables |
| `title` | text | BM25-searchable |
| `search_text` | text | The chunk body embedded as the vector |
| `snippet_text` | text | Short excerpt for UI display |
| `embedding` | knn_vector | Dim must match the active provider — see [MODEL_SWITCHING.md](./MODEL_SWITCHING.md) |
| `embedding_model` | keyword | E.g. `text-embedding-3-small`, `gemini-embedding-001` |
| `index_schema_version` | keyword | Currently `v1` |
| `text_hash` | keyword | SHA-256 of `search_text` — drives the re-embed decision |
| `created_at` / `updated_at` | date | Used by freshness scoring in the agent path |
