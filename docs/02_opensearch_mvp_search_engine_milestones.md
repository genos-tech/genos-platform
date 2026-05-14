# Development Milestones for the OpenSearch-Based MVP Search Engine

## Overview

This document defines the development milestones, tasks, and subtasks for building the MVP version of an OpenSearch-based internal search engine.

The MVP goal is to allow users to search internal data using keywords or natural language and return matching:

- `chat_id`
- `task_id`
- `note_id`

The system should be simple at the product level, but designed as a foundation for future RAG and Agentic AI capabilities.

Core principles:

```text
Search chunks internally.
Return entities externally.
Keep PostgreSQL as the source of truth.
Use OpenSearch as the retrieval index.
Store future-ready metadata from the beginning.
```

---

# Milestone 1: Define MVP Scope and Search Contract

## Milestone Description

Define the exact scope of the MVP search engine, the expected user experience, the API contract, and the boundaries between the MVP search engine and future RAG or Agentic AI features.

This milestone ensures that the first implementation stays simple while still being compatible with later phases.

## Task 1.1: Define MVP Product Scope

### Task Description

Clarify what the MVP search engine should and should not do.

### Subtasks

#### Subtask 1.1.1: Define supported input types

**Description:** Define that the MVP search engine supports keyword queries and natural language queries. Examples should include simple terms, exact IDs, error messages, and natural language questions.

#### Subtask 1.1.2: Define supported searchable entity types

**Description:** Confirm that the MVP supports searching across `chat`, `task`, and `note` entities.

#### Subtask 1.1.3: Define MVP output format

**Description:** Define that the MVP returns entity-level results such as `chat_id`, `task_id`, and `note_id`, along with metadata such as title, snippet, score, and matched chunk ID.

#### Subtask 1.1.4: Define out-of-scope features

**Description:** Explicitly exclude LLM answer generation, autonomous tool calling, deep relationship expansion, complex graph traversal, and workflow automation from the MVP.

## Task 1.2: Define Search API Contract

### Task Description

Design the first version of the Search API that clients will use to query the search engine.

### Subtasks

#### Subtask 1.2.1: Define request schema

**Description:** Define the request body for `POST /search`, including fields such as `query`, `entity_types`, `limit`, and optional filters such as date range, project ID, status, and ACL context.

#### Subtask 1.2.2: Define response schema

**Description:** Define the response format, including `entity_type`, `entity_id`, `title`, `best_matched_chunk_id`, `matched_chunk_types`, `snippet`, `score`, `keyword_rank`, `vector_rank`, and `updated_at`.

#### Subtask 1.2.3: Define error responses

**Description:** Define standard error responses for missing query, invalid entity type, invalid filters, unauthorized access, OpenSearch failures, and embedding generation failures.

#### Subtask 1.2.4: Define pagination or limit behavior

**Description:** Decide how many results are returned by default, the maximum allowed limit, and whether pagination is required in the MVP.

## Task 1.3: Define Future Compatibility Requirements

### Task Description

Identify the metadata and design decisions that must be included in the MVP to support future RAG and Agentic AI development.

### Subtasks

#### Subtask 1.3.1: Define future-ready metadata fields

**Description:** Confirm required metadata fields such as `chunk_id`, `entity_type`, `entity_id`, `chunk_type`, `related_entity_ids`, `text_hash`, `source_version`, `embedding_model`, `index_schema_version`, `acl`, and timestamps.

#### Subtask 1.3.2: Define Search API as a future Agent tool

**Description:** Design the MVP Search API so that it can later become the `searchKnowledge(query, filters)` tool used by an AI agent.

#### Subtask 1.3.3: Define source-of-truth boundaries

**Description:** Document that PostgreSQL remains the source of truth and OpenSearch is only a retrieval index.

---

# Milestone 2: Design Data Model and Chunking Strategy

## Milestone Description

Design how chat, task, and note data should be transformed into searchable chunks. This milestone is critical because chunk design directly affects search quality and future RAG quality.

## Task 2.1: Define Common Chunk Schema

### Task Description

Create a common chunk schema that works for all entity types.

### Subtasks

#### Subtask 2.1.1: Define required chunk identifiers

**Description:** Define `chunk_id`, `entity_type`, `entity_id`, and `chunk_type` as required fields for every searchable chunk.

#### Subtask 2.1.2: Define searchable text fields

**Description:** Define `title`, `search_text`, `summary`, and `snippet_text` fields and clarify how each field should be used.

#### Subtask 2.1.3: Define ranking and filtering metadata

**Description:** Define metadata used for filtering and ranking, such as `created_at`, `updated_at`, `project_id`, `status`, `priority`, `author_id`, `assignee_id`, and `acl`.

#### Subtask 2.1.4: Define future RAG metadata

**Description:** Define fields such as `related_entity_ids`, `heading_path`, `source_version`, `text_hash`, `embedding_model`, and `index_schema_version`.

## Task 2.2: Define Chat Chunking Strategy

### Task Description

Design how chat data should be indexed so that search results are meaningful even when individual messages are short.

### Subtasks

#### Subtask 2.2.1: Define raw message chunks

**Description:** Create `chat_message` chunks for exact keyword matching against individual messages.

#### Subtask 2.2.2: Define chat window chunks

**Description:** Create `chat_window` chunks that combine nearby messages in the same thread or conversation to preserve local context.

#### Subtask 2.2.3: Define chat thread summary chunks

**Description:** Create `chat_thread_summary` chunks that summarize the topic and outcome of a chat thread. These chunks will be useful for semantic search and future RAG.

#### Subtask 2.2.4: Define returned chat entity ID

**Description:** Decide whether the returned chat entity should be a `thread_id`, `conversation_id`, or individual `message_id`. For the MVP, prefer `thread_id` or `conversation_id`.

## Task 2.3: Define Task Chunking Strategy

### Task Description

Design how task or ticket data should be indexed.

### Subtasks

#### Subtask 2.3.1: Define task title and description chunks

**Description:** Create `task_title_description` chunks containing the task title and description.

#### Subtask 2.3.2: Define task metadata summary chunks

**Description:** Create `task_metadata_summary` chunks containing status, priority, assignee, labels, project, and other searchable metadata.

#### Subtask 2.3.3: Define task comment chunks

**Description:** Create chunks for recent or important task comments. In the MVP, start with recent comments only.

#### Subtask 2.3.4: Define task timeline summary chunks

**Description:** Create optional `task_timeline_summary` chunks that summarize important state changes and decisions. This can be basic in the MVP and improved later.

## Task 2.4: Define Note Chunking Strategy

### Task Description

Design how note or document data should be indexed while preserving document structure.

### Subtasks

#### Subtask 2.4.1: Define note title summary chunks

**Description:** Create `note_title_summary` chunks containing the title and a short summary of the note.

#### Subtask 2.4.2: Define note section chunks

**Description:** Create `note_section` chunks based on document sections or headings.

#### Subtask 2.4.3: Define paragraph group chunks

**Description:** Create `note_paragraph_group` chunks for long sections that need to be split into smaller searchable units.

#### Subtask 2.4.4: Preserve heading path metadata

**Description:** Store `heading_path` and `section_title` so future RAG can understand where each chunk came from in the document.

---

# Milestone 3: Implement OpenSearch Index Foundation

## Milestone Description

Set up the OpenSearch index, mapping, alias, and core index configuration required for keyword and vector search.

## Task 3.1: Create OpenSearch Index Mapping

### Task Description

Create the initial `knowledge_chunks_v1` index mapping.

### Subtasks

#### Subtask 3.1.1: Define keyword fields

**Description:** Map fields such as `chunk_id`, `entity_type`, `entity_id`, `chunk_type`, `related_entity_ids`, `text_hash`, `embedding_model`, `index_schema_version`, and `acl` as `keyword`.

#### Subtask 3.1.2: Define text fields

**Description:** Map `title`, `search_text`, `summary`, and `snippet_text` as searchable text fields.

#### Subtask 3.1.3: Define date fields

**Description:** Map `created_at`, `updated_at`, and `indexed_at` as date fields.

#### Subtask 3.1.4: Define vector field

**Description:** Map `embedding` as a `knn_vector` field with the correct dimension for the selected embedding model.

## Task 3.2: Configure Index Settings

### Task Description

Configure OpenSearch settings required for vector search and future maintainability.

### Subtasks

#### Subtask 3.2.1: Enable k-NN search

**Description:** Enable k-NN vector search for the index.

#### Subtask 3.2.2: Configure vector search method

**Description:** Configure the vector search method, such as HNSW with cosine similarity.

#### Subtask 3.2.3: Define analyzer strategy

**Description:** Choose the initial analyzer strategy for keyword search. If Japanese search quality is important, evaluate whether a Japanese analyzer should be added.

#### Subtask 3.2.4: Define shard and replica settings

**Description:** Choose shard and replica settings appropriate for the expected MVP data volume and environment.

## Task 3.3: Create Index Alias

### Task Description

Create an alias so application code does not directly depend on a physical index version.

### Subtasks

#### Subtask 3.3.1: Create `knowledge_chunks_v1`

**Description:** Create the first physical OpenSearch index.

#### Subtask 3.3.2: Create `knowledge_chunks_current` alias

**Description:** Create the alias and point it to `knowledge_chunks_v1`.

#### Subtask 3.3.3: Document alias migration procedure

**Description:** Document how future versions such as `knowledge_chunks_v2` can be created and swapped using the alias.

---

# Milestone 4: Build Ingestion and Indexing Pipeline

## Milestone Description

Build the pipeline that reads data from PostgreSQL, creates chunks, generates embeddings, and indexes the chunks into OpenSearch.

## Task 4.1: Create PostgreSQL Index Tracking Table

### Task Description

Create a PostgreSQL table to track indexed chunks and support incremental updates.

### Subtasks

#### Subtask 4.1.1: Define `rag_chunks` schema

**Description:** Create a `rag_chunks` table with fields such as `chunk_id`, `entity_type`, `entity_id`, `chunk_type`, `text_hash`, `embedding_model`, `source_version`, `indexed_at`, and `updated_at`.

#### Subtask 4.1.2: Add lookup indexes

**Description:** Add database indexes on `entity_type`, `entity_id`, `chunk_id`, and `updated_at` to support efficient update and delete operations.

#### Subtask 4.1.3: Define chunk lifecycle states

**Description:** Decide whether chunks should be hard deleted or marked with a status such as `active`, `stale`, or `deleted`.

## Task 4.2: Implement Source Data Readers

### Task Description

Implement readers that load chat, task, and note data from PostgreSQL.

### Subtasks

#### Subtask 4.2.1: Implement chat reader

**Description:** Read chat messages, thread metadata, timestamps, authors, and linked entity IDs from PostgreSQL.

#### Subtask 4.2.2: Implement task reader

**Description:** Read task title, description, metadata, comments, status, labels, and linked entity IDs from PostgreSQL.

#### Subtask 4.2.3: Implement note reader

**Description:** Read note title, content, section structure, metadata, and linked entity IDs from PostgreSQL.

#### Subtask 4.2.4: Normalize source records

**Description:** Convert source records into a consistent internal representation before chunk generation.

## Task 4.3: Implement Chunk Generation

### Task Description

Create chunk generation logic for chat, task, and note entities.

### Subtasks

#### Subtask 4.3.1: Generate chat chunks

**Description:** Generate `chat_message`, `chat_window`, and optional `chat_thread_summary` chunks.

#### Subtask 4.3.2: Generate task chunks

**Description:** Generate `task_title_description`, `task_metadata_summary`, `task_comments_recent`, and optional `task_timeline_summary` chunks.

#### Subtask 4.3.3: Generate note chunks

**Description:** Generate `note_title_summary`, `note_section`, and `note_paragraph_group` chunks.

#### Subtask 4.3.4: Generate stable chunk IDs

**Description:** Ensure chunk IDs are deterministic and stable across reindexing whenever the source structure has not changed.

## Task 4.4: Implement Embedding Generation

### Task Description

Generate vector embeddings for each searchable chunk.

### Subtasks

#### Subtask 4.4.1: Select initial embedding model

**Description:** Choose the embedding model for MVP, such as `text-embedding-3-small`, based on cost, latency, and quality requirements.

#### Subtask 4.4.2: Generate query and document embeddings

**Description:** Implement embedding generation for both indexed chunks and user search queries.

#### Subtask 4.4.3: Store embedding metadata

**Description:** Store `embedding_model`, `embedding_dimension`, and embedding timestamp metadata for each chunk.

#### Subtask 4.4.4: Add retry and error handling

**Description:** Handle embedding API failures, rate limits, retries, and dead-letter cases.

## Task 4.5: Implement Bulk Indexing to OpenSearch

### Task Description

Write generated chunks into OpenSearch efficiently and safely.

### Subtasks

#### Subtask 4.5.1: Implement bulk upsert

**Description:** Use OpenSearch bulk operations to index or update chunks.

#### Subtask 4.5.2: Implement delete of stale chunks

**Description:** Delete chunks from OpenSearch when the source entity no longer exists or when a previously generated chunk is no longer valid.

#### Subtask 4.5.3: Update `rag_chunks` tracking table

**Description:** Update PostgreSQL tracking records after successful indexing.

#### Subtask 4.5.4: Add indexing logs

**Description:** Log indexed chunk IDs, entity IDs, operation type, success status, and errors.

---

# Milestone 5: Implement Search API and Ranking Logic

## Milestone Description

Build the user-facing Search API that performs keyword search, vector search, hybrid rank fusion, entity grouping, and returns matching entities.

## Task 5.1: Implement Keyword Search

### Task Description

Implement BM25-style keyword search over OpenSearch text fields.

### Subtasks

#### Subtask 5.1.1: Implement multi-match query

**Description:** Search across `title`, `summary`, and `search_text` fields.

#### Subtask 5.1.2: Add field boosts

**Description:** Boost `title` higher than `summary`, and boost `summary` higher than `search_text`.

#### Subtask 5.1.3: Add filters

**Description:** Add filters for `entity_type`, date range, ACL, project ID, status, or other supported metadata.

#### Subtask 5.1.4: Return keyword ranks

**Description:** Return the rank position of each chunk in keyword search results for debugging and rank fusion.

## Task 5.2: Implement Vector Search

### Task Description

Implement semantic search using query embeddings and OpenSearch k-NN search.

### Subtasks

#### Subtask 5.2.1: Generate query embedding

**Description:** Generate an embedding from the user's query text.

#### Subtask 5.2.2: Execute k-NN query

**Description:** Run a vector search against the `embedding` field in OpenSearch.

#### Subtask 5.2.3: Apply filters to vector search

**Description:** Apply the same entity type, ACL, and date filters used in keyword search.

#### Subtask 5.2.4: Return vector ranks

**Description:** Return the rank position of each chunk in vector search results for debugging and rank fusion.

## Task 5.3: Implement Application-Side Hybrid Rank Fusion

### Task Description

Combine keyword and vector search results in the application layer.

### Subtasks

#### Subtask 5.3.1: Implement Reciprocal Rank Fusion

**Description:** Use Reciprocal Rank Fusion to combine keyword and vector ranked lists.

#### Subtask 5.3.2: Configure rank fusion parameter

**Description:** Set and tune the RRF parameter, such as `k = 60`, as a starting point.

#### Subtask 5.3.3: Preserve rank diagnostics

**Description:** Keep `keyword_rank`, `vector_rank`, and final fused score in the response for debugging.

#### Subtask 5.3.4: Add fallback behavior

**Description:** If embedding generation or vector search fails, allow the system to fall back to keyword-only search.

## Task 5.4: Implement Entity Grouping

### Task Description

Group chunk-level search hits into entity-level results.

### Subtasks

#### Subtask 5.4.1: Group by entity key

**Description:** Group search hits using `entity_type + entity_id`.

#### Subtask 5.4.2: Select best matched chunk

**Description:** Choose the highest-scoring chunk as `best_matched_chunk_id`.

#### Subtask 5.4.3: Aggregate matched chunk types

**Description:** Return all matched chunk types for each entity result.

#### Subtask 5.4.4: Compute entity score

**Description:** Use the maximum chunk score as the initial entity score. Leave room for future scoring improvements.

## Task 5.5: Implement Search Response Builder

### Task Description

Build the final response returned by the Search API.

### Subtasks

#### Subtask 5.5.1: Generate snippets

**Description:** Return a short snippet from the best matched chunk.

#### Subtask 5.5.2: Attach entity metadata

**Description:** Attach title, entity type, entity ID, updated timestamp, and any useful metadata.

#### Subtask 5.5.3: Sort final results

**Description:** Sort grouped entity results by final entity score.

#### Subtask 5.5.4: Enforce result limit

**Description:** Return only the requested number of top results.

---

# Milestone 6: Implement Entity Detail Fetching Integration

## Milestone Description

Connect search results to PostgreSQL detail fetching so that users or applications can open the matching chat, task, or note.

## Task 6.1: Implement Detail Fetch APIs

### Task Description

Create APIs or service methods to fetch full entity details from PostgreSQL based on search result IDs.

### Subtasks

#### Subtask 6.1.1: Implement chat detail fetch

**Description:** Given a `chat_id`, fetch the latest N messages or relevant thread messages from PostgreSQL.

#### Subtask 6.1.2: Implement task detail fetch

**Description:** Given a `task_id`, fetch task title, description, status, comments, metadata, and linked entities from PostgreSQL.

#### Subtask 6.1.3: Implement note detail fetch

**Description:** Given a `note_id`, fetch note title, content, sections, metadata, and linked entities from PostgreSQL.

#### Subtask 6.1.4: Apply permission checks

**Description:** Ensure that detail fetching applies the same access control rules as search.

## Task 6.2: Connect Search Results to Detail Fetching

### Task Description

Ensure search results can be opened or expanded by downstream applications.

### Subtasks

#### Subtask 6.2.1: Add result URLs or references

**Description:** Add optional source URLs or internal references to search results so the frontend can open the entity.

#### Subtask 6.2.2: Validate entity IDs

**Description:** Verify that every returned search result corresponds to a valid entity in PostgreSQL.

#### Subtask 6.2.3: Handle missing entities

**Description:** Define behavior for cases where OpenSearch returns a chunk for an entity that no longer exists in PostgreSQL.

---

# Milestone 7: Implement Security, Freshness, and Consistency Controls

## Milestone Description

Ensure that the MVP search engine is safe, fresh, and consistent enough to become the base for future RAG and Agentic AI.

## Task 7.1: Implement ACL Filtering

### Task Description

Ensure users only receive search results they are allowed to access.

### Subtasks

#### Subtask 7.1.1: Define ACL representation

**Description:** Define how users, teams, roles, or organizations are represented in the `acl` field.

#### Subtask 7.1.2: Apply ACL filters in keyword search

**Description:** Ensure keyword search queries include ACL filters.

#### Subtask 7.1.3: Apply ACL filters in vector search

**Description:** Ensure vector search queries include the same ACL filters.

#### Subtask 7.1.4: Test unauthorized access scenarios

**Description:** Create tests to verify that users cannot retrieve chunks or entities they are not allowed to access.

## Task 7.2: Implement Incremental Updates

### Task Description

Update OpenSearch when source data changes in PostgreSQL.

### Subtasks

#### Subtask 7.2.1: Detect changed entities

**Description:** Use update timestamps, source versions, or change events to detect modified chat, task, or note entities.

#### Subtask 7.2.2: Recompute chunks for changed entities

**Description:** Regenerate chunks for changed entities and compare `text_hash` values.

#### Subtask 7.2.3: Re-embed only changed chunks

**Description:** Avoid unnecessary embedding calls by re-embedding only chunks whose text has changed.

#### Subtask 7.2.4: Upsert changed chunks into OpenSearch

**Description:** Update only changed chunks in the OpenSearch index.

## Task 7.3: Implement Delete and Stale Data Handling

### Task Description

Prevent deleted or stale data from appearing in search results.

### Subtasks

#### Subtask 7.3.1: Delete chunks for removed entities

**Description:** Remove OpenSearch chunks when source chat, task, or note entities are deleted.

#### Subtask 7.3.2: Delete obsolete chunks

**Description:** Delete chunks that were generated in a previous version of an entity but are no longer valid.

#### Subtask 7.3.3: Add stale data detection

**Description:** Compare PostgreSQL source versions and OpenSearch metadata to identify stale indexed data.

#### Subtask 7.3.4: Add reconciliation job

**Description:** Create a periodic job that checks consistency between PostgreSQL and OpenSearch.

## Task 7.4: Implement Operational Logging

### Task Description

Add logs that make search and indexing behavior observable.

### Subtasks

#### Subtask 7.4.1: Log indexing operations

**Description:** Log chunk generation, embedding generation, OpenSearch upserts, deletes, and errors.

#### Subtask 7.4.2: Log search requests

**Description:** Log query text, filters, result count, latency, and failure modes.

#### Subtask 7.4.3: Log retrieved chunk IDs

**Description:** Log matched chunk IDs and grouped entity IDs for debugging search quality.

#### Subtask 7.4.4: Log permission filtering outcomes

**Description:** Log counts of filtered results where appropriate, without exposing restricted content.

---

# Milestone 8: Build Evaluation and Quality Validation

## Milestone Description

Create a lightweight evaluation framework to measure whether search quality is good enough and to support future improvement.

## Task 8.1: Create Search Evaluation Dataset

### Task Description

Create a small manually curated dataset of representative search queries and expected results.

### Subtasks

#### Subtask 8.1.1: Collect representative queries

**Description:** Collect example queries covering keyword search, natural language search, Japanese queries, error-code search, task search, chat search, and note search.

#### Subtask 8.1.2: Define expected entity results

**Description:** For each query, define expected `chat_id`, `task_id`, or `note_id` results.

#### Subtask 8.1.3: Define acceptable result variants

**Description:** Allow alternative valid results where multiple entities are relevant.

#### Subtask 8.1.4: Define negative examples

**Description:** Define entities that should not be returned for specific queries.

## Task 8.2: Implement Search Quality Metrics

### Task Description

Measure the quality of search results using simple retrieval metrics.

### Subtasks

#### Subtask 8.2.1: Implement Recall@K

**Description:** Measure whether expected entities appear in the top K results.

#### Subtask 8.2.2: Implement Precision@K

**Description:** Measure how many top K results are actually relevant.

#### Subtask 8.2.3: Implement MRR

**Description:** Measure how highly the first relevant result appears in the ranking.

#### Subtask 8.2.4: Compare keyword, vector, and hybrid search

**Description:** Evaluate keyword-only, vector-only, and hybrid results separately.

## Task 8.3: Add Manual Review Workflow

### Task Description

Create a simple process for humans to review search quality.

### Subtasks

#### Subtask 8.3.1: Export search results for review

**Description:** Create a report that shows query, returned entity IDs, snippets, scores, and expected results.

#### Subtask 8.3.2: Collect reviewer feedback

**Description:** Allow reviewers to mark results as relevant, partially relevant, irrelevant, or missing.

#### Subtask 8.3.3: Identify common failure patterns

**Description:** Analyze whether failures are caused by chunking, embedding, keyword search, ranking, stale data, or missing source data.

#### Subtask 8.3.4: Feed findings into backlog

**Description:** Turn evaluation findings into concrete improvement tasks.

---

# Milestone 9: Release MVP and Prepare for Next Phase

## Milestone Description

Release the MVP search engine and prepare the system for the next phase: Search + Detail Fetch, Relationship-Aware Search, and RAG Assistant.

## Task 9.1: Prepare MVP Release

### Task Description

Finalize the implementation and prepare for initial users.

### Subtasks

#### Subtask 9.1.1: Run end-to-end tests

**Description:** Test ingestion, indexing, keyword search, vector search, rank fusion, grouping, and detail fetching.

#### Subtask 9.1.2: Validate ACL behavior

**Description:** Verify that users only see search results they are allowed to access.

#### Subtask 9.1.3: Validate freshness behavior

**Description:** Verify that updates and deletes in PostgreSQL are reflected in OpenSearch.

#### Subtask 9.1.4: Validate basic search quality

**Description:** Run the evaluation dataset and confirm that quality meets the MVP threshold.

## Task 9.2: Document System Operations

### Task Description

Create operational documentation for developers and maintainers.

### Subtasks

#### Subtask 9.2.1: Document indexing process

**Description:** Explain how chunks are generated, embedded, and indexed.

#### Subtask 9.2.2: Document reindex process

**Description:** Explain how to create a new index version and switch the alias.

#### Subtask 9.2.3: Document troubleshooting steps

**Description:** Document how to debug missing results, stale results, low-quality ranking, and OpenSearch errors.

#### Subtask 9.2.4: Document configuration options

**Description:** Document configurable values such as top K, RRF parameter, embedding model, chunk sizes, and filters.

## Task 9.3: Define Next-Phase Backlog

### Task Description

Prepare the roadmap for evolving the MVP into a RAG and Agentic AI system.

### Subtasks

#### Subtask 9.3.1: Define Search + Detail Fetch backlog

**Description:** Plan improvements for automatically fetching and displaying full entity details after search.

#### Subtask 9.3.2: Define Relationship-Aware Search backlog

**Description:** Plan how to use `related_entity_ids` and PostgreSQL relationships to fetch linked chat, task, and note entities.

#### Subtask 9.3.3: Define RAG Assistant backlog

**Description:** Plan how to build context from search results and generate source-grounded LLM answers.

#### Subtask 9.3.4: Define Agentic AI backlog

**Description:** Plan future tools such as `searchKnowledge`, `fetchTask`, `fetchChatContext`, `fetchNote`, and `expandRelations`.

---

# Suggested Milestone Order

The recommended implementation order is:

```text
1. Define MVP Scope and Search Contract
2. Design Data Model and Chunking Strategy
3. Implement OpenSearch Index Foundation
4. Build Ingestion and Indexing Pipeline
5. Implement Search API and Ranking Logic
6. Implement Entity Detail Fetching Integration
7. Implement Security, Freshness, and Consistency Controls
8. Build Evaluation and Quality Validation
9. Release MVP and Prepare for Next Phase
```

---

# MVP Completion Criteria

The MVP can be considered complete when:

```text
Users can search by keyword or natural language.
The system returns relevant chat/task/note entity IDs.
OpenSearch stores chunk-level indexed documents.
Results are grouped by entity before being returned.
Keyword search and vector search both work.
Hybrid rank fusion works.
ACL filtering is applied.
PostgreSQL remains the source of truth.
OpenSearch index updates when source data changes.
Deleted or stale data does not appear in results.
Basic search quality can be measured with an evaluation dataset.
The Search API can later become the Agent's searchKnowledge tool.
```

---

# Final Note

This MVP should be simple from a user perspective, but carefully designed internally.

The key rule is:

```text
Build a simple search product,
but build the index as if it will become the Agent's memory retrieval layer.
```

If the chunk schema, metadata, access control, and update pipeline are built correctly now, the future RAG and Agentic AI phases will be much easier to implement.
