# MVP Design: Simple OpenSearch-Based Search Engine for Future RAG and Agentic AI

## 1. Purpose

The initial goal is to build a simple but solid search engine for internal data.

The system should allow users to search using either:

- Keywords
- Natural language queries

The search engine should return matching internal entities:

- `chat_id`
- `task_id`
- `note_id`

At this MVP stage, the system does **not** need to generate LLM answers.  
It only needs to find relevant chat, task, or note entities.

However, the MVP should be designed as the foundation for future phases:

```text
Search Engine MVP
  ↓
Search + Detail Fetch
  ↓
Relationship-Aware RAG
  ↓
RAG Assistant
  ↓
Agentic AI
```

The most important principle is:

```text
The MVP API can be simple,
but the data and index design must be future-ready.
```

---

## 2. MVP Goal

The MVP should support this basic flow:

```text
User query
  ↓
Search API
  ↓
OpenSearch keyword + vector search
  ↓
Ranked search results
  ↓
Group results by entity_id
  ↓
Return chat_id / task_id / note_id
  ↓
Application fetches full data from PostgreSQL
```

Example user queries:

```text
payment retry failure
Why did the payment failure happen?
Find the task about API rate limits
決済失敗について議論していたチャットを探したい
```

Example response:

```json
{
  "query": "payment retry failure",
  "results": [
    {
      "entity_type": "task",
      "entity_id": "task-123",
      "title": "Investigate payment retry failure",
      "best_matched_chunk_id": "task:task-123:title_description",
      "matched_chunk_types": ["task_title_description", "task_comment"],
      "snippet": "Payment retry failed because the external API returned rate limit errors...",
      "score": 0.91,
      "updated_at": "2026-05-08T10:20:00Z"
    },
    {
      "entity_type": "note",
      "entity_id": "note-456",
      "title": "Payment Retry Design",
      "best_matched_chunk_id": "note:note-456:section-3",
      "matched_chunk_types": ["note_section"],
      "snippet": "The retry strategy should handle API rate limits...",
      "score": 0.84,
      "updated_at": "2026-05-07T15:30:00Z"
    },
    {
      "entity_type": "chat",
      "entity_id": "thread-789",
      "title": "Payment incident discussion",
      "best_matched_chunk_id": "chat:thread-789:summary",
      "matched_chunk_types": ["chat_thread_summary"],
      "snippet": "The team discussed whether the payment failures were caused by API rate limits...",
      "score": 0.79,
      "updated_at": "2026-05-06T09:45:00Z"
    }
  ]
}
```

The system returns IDs and metadata.  
The full chat, task, or note content should still be fetched from PostgreSQL.

---

## 3. Core Design Principle

Even though the MVP only returns entity IDs, OpenSearch should index **chunks**, not whole entities.

```text
OpenSearch document = searchable chunk
API response = grouped entity result
```

This design is important because future RAG and Agentic AI systems need chunk-level context.

For example:

```text
note-1
  ├─ note:note-1:chunk-1
  ├─ note:note-1:chunk-2
  └─ note:note-1:chunk-3

task-1
  ├─ task:task-1:title_description
  ├─ task:task-1:comments_recent
  └─ task:task-1:timeline_summary

chat-thread-1
  ├─ chat:thread-1:summary
  ├─ chat:thread-1:window-1
  └─ chat:thread-1:window-2
```

Search is performed against chunks.  
Results are grouped by `entity_type + entity_id` before being returned to the user.

---

## 4. Recommended OpenSearch Index

Use a single chunk-based index for the MVP:

```text
knowledge_chunks_v1
```

Use an alias so future migrations are easier:

```text
knowledge_chunks_current -> knowledge_chunks_v1
```

Application code should query the alias, not the physical index name.

This allows future changes such as:

- Schema changes
- Embedding model changes
- Analyzer changes
- Chunking strategy changes
- Reindexing
- Zero-downtime index migration

Future versions may look like:

```text
knowledge_chunks_v1
knowledge_chunks_v2
knowledge_chunks_v3
```

---

## 5. OpenSearch Document Schema

Each OpenSearch document should represent one searchable chunk.

Recommended MVP schema:

```json
{
  "chunk_id": "note:note-1:chunk-3",
  "entity_type": "note",
  "entity_id": "note-1",
  "chunk_type": "note_section",
  "title": "Payment Retry Design",
  "search_text": "The retry strategy should handle API rate limits...",
  "summary": "Retry strategy for payment failures",
  "snippet_text": "The retry strategy should handle API rate limits...",
  "embedding": [0.01, -0.02, 0.03],
  "related_entity_ids": ["task:task-1", "chat:thread-1"],
  "created_at": "2026-05-09T00:00:00Z",
  "updated_at": "2026-05-09T00:00:00Z",
  "source_version": 12,
  "text_hash": "sha256:...",
  "embedding_model": "text-embedding-3-small",
  "index_schema_version": "v1",
  "acl": ["team:engineering", "user:ken"]
}
```

Important fields:

| Field | Purpose |
|---|---|
| `chunk_id` | Unique ID for the indexed chunk |
| `entity_type` | `chat`, `task`, or `note` |
| `entity_id` | The ID returned by the search API |
| `chunk_type` | Type of chunk, such as title, section, comment, or summary |
| `title` | Entity or section title |
| `search_text` | Main text used for keyword search and embedding |
| `summary` | Optional short summary |
| `snippet_text` | Text used to generate search result snippets |
| `embedding` | Vector used for semantic search |
| `related_entity_ids` | Related entity IDs for future RAG and Agentic AI |
| `created_at` | Original creation timestamp |
| `updated_at` | Original update timestamp |
| `source_version` | Version of the source entity in PostgreSQL |
| `text_hash` | Used to detect whether re-embedding is needed |
| `embedding_model` | Embedding model used for this chunk |
| `index_schema_version` | Schema version for reindexing |
| `acl` | Access control information for retrieval-time filtering |

---

## 6. Example OpenSearch Mapping

The exact mapping depends on the embedding model and language requirements, but the MVP can start with a simple mapping like this:

```json
{
  "settings": {
    "index": {
      "knn": true
    }
  },
  "mappings": {
    "properties": {
      "chunk_id": {
        "type": "keyword"
      },
      "entity_type": {
        "type": "keyword"
      },
      "entity_id": {
        "type": "keyword"
      },
      "chunk_type": {
        "type": "keyword"
      },
      "title": {
        "type": "text"
      },
      "search_text": {
        "type": "text"
      },
      "summary": {
        "type": "text"
      },
      "snippet_text": {
        "type": "text"
      },
      "embedding": {
        "type": "knn_vector",
        "dimension": 1536,
        "method": {
          "name": "hnsw",
          "space_type": "cosinesimil",
          "engine": "lucene"
        }
      },
      "related_entity_ids": {
        "type": "keyword"
      },
      "created_at": {
        "type": "date"
      },
      "updated_at": {
        "type": "date"
      },
      "source_version": {
        "type": "long"
      },
      "text_hash": {
        "type": "keyword"
      },
      "embedding_model": {
        "type": "keyword"
      },
      "index_schema_version": {
        "type": "keyword"
      },
      "acl": {
        "type": "keyword"
      }
    }
  }
}
```

Notes:

- The `dimension` value must match the embedding model output.
- If Japanese keyword search quality matters, a Japanese analyzer should be considered.
- Even if keyword search is not perfect, vector search helps with natural language and semantic queries.

---

## 7. Search Strategy

The MVP should support three types of search internally.

### 7.1 Keyword Search

Keyword search is useful for:

- Exact words
- IDs
- Error messages
- Product names
- Acronyms
- Ticket numbers
- Function names

Example OpenSearch query:

```json
{
  "query": {
    "multi_match": {
      "query": "payment failure",
      "fields": [
        "title^3",
        "summary^2",
        "search_text"
      ]
    }
  }
}
```

Recommended field boosts:

```text
title        high boost
summary      medium boost
search_text  normal boost
```

---

### 7.2 Vector Search

Vector search is useful for:

- Natural language queries
- Conceptual search
- Paraphrased questions
- Queries that do not share exact keywords with the source text

Example query:

```text
Why did the payment retry design fail?
```

The application should:

```text
1. Generate an embedding for the user query.
2. Search the OpenSearch vector field.
3. Retrieve the nearest matching chunks.
```

Example k-NN query shape:

```json
{
  "query": {
    "knn": {
      "embedding": {
        "vector": [0.01, -0.02, 0.03],
        "k": 20
      }
    }
  }
}
```

---

### 7.3 Hybrid Search

The MVP should use hybrid search behavior, even if implemented in the application layer.

Hybrid search combines:

```text
keyword search + vector search
```

This is important because internal search needs both.

| Query Type | Best Search Method |
|---|---|
| Exact ID or error code | Keyword search |
| Product or project name | Keyword search |
| Natural language question | Vector search |
| Vague conceptual query | Vector search |
| Real-world internal search | Hybrid search |

---

## 8. Hybrid Search Implementation Options

There are two good options.

### Option A: OpenSearch Hybrid Search Pipeline

OpenSearch can combine keyword and vector search results using a search pipeline.

Pros:

```text
One search request
Search logic stays inside OpenSearch
Cleaner search infrastructure
```

Cons:

```text
More initial configuration
More difficult to debug at first
Score tuning may take time
```

### Option B: Application-Side Rank Fusion

For the MVP, this is often easier.

Flow:

```text
1. Run keyword search in OpenSearch.
2. Run vector search in OpenSearch.
3. Combine the two ranked lists in the application.
4. Use Reciprocal Rank Fusion or another simple rank fusion method.
5. Group results by entity_id.
6. Return the top entities.
```

Pros:

```text
Easy to debug
Easy to compare keyword and vector results
Easy to tune
Easy to add reranking later
```

Cons:

```text
Requires two OpenSearch queries
Ranking logic exists in the application
```

Recommended MVP choice:

```text
Use application-side rank fusion first.
Move to OpenSearch hybrid pipeline later if needed.
```

---

## 9. Entity Grouping

Because OpenSearch stores chunks, the raw search hits may include multiple chunks from the same entity.

Example:

```text
note:note-1:chunk-2
note:note-1:chunk-5
note:note-1:chunk-7
```

The API should group these into one result:

```text
entity_type = note
entity_id = note-1
```

Simple MVP scoring:

```text
entity_score = max(chunk_score)
```

Better future scoring:

```text
entity_score =
  max(chunk_score)
  + matched_chunk_count_boost
  + title_match_boost
  + recency_boost
```

The grouped result should include:

```json
{
  "entity_type": "note",
  "entity_id": "note-1",
  "title": "Payment Retry Design",
  "best_matched_chunk_id": "note:note-1:chunk-5",
  "matched_chunk_types": ["note_section", "note_title_summary"],
  "snippet": "...",
  "score": 0.87
}
```

---

## 10. Search API Design

### Endpoint

```http
POST /search
```

### Request

```json
{
  "query": "payment retry failure",
  "entity_types": ["chat", "task", "note"],
  "limit": 20,
  "filters": {
    "date_from": "2026-01-01",
    "date_to": "2026-05-09",
    "status": ["open", "blocked"],
    "project_id": "project-1"
  }
}
```

### Response

```json
{
  "query": "payment retry failure",
  "results": [
    {
      "entity_type": "task",
      "entity_id": "task-123",
      "title": "Investigate payment retry failure",
      "best_matched_chunk_id": "task:task-123:title_description",
      "matched_chunk_types": ["task_title_description", "task_comment"],
      "score": 0.91,
      "keyword_rank": 2,
      "vector_rank": 1,
      "snippet": "Payment retry failed because...",
      "updated_at": "2026-05-08T10:20:00Z"
    }
  ]
}
```

### Important API Behavior

The API returns entity-level results, but internally it searches chunk-level documents.

```text
Internal search unit = chunk
External response unit = entity
```

This keeps the MVP simple while preserving future RAG compatibility.

---

## 11. Data Type Specific Indexing

### 11.1 Chat

Chat is difficult because a single message is often too short to understand by itself.

The MVP should avoid indexing only raw individual messages.

Recommended chat chunks:

```text
chat_message
chat_window
chat_thread_summary
```

#### chat_message

Useful for exact keyword matching.

```json
{
  "chunk_id": "chat:message-123:raw",
  "entity_type": "chat",
  "entity_id": "thread-789",
  "chunk_type": "chat_message",
  "title": "Message in #payments",
  "search_text": "We are seeing payment failures after the deployment.",
  "created_at": "2026-05-09T08:00:00Z",
  "updated_at": "2026-05-09T08:00:00Z"
}
```

#### chat_window

Useful for preserving local conversation context.

```json
{
  "chunk_id": "chat:thread-789:window-5",
  "entity_type": "chat",
  "entity_id": "thread-789",
  "chunk_type": "chat_window",
  "title": "Discussion in #payments",
  "search_text": "Alice: We are seeing payment failures. Bob: It may be related to API rate limits. Alice: Let's link this to task-123.",
  "created_at": "2026-05-09T08:00:00Z",
  "updated_at": "2026-05-09T08:10:00Z"
}
```

#### chat_thread_summary

Useful for semantic search and future RAG.

```json
{
  "chunk_id": "chat:thread-789:summary",
  "entity_type": "chat",
  "entity_id": "thread-789",
  "chunk_type": "chat_thread_summary",
  "title": "Payment incident discussion",
  "search_text": "This thread discusses payment failures, suspected API rate limits, and the related investigation task.",
  "related_entity_ids": ["task:task-123", "note:note-456"]
}
```

For the MVP, the returned `chat_id` should usually represent:

```text
thread_id or conversation_id
```

The application can then fetch the latest N messages from PostgreSQL.

---

### 11.2 Task

Tasks are usually easier to search because they contain structured metadata.

Recommended task chunks:

```text
task_title_description
task_metadata_summary
task_comments_recent
task_timeline_summary
```

#### task_title_description

```json
{
  "chunk_id": "task:task-123:title_description",
  "entity_type": "task",
  "entity_id": "task-123",
  "chunk_type": "task_title_description",
  "title": "Investigate payment failure",
  "search_text": "Title: Investigate payment failure. Description: Payment failures increased after deployment..."
}
```

#### task_metadata_summary

```json
{
  "chunk_id": "task:task-123:metadata_summary",
  "entity_type": "task",
  "entity_id": "task-123",
  "chunk_type": "task_metadata_summary",
  "title": "Investigate payment failure",
  "search_text": "Task status: blocked. Priority: high. Assignee: user-1. Project: payments. Labels: incident, payment, retry."
}
```

#### task_comments_recent

```json
{
  "chunk_id": "task:task-123:comments_recent",
  "entity_type": "task",
  "entity_id": "task-123",
  "chunk_type": "task_comments_recent",
  "title": "Recent comments for payment failure investigation",
  "search_text": "Recent comments mention external API rate limits and retry strategy concerns."
}
```

Task metadata that may be useful for filtering or ranking:

```text
status
priority
assignee_id
project_id
labels
created_at
updated_at
closed_at
```

Full task detail should still be fetched from PostgreSQL.

---

### 11.3 Note

Notes should be chunked while preserving document structure.

Recommended note chunks:

```text
note_title_summary
note_section
note_paragraph_group
```

#### note_title_summary

```json
{
  "chunk_id": "note:note-456:title_summary",
  "entity_type": "note",
  "entity_id": "note-456",
  "chunk_type": "note_title_summary",
  "title": "Payment Retry Design",
  "search_text": "This document explains the payment retry design, including API rate limits, retry intervals, and failure handling."
}
```

#### note_section

```json
{
  "chunk_id": "note:note-456:section-3",
  "entity_type": "note",
  "entity_id": "note-456",
  "chunk_type": "note_section",
  "title": "Payment Retry Design",
  "heading_path": ["Architecture", "Retry Strategy"],
  "search_text": "The retry strategy should handle API rate limits using exponential backoff..."
}
```

Important note metadata:

```text
title
heading_path
section_title
author_id
created_at
updated_at
related_task_ids
related_chat_ids
acl
```

Preserving `heading_path` is important for future RAG because the LLM needs to understand where a chunk came from in the document.

---

## 12. Ingestion Pipeline

The MVP should include a proper ingestion pipeline.

```text
PostgreSQL
  ↓
Indexer Worker
  ↓
Normalize data
  ↓
Create chunks
  ↓
Generate embeddings
  ↓
Bulk index into OpenSearch
```

### PostgreSQL Tracking Table

Create a table to track indexed chunks:

```sql
CREATE TABLE rag_chunks (
  chunk_id text PRIMARY KEY,
  entity_type text NOT NULL,
  entity_id text NOT NULL,
  chunk_type text NOT NULL,
  text_hash text NOT NULL,
  embedding_model text NOT NULL,
  source_version bigint,
  indexed_at timestamp NOT NULL,
  updated_at timestamp NOT NULL
);
```

This table helps manage:

- Incremental updates
- Re-embedding
- Reindexing
- Consistency checks
- Debugging search results

---

## 13. Update and Delete Handling

### Update Flow

```text
A task, chat, or note is updated
  ↓
Regenerate chunks for that entity
  ↓
Compare text_hash values
  ↓
Only re-embed changed chunks
  ↓
Upsert changed chunks into OpenSearch
  ↓
Delete chunks that no longer exist
```

### Delete Flow

```text
A note is deleted
  ↓
Find all chunks for note_id
  ↓
Delete those chunks from OpenSearch
  ↓
Mark or remove corresponding rows in rag_chunks
```

### ACL Change Flow

```text
Access permissions change
  ↓
Update acl metadata for affected chunks
  ↓
No re-embedding required unless text changed
```

This matters because stale or unauthorized chunks can later cause serious problems in RAG and Agentic AI phases.

---

## 14. MVP Ranking Logic

Keep ranking simple at first.

Recommended initial approach:

```text
1. Run keyword search.
2. Run vector search.
3. Combine results using Reciprocal Rank Fusion.
4. Group by entity.
5. Return top N entities.
```

### Reciprocal Rank Fusion Example

```text
score = 1 / (k + keyword_rank) + 1 / (k + vector_rank)
```

Common default:

```text
k = 60
```

This gives stable results without requiring complex score normalization.

### Future Ranking Improvements

Later, add:

```text
title match boost
summary match boost
chunk_type boost
recency boost
entity_type-specific boost
user feedback boost
click-through boost
reranker model
```

Example future scoring:

```text
entity_score =
  rrf_score
  + title_match_boost
  + recency_boost
  + matched_chunk_count_boost
```

---

## 15. Access Control

Even in the MVP, access control should not be postponed.

Search-time filtering should include ACL constraints.

Example:

```json
{
  "terms": {
    "acl": ["user:ken", "team:engineering"]
  }
}
```

If the user does not have access to a chunk, that chunk should not be returned by OpenSearch.

Important principle:

```text
Permission filtering must happen before data reaches any LLM.
```

Even though the MVP does not generate LLM answers, building ACL correctly now prevents major issues later.

---

## 16. What the MVP Should Implement

Minimum required features:

```text
1. Chunk-based OpenSearch index
2. Index alias
3. Keyword search
4. Vector search
5. Application-side hybrid rank fusion
6. Entity grouping
7. ACL filter
8. Entity type filter
9. Date filter
10. Bulk indexing
11. Incremental update support
12. Basic search API
```

Optional but useful features:

```text
1. Japanese analyzer
2. Synonym dictionary
3. Recency boost
4. Search result click logging
5. Small search evaluation dataset
6. Query debugging endpoint
7. Admin reindex command
```

---

## 17. What the MVP Should Not Implement Yet

The MVP should avoid unnecessary complexity.

Do not implement these yet:

```text
LLM answer generation
multi-step agent
autonomous tool calling
deep relation expansion
complex graph traversal
LLM-based reranking
automatic multi-stage summarization
workflow automation
```

However, the MVP should still store metadata that enables these future phases.

Future-ready metadata:

```text
chunk_id
entity_type
entity_id
chunk_type
search_text
embedding
related_entity_ids
acl
updated_at
source_version
text_hash
embedding_model
index_schema_version
```

---

## 18. Future Evolution Path

### Phase 1: Search Engine MVP

```text
query → OpenSearch → entity IDs
```

Main output:

```text
chat_id / task_id / note_id
```

---

### Phase 2: Search + Detail Fetch

```text
query → OpenSearch → entity IDs → fetch details from PostgreSQL
```

At this stage, the UI or backend shows:

```text
chat messages
task details
note content
```

---

### Phase 3: Relationship-Aware Search

```text
query → OpenSearch → entity IDs → fetch related entities from PostgreSQL
```

For example:

```text
matched task
  ↓
linked notes
  ↓
linked chat threads
```

This phase starts using `related_entity_ids` and PostgreSQL relationship tables more actively.

---

### Phase 4: RAG Assistant

```text
query
  ↓
searchKnowledge
  ↓
fetch details
  ↓
expand relations
  ↓
build context
  ↓
LLM answer
```

At this stage, the system starts producing natural language answers with source references.

---

### Phase 5: Agentic AI

```text
LLM decides which tools to call:
  - searchKnowledge
  - fetchTask
  - fetchChatContext
  - fetchNote
  - expandRelations
  - answer
```

The MVP Search API becomes the first and most important Agent tool:

```ts
searchKnowledge(query, filters)
```

This is why the MVP search engine should be designed carefully.

---

## 19. Recommended MVP Architecture

```text
                 ┌──────────────────┐
                 │       User       │
                 └────────┬─────────┘
                          │
                          ▼
                 ┌──────────────────┐
                 │    Search API     │
                 └────────┬─────────┘
                          │
        ┌─────────────────┴─────────────────┐
        ▼                                   ▼
┌──────────────────┐              ┌──────────────────┐
│ Keyword Search    │              │ Vector Search     │
│ OpenSearch BM25   │              │ OpenSearch k-NN   │
└────────┬─────────┘              └────────┬─────────┘
         └─────────────────┬────────────────┘
                           ▼
                  ┌─────────────────┐
                  │ Rank Fusion      │
                  │ RRF / scoring    │
                  └────────┬────────┘
                           ▼
                  ┌─────────────────┐
                  │ Group by Entity  │
                  └────────┬────────┘
                           ▼
                  ┌─────────────────┐
                  │ Return IDs       │
                  │ chat/task/note   │
                  └─────────────────┘
```

---

## 20. Recommended Initial Implementation

### OpenSearch

```text
Index:
  knowledge_chunks_v1

Alias:
  knowledge_chunks_current
```

### PostgreSQL

Existing tables:

```text
chat_messages
tasks
notes
```

New tracking table:

```text
rag_chunks
```

Optional future table:

```text
entity_edges
```

### Indexer

Responsibilities:

```text
normalize source data
create chunks
generate embeddings
calculate text_hash
bulk index into OpenSearch
update rag_chunks table
delete stale chunks
```

### Search API

Responsibilities:

```text
receive query
generate query embedding
run keyword search
run vector search
apply ACL filters
apply entity type filters
apply date filters
combine rankings
group by entity
return entity IDs and metadata
```

---

## 21. Key Design Decisions

### Decision 1: Index chunks, return entities

```text
Search chunks internally.
Return chat/task/note IDs externally.
```

This gives the best balance between MVP simplicity and future RAG compatibility.

### Decision 2: Use application-side hybrid search first

```text
Run keyword and vector search separately.
Fuse rankings in the application.
```

This is easier to debug during the MVP.

### Decision 3: Keep PostgreSQL as the source of truth

```text
OpenSearch is only a retrieval index.
Full data should be fetched from PostgreSQL.
```

### Decision 4: Store future-ready metadata now

```text
related_entity_ids
source_version
text_hash
acl
embedding_model
index_schema_version
```

These fields are essential for future RAG and Agentic AI.

### Decision 5: Do not start with a fully autonomous Agent

```text
Start with search.
Then add detail fetching.
Then add relationship expansion.
Then add LLM answers.
Then add agentic behavior.
```

---

## 22. Final Recommendation

The proposed MVP is a good first step.

It is intentionally simple from the user's point of view:

```text
User enters query.
System returns matching chat/task/note IDs.
```

But internally it should be designed as the foundation for a future AI agent:

```text
chunk-based indexing
semantic search
hybrid ranking
entity grouping
access control
incremental updates
future-ready metadata
```

This approach avoids over-engineering the first version while still making sure the work contributes directly to future RAG and Agentic AI development.

The most important rule is:

```text
Build a simple search product,
but build the index as if it will become the Agent's memory retrieval layer.
```
