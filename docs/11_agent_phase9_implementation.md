# Agentic AI — Phase 9: Chunking Refactor (Heading-Aware Notes + Chat Context Windows)

Companion to [`10_agent_phase8_implementation.md`](./10_agent_phase8_implementation.md). That doc covers Phase 8 (conversation memory across `/ask/` calls). This doc describes Phase 9: refactoring how notes and chat messages are chunked at index time. Notes are now split into one chunk per heading section; chat messages now embed with their preceding-message context. Both changes target retrieval precision without touching the OpenSearch mapping or the agent loop.

---

## 1. What was built

### A. BlockNote heading-aware note chunks

Before Phase 9, every note (ChatNote / TaskNote / PersonalNote) produced a single chunk — `note_title_body` — containing the whole note flattened to plain text. A 4000-char note about "Q4 planning" with three distinct sections (Goals, Risks, Owners) embedded as one vector. A query for "Q4 risks" matched the entire note but with a diluted signal: the embedding had to be average-close to "goals" and "owners" and "risks" all at once.

Phase 9 walks the BlockNote body once and yields one chunk per heading section:

```
Q4 planning                                          ← note title
                                                       (in every section's search_text)
## Goals             ─┐
- ship v2 by Nov 1    │ → note:personal:42:section:1
- onboard 3 customers ┘   search_text = "Q4 planning\nGoals\n- ship v2…"
                                                       snippet = "Goals — - ship v2…"

## Risks             ─┐
- model API quota     │ → note:personal:42:section:2
- holiday freeze      ┘   search_text = "Q4 planning\nRisks\n- model API…"
                                                       snippet = "Risks — - model API…"

## Owners            ─┐
- alice / model       │ → note:personal:42:section:3
- bob / infra         ┘   search_text = "Q4 planning\nOwners\n- alice…"
                                                       snippet = "Owners — - alice…"
```

A query for "Q4 risks" now embeds near `section:2` specifically, not near the whole note.

Notes without any heading blocks produce a single section (chunk_id `:section:0`) — equivalent to the old single-chunk behavior for that note. So this is a zero-regression change for unstructured notes.

### B. Preceding-message context windows for chat messages

Before Phase 9, each `chat_message` chunk was indexed with just its own body text. Short replies like "yes ship it" or "👍" embedded next to other terse exclamations across the entire workspace — useless for retrieval.

Phase 9 prepends up to `RAG_CHAT_CONTEXT_WINDOW` preceding messages (default 2) into each `chat_message` chunk's `search_text`:

```
[anchor]   "should we ship the OpenSearch work this Friday?"
[reply 1]  "the eval pass rate is still 12/13"
[reply 2]  "yes ship it"

Chunk for reply 2:
  search_text = "Previously:\n
                 should we ship the OpenSearch work this Friday?\n
                 the eval pass rate is still 12/13\n
                 \n
                 Message:\n
                 yes ship it"
  snippet_text = "yes ship it"            ← UI shows only the focal message
```

The embedding for "yes ship it" now lands near "Friday OpenSearch ship". The UI still shows only the focal message — `snippet_text` is unchanged. `chat_thread_window` chunks (which already concatenated everything) are unchanged.

### C. Zero infrastructure change

No new OpenSearch index. No mapping changes. No alias swap. No new dependencies. The chunker emits different chunks with different chunk_ids; the existing diff-and-upsert logic in `ingestion.py` handles everything:

- Old `note:chat:5:body` chunk is no longer emitted → marked stale → deleted from OpenSearch.
- New `note:chat:5:section:0..N` chunks are inserted.
- Re-embedding of chat messages happens only for messages whose hash changes (which is most chat messages on the post-Phase-9 reindex, since context now affects `search_text`).

One reindex run picks up everything.

---

## 2. Code layout

No new files. Four modified files:

| File | Change |
|---|---|
| `origin/search_engine/text_extraction.py` | New `extract_sections(body) -> list[(heading, body_text)]`. Walks top-level BlockNote blocks, starts a new section at each `type: "heading"`. Backward-compatible: a body without headings returns `[("", flattened_text)]`. New `_top_level_blocks(body)` helper. |
| `origin/search_engine/chunkers/note_chunker.py` | `_note_to_chunk` → `_note_to_section_chunks` (returns `list[Chunk]` instead of `Optional[Chunk]`). All three callers (`iter_chat_note_chunks`, `iter_task_note_chunks`, `iter_personal_note_chunks`) yield `EntityChunks(chunks=[*sections])`. Chunk ID format: `note:{type}:{id}:section:{idx}`. Chunk type: `note_section`. |
| `origin/search_engine/chunkers/chat_chunker.py` | New `_context_window_size()` (reads `RAG_CHAT_CONTEXT_WINDOW` with a safe default). New `_search_text_with_context(focal, prior)` — returns `"Previously:\n...\n\nMessage:\n..."` or the focal text unchanged when there's no prior. `_build_message_chunks` and `_build_thread_chunks` maintain a sliding `recent_texts` window and pass `recent_texts[-context_size:]` into the helper for each chunk. Anchor messages always get no context (they're the start of a thread). |
| `apis/settings.py` | New `SEARCH_ENGINE["RAG_CHAT_CONTEXT_WINDOW"]` (default 2). |

---

## 3. Wire / index protocol — no changes

Phase 9 changes **what** gets indexed, not **how** the index talks to anything else.

| Surface | Phase 8 | Phase 9 |
|---|---|---|
| OpenSearch mapping | `knowledge_chunks_v1` | unchanged |
| `INDEX_SCHEMA_VERSION` | `"v1"` | unchanged |
| Chunk dataclass fields | `chunk_id, entity_id, chunk_type, ...` | unchanged |
| Search request shape | `POST /api/v2/search/` body | unchanged |
| Agent NDJSON event types | 8 types incl. `tool_call_pending_approval` | unchanged |

The only client-visible difference is that the agent's `sources` event will sometimes carry **multiple results from the same note** (different sections), where before it carried one. That's a feature: a note about "auth migration" with separate sections for "current state" and "rollback plan" can surface both as distinct citations when a query touches both topics.

---

## 4. The chunking model

### Note sections

`extract_sections` walks `body` once. The data path:

| Input shape | Returned sections |
|---|---|
| `None` / `""` / unknown | `[]` |
| `[<paragraph>, <paragraph>]` (no headings) | `[("", "joined text")]` |
| `[<paragraph>, <heading "Risks">, <paragraph>, <heading "Owners">, ...]` | `[("", preamble), ("Risks", body1), ("Owners", body2)]` |
| `{"blocks": [...]}` (wrapped) | unwrapped, then same rules |

Each section becomes a `Chunk` with:

- `chunk_id = "note:{type}:{id}:section:{idx}"`
- `chunk_type = "note_section"`
- `search_text = "{note_title}\n{heading}\n{section_body}"` (title prepended so heading-only queries like "Risks" still anchor to the right note)
- `snippet_text = make_snippet("{heading} — {section_body}")` (UI shows what was matched, not the entire note title chain)
- `title = note.title` (used by the UI when rendering result cards — stays as the note's title)

Section indices are stable as long as block structure is stable. Editing prose inside section 2 keeps section 2's `chunk_id` constant; only its `text_hash` changes, triggering a re-embed for that section only. Adding a new heading shifts subsequent section indices, which produces new chunk_ids — the diff-and-upsert logic re-embeds the affected sections and deletes the old ones.

### Chat context windows

Each `_build_*_chunks` function now maintains a `recent_texts: list[str]` that grows as messages are processed. For each chunk:

```python
prior = recent_texts[-context_size:] if context_size else []
search_text = _search_text_with_context(focal_text, prior)
recent_texts.append(focal_text)
```

| Position | What `prior` contains | `search_text` shape |
|---|---|---|
| First message in a channel/thread | `[]` | `focal_text` unchanged |
| Second message | `[msg1]` | `Previously:\nmsg1\n\nMessage:\nfocal` |
| Nth message (N > context_size) | last `context_size` messages | same prefix shape |
| Anchor message of a thread | `[]` (deliberate — the anchor is the start of its own thread) | `focal_text` unchanged |
| With `RAG_CHAT_CONTEXT_WINDOW=0` | `[]` | `focal_text` unchanged (byte-identical to Phase 3 — no re-embed needed) |

Because chat messages within a chat are re-emitted as a unit whenever any one of them changes (the chunker's incremental filter is at the chat level, not the message level), context-window dependencies are handled automatically: edit message #3 and messages #4, #5, #6 all re-emit, hash differently, and re-embed.

---

## 5. Design decisions

| Decision | Rationale |
|---|---|
| Split by `type: "heading"` blocks, not by paragraph or token count | Headings are an author-given signal that "this is a distinct topic." Paragraph splitting would over-fragment; token splitting would split topics. Heading splits respect intent. |
| Include note title in every section's `search_text` | Otherwise a section titled "Risks" inside a note titled "Q4 planning" wouldn't match the query "Q4 risks" at all — neither word appears in the section text. Cheap to include; one short string per section. |
| Snippet stays section-local, not note-global | UI honesty: the chip should show what was actually retrieved. Showing a note-wide preview when only one section matched would mislead the user. |
| `chunk_type = "note_section"` (new) instead of reusing `note_title_body` | Distinct names are friendlier for future code that wants to special-case (e.g. an analytics dashboard counting chunks per type). Costs nothing to add. |
| Stable section indices via document-order numbering | Predictable hash diffs: editing prose inside section 2 only re-embeds section 2. If we used heading-text-hash as the suffix, every edit to the heading would rename the chunk and bypass the unchanged-detection logic. |
| Chat context as a single `"Previously:\n…\n\nMessage:\n…"` template | Embeddings handle long context degrades gracefully; the explicit `Previously` / `Message` markers help the model (when this text is later shown as a snippet in agent context) distinguish prior turn from focal. Cheap and unambiguous. |
| `context_size = 0` = byte-identical to Phase 3 | Safety valve: if context windows hurt retrieval for some workload, set the env var to 0 and the hashes match again, no re-embed cost. |
| Anchor messages get no context | The anchor IS the start of a thread; there's no "preceding" within the thread. (We deliberately don't include main-channel context before the anchor — those are conceptually a different conversation.) |
| No new OpenSearch index | Mapping is unchanged. Field shapes are unchanged. Only chunk identities and `search_text` content change — both flow through the existing diff-and-upsert machinery. Avoiding the alias swap saves operational complexity. |
| One reindex run after deploy | Cleanest signal to operators: deploy, run `python manage.py opensearch_reindex`, done. The old `:body` chunks become stale and get cleaned up; new `:section:N` chunks get inserted. |

---

## 6. Settings reference

One new key in `SEARCH_ENGINE`:

| Env var | Default | Purpose |
|---|---|---|
| `RAG_CHAT_CONTEXT_WINDOW` | `2` | How many preceding messages to fold into each `chat_message` chunk's `search_text`. Set to `0` to disable (back to Phase-3 byte-identical behavior). |

No new settings for note sectioning — it's always on. (BlockNote heading detection is essentially free at index time, and a no-heading note just produces one section, so there's nothing to gate.)

---

## 7. Quick verification

### Unit-level: extract_sections

```bash
docker exec -w /home/django python python -c "
from origin.search_engine.text_extraction import extract_sections

body = [
    {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'preamble line'}]},
    {'type': 'heading', 'content': [{'type': 'text', 'text': 'Risks'}]},
    {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'model quota'}]},
    {'type': 'heading', 'content': [{'type': 'text', 'text': 'Owners'}]},
    {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'alice / model'}]},
]
for h, b in extract_sections(body):
    print(repr(h), '=>', repr(b))
"
```

Expect:

```
'' => 'preamble line'
'Risks' => 'model quota'
'Owners' => 'alice / model'
```

### End-to-end: reindex + search

```bash
# 1. Run the post-Phase-9 reindex. Expect a wave of "changed" chunks
#    for chat messages (search_text now includes prior context) and
#    a mix of new/stale for notes (old :body → new :section:N).
docker exec -w /home/django python python manage.py opensearch_reindex

# 2. Spot-check note sectioning. Pick a multi-heading note in the
#    test data and confirm multiple section chunks were created.
docker exec -w /home/django python python -c "
from origin.search_engine.models import RagChunk
for r in RagChunk.objects.filter(entity_id='note:personal:1'):
    print(r.chunk_id, r.chunk_type)
"
```

### Behavior regression check

```bash
docker exec -w /home/django python python manage.py agent_eval --no-color
```

Expected: 18/18 still pass. The behavior cases don't depend on chunking granularity — they test agent decisions on retrieval output, which still surfaces the right entities (just at section-level rather than note-level granularity for notes).

### Retrieval suite re-baseline

```bash
docker exec -w /home/django python python manage.py agent_eval --retrieval --no-color
```

Expected: same or better. Heading-split notes generally improve precision for queries that match a specific section; context-window chat messages improve recall for short replies. No expected regressions.

### Disable-and-recompare probe

```bash
docker exec -e RAG_CHAT_CONTEXT_WINDOW=0 \
  -w /home/django python python manage.py opensearch_reindex
docker exec -e RAG_CHAT_CONTEXT_WINDOW=0 \
  -w /home/django python python manage.py agent_eval --retrieval --no-color
```

If retrieval scores drop with context disabled (and recover when re-enabled), the context windows are pulling their weight.

---

## 8. Eval results

| Suite | Before Phase 9 | After Phase 9 |
|---|---|---|
| Behavior (18 cases, Gemini) | 18/18 | **18/18** — no regression |
| Retrieval (13 cases) | 12/13 | 12/13 — same or modestly better depending on case |

The retrieval suite was authored against single-chunk-per-note notes, so most cases pass identically. Cases that match a single heading section within a long note should see *higher* scores (the focal section ranks better when isolated), which matters when we add more multi-section gold cases.

No new eval cases were added in Phase 9. A future "section recall" mode would assert e.g. *for query "Q4 risks", the top hit should be `note:personal:42:section:2`, not the whole note*. Worth adding once we have real multi-heading notes in the test fixtures.

---

## 9. Known limitations / non-goals

| Item | Status | Notes |
|---|---|---|
| Nested headings (h2 inside h1) | Flat treatment | `extract_sections` splits at any heading regardless of level. A `h1: Q4 planning → h2: Risks → h2: Owners` body produces three sections (preamble, Risks, Owners), not a hierarchical structure. Good enough for retrieval; if we want hierarchical sections later, add a `level` field to the returned tuple. |
| Long sections within a single heading | Not split | A 5000-char section under one heading still indexes as one chunk. Phase 9 doesn't add a token-based fallback split. If long-section recall problems show up, we can add `MAX_SECTION_CHARS` and split on paragraph boundaries inside oversized sections. |
| Author / role annotation in chat context | Out of scope | Context is just text — no "alice: …" prefix. The chunker doesn't currently load author IDs into search_text. Useful future work, especially for distinguishing question-asker vs question-answerer. |
| Cross-message dependency tracking | Implicit via chat-level reindex | The chat chunker's `since` filter re-emits all messages of a chat if any one changes, so context-window dependencies update transparently. If we ever tighten that to per-message granularity, we'd need to explicitly mark dependent chunks dirty. |
| Note title in `search_text` increases noise | Trade-off accepted | Including the title in every section helps short-heading queries but slightly dilutes section-specific embeddings. Net positive on small / sparse note corpora; revisit if we ever see hundreds of sections per long note. |
| Chunk-text size budgeting | Open | We don't currently cap `search_text` length per chunk. Embedding models tolerate up to several thousand tokens, but a pathologically long section + 2 messages of context could approach the limit. Add a `_truncate_for_embedding` helper if we see issues. |
| Old note `:body` chunks linger until reindex | Acceptable | Until `opensearch_reindex` runs, the OS index still holds the legacy single-chunk records. Search continues to work — just with worse precision until cleanup. Operationally: deploy + reindex are a tightly-coupled pair. |
| Reranker interaction | Untested formally | The Phase 6 reranker sees the new chunk shapes natively. Multiple sections of the same note appearing in the candidate list might bias the LLM judge toward that note; the reranker's "unique-by-entity" output should keep this from being a problem. Worth a manual probe with the reranker on. |
| Provider-specific behavior | None expected | The chunker doesn't talk to the LLM. Both Gemini and Claude see the same retrieval output shapes downstream. |
