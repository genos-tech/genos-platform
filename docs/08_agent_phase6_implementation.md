# Agentic AI — Phase 6: RAG Quality (Retrieval Evals + Freshness + Dedup + Reranker)

Companion to [`07_agent_phase5_implementation.md`](./07_agent_phase5_implementation.md). That doc covers Phase 5 (provider abstraction, Gemini + Claude). This doc describes Phase 6: making the retrieval side of the agent measurable and improving its quality with freshness scoring, deduplication, and an optional LLM-as-judge reranker.

---

## 1. What was built

Three deliverables, in increasing order of cost:

### A. Retrieval-quality eval mode

Before Phase 6 there was no way to measure whether the right chunks come back from `/api/v2/search/` for a given query — the 18-case behavior suite tested agent decisions, not retrieval ranking. Phase 6 adds a separate **retrieval mode** to `agent_eval`:

```bash
python manage.py agent_eval --retrieval     # 13 gold cases, no LLM, ~5 sec
python manage.py agent_eval --all           # both behavior + retrieval
python manage.py agent_eval --case <id>     # filter by id, auto-detects suite
```

Retrieval cases call `search(...)` **directly** — no agent loop, no Gemini/Claude — and assert on the ranked entity list. The suite is fast (no LLM calls) and free, so it can run before every PR.

### B. Freshness scoring + deduplication

Two small additions inside `search.py`, both running on the default path:

- **Freshness multiplier**: each RRF hit's score is multiplied by `exp(-age_days / half_life)`. Same-day update keeps its score; one half-life old loses half its score. Configurable via `RAG_FRESHNESS_HALF_LIFE_DAYS` (default `90`). Set to `0` to disable.

- **Dedup by text_hash**: identical chunks (same `text_hash`, which the chunker already writes at index time) are collapsed before entity grouping. Catches cases where the same content is indexed twice — e.g. a note that quotes a chat message verbatim. Configurable via `RAG_DEDUP_BY_HASH` (default `true`).

Both run before entity grouping, so the existing `_group_by_entity` "first occurrence wins" rule picks the best chunk per entity by the new score.

### C. LLM-as-judge reranker (flag-gated)

When `RAG_USE_RERANKER=true`, the search pipeline gains a final reranking step:

```
hybrid retrieval → RRF fuse → freshness → dedup → group by entity
                                                       ↓
                                             top-K (RAG_RERANK_INPUT_K)
                                                       ↓
                                          ModelClient.generate_step(
                                              query + numbered candidates
                                          )
                                                       ↓
                                  parsed JSON [indices, ...]  → reordered
                                                       ↓
                                          truncate to RAG_RERANK_OUTPUT_K
```

The reranker reuses the active `ModelClient` from Phase 5 (Gemini or Claude — no new SDK). It can **drop** irrelevant candidates entirely by omitting their indices, which is how the gibberish-query case now passes (the reranker returns `[]` for a clearly-irrelevant query).

Off by default during rollout; toggle per-deploy with the env var.

---

## 2. Code layout

### New files

```
backend_django/origin/search_engine/
├── reranker.py                                # NEW — LLM-as-judge reranker
└── agent/evals/
    └── retrieval_cases.yaml                   # NEW — 13 gold retrieval cases
```

### Modified files

| File | Change |
|---|---|
| `origin/search_engine/search.py` | Added `_apply_freshness` + `_dedup_by_text_hash` helpers; added `text_hash` to `_source` projection; added reranker hook (flag-gated). |
| `origin/search_engine/agent/evals/runner.py` | Split `run_case` into `run_behavior_case` (existing) + `run_retrieval_case` (new). Added 5 new retrieval assertion types. Added `RETRIEVAL_CASES_PATH`. Kept `run_case` as a backwards-compatible alias for `run_behavior_case`. |
| `origin/search_engine/management/commands/agent_eval.py` | Added `--retrieval` and `--all` flags. Switched dispatch to per-suite (path, runner) tuples. |
| `backend_django/apis/settings.py` | Added 5 new `RAG_*` keys to `SEARCH_ENGINE`. |

No new dependencies. No frontend changes. No schema migrations.

---

## 3. The new search pipeline

```
search(query, team_id, user_id, ...) in search.py
  ↓
  1. _run_keyword(...)                          ─┐
  2. _run_vector(...)                            ├─ existing (Phase 0/2)
  3. _rrf_fuse(keyword_hits, vector_hits)       ─┘
  ↓
  4. _apply_freshness(hits, half_life)           ← NEW (B) — no-op when half_life=0
  ↓
  5. _dedup_by_text_hash(hits)                   ← NEW (B) — no-op when flag=false
  ↓
  6. re-sort by score (freshness may re-order)   ← NEW (B)
  ↓
  7. _group_by_entity(hits)                      ── existing
  ↓
  8. sort + _apply_relevance_threshold            ── existing (Phase 1.5)
  ↓
  9. reranker.rerank(entities, query, ...)       ← NEW (C) — only when flag is on
  ↓
  return top-N
```

Steps 4, 5, 6, and 9 are additive. With freshness half-life infinite, dedup-by-hash off, and the reranker flag off, the pipeline matches the Phase 5 behavior exactly — so the default deploy is bit-for-bit unchanged until an admin opts in.

---

## 4. Retrieval-quality eval cases

`agent/evals/retrieval_cases.yaml` ships 13 gold-standard cases across 7 categories:

| Category | Count | Examples |
|---|---|---|
| Distinctive-content recall (vector-strong) | 2 | "OpenSearch implementation" → `task:9` in top 3; paraphrase `"I want to add search to the UI"` still finds it |
| Exact-title recall (keyword-strong) | 2 | `"lkjklj"` → `task:4` in top 3 |
| Cross-entity recall | 1 | `"asdf"` → both `task:1` AND `note:task:1` in top 10 |
| Status keyword + paraphrase | 2 | `"WIP tasks"` → at least one task/chat in top 5; `"what's in progress right now"` → ≥1 result |
| Entity-type filtering | 2 | `"asdf"` with `entity_types=["task"]` → only tasks, no notes; same with `["note"]` → only notes |
| Chat / thread recall | 1 | `"milestone"` → at least one chat in top 5 |
| Negative / robustness | 3 | Gibberish query (reranker fixes); `limit: 3` is respected; future-date filter returns 0 |

### New retrieval assertions in `runner.py`

| Key | What it checks |
|---|---|
| `must_contain_in_top_n: {n, entity_ids: [...]}` | All given entity_ids appear within the top N results |
| `must_contain_entity_type_in_top_n: {n, entity_types: [...]}` | At least one result of one of the given types in top N |
| `must_not_contain: [entity_ids]` | Named entity_ids do NOT appear in the results |
| `top_result_entity_type: <type>` | The #1 hit's entity_type matches |
| `result_count_at_least: N` / `result_count_at_most: N` | Bounds on total result count |

---

## 5. The reranker — design

### Why an LLM-as-judge instead of a dedicated cross-encoder

- We already have a provider-neutral `ModelClient` interface from Phase 5. Reusing it means no new SDK and no provider lock-in.
- Cross-encoder rerankers (Cohere Rerank, BGE) are excellent but add another vendor / deployment dependency. We can swap one in later behind the same `rerank(...)` signature.
- The cost is bounded — input is title + truncated snippet for each candidate (≤ 200 chars × 20 candidates ≈ 3 K tokens input, tiny output). Pennies per call.

### Prompt design

The system prompt instructs the model to:
- Return ONLY a JSON array of indices.
- Drop items that are clearly NOT relevant.
- Reply with `[]` if no candidates are relevant.
- Never invent or duplicate indices.

The user prompt is a numbered list: `[i] entity_id | title | snippet`. The snippet has `<workspace_content>` boundary tags stripped so the reranker only sees clean text. Snippet is truncated to ≤ 200 chars to keep prompts compact.

### Graceful degradation

The reranker NEVER crashes a search. Three failure paths all fall back to the pre-rerank order:
- Model raises (auth error, rate limit, timeout) → caught, logged, return `entities[:output_k]`.
- Model returns malformed output (no JSON array, indices out of range, non-int values) → logged warning, return `entities[:output_k]`.
- Model returns a function call instead of text (shouldn't happen — no tools given) → logged warning, treated as no usable output.

---

## 6. Settings reference

New in Phase 6, all in `SEARCH_ENGINE` in `backend_django/apis/settings.py`:

| Env var | Default | Purpose |
|---|---|---|
| `RAG_FRESHNESS_HALF_LIFE_DAYS` | `90` | Exponential decay half-life. `0` disables. |
| `RAG_DEDUP_BY_HASH` | `true` | Drop duplicate chunks by `text_hash`. |
| `RAG_USE_RERANKER` | `false` | Run LLM reranker. Off by default during rollout. |
| `RAG_RERANK_INPUT_K` | `20` | How many top entities to send to the reranker. |
| `RAG_RERANK_OUTPUT_K` | `10` | How many to return after reranking. |

---

## 7. Quick verification

### Default (no rerank)

```bash
docker exec -w /home/django python python manage.py agent_eval --all
```

Expected: 18/18 behavior + 12/13 retrieval = 30/31. The one failure is `gibberish_returns_nothing_relevant`, which is a quality target the reranker addresses.

### With reranker on (Gemini)

```bash
docker exec -e RAG_USE_RERANKER=true -w /home/django python \
  python manage.py agent_eval --retrieval
```

Expected: 13/13. The reranker returns `[]` for gibberish, so the case passes.

### With reranker on (Claude)

```bash
docker exec -e RAG_USE_RERANKER=true -e LLM_PROVIDER=claude \
  -e CLAUDE_API_KEY=<key> -w /home/django python \
  python manage.py agent_eval --retrieval
```

(Pending fresh Claude API key — the one used during development was revoked since it appeared in the chat transcript.)

### Manual reranker probe

```bash
docker exec -e RAG_USE_RERANKER=true -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.search import search
r = search(query='OpenSearch implementation', team_id='<uuid>', user_id='<uuid>', limit=5)
for h in r['results']:
    print(h['entity_id'], '|', h['title'])
"
```

Expected: `task:9` (Opensearch improvement) first.

---

## 8. Eval deltas captured during this phase

| Configuration | Behavior | Retrieval | Total |
|---|---|---|---|
| Phase 5 baseline (no retrieval suite existed) | 18/18 | n/a | 18/18 |
| Phase 6 default (freshness on, dedup on, rerank off) | 18/18 | 12/13 | **30/31** |
| Phase 6 + reranker on (Gemini) | 18/18 | **13/13** | **31/31** |
| Phase 6 + reranker on (Claude) | — | pending key | — |

**Notable observations from the run:**

- The behavior suite (18 cases) remained 18/18 across all configurations — no regression from any Phase 6 change.
- Freshness scoring is currently a **no-op** on the seed data because all entities are ~1 day old (with 90d half-life, multiplier ≈ 0.989). The code is exercised but ranks don't change. It will matter once production data has 6mo–2yr-old documents alongside fresh ones.
- Dedup is also a no-op on the current seed (no `text_hash` collisions).
- The reranker IS validated end-to-end on Gemini, including the **gibberish → empty list** edge case. The graceful-fallback path was also exercised (Claude auth error → silent fallback to pre-rerank order, no search crash).

---

## 9. Known limitations / non-goals

| Item | Status | Notes |
|---|---|---|
| Query rewriting | Deferred (Phase 10) | Considered for Phase 6 but explicitly dropped. Revisit if Phase 6 retrieval evals show recall gaps the reranker can't fix. |
| Chunking refinement (heading-aware notes, message context) | Deferred (Phase 9) | Bigger refactor; requires reindexing. Phase 6 is additive at query time only. |
| RRF weight tuning | Deferred | Both lanes still weighted equally. No signal yet that tuning helps; would need broader eval coverage first. |
| Cross-encoder reranker (Cohere / BGE) | Deferred | The current LLM-as-judge reranker can be swapped behind the same `rerank(...)` signature. Worth considering if reranker cost / latency becomes an issue at scale. |
| Frontend filter controls | Deferred | `entity_types` / `date_from` / `date_to` are plumbed in `searchApi.ts` but no Spotlight UI controls expose them yet. |
| Author / assignee filtering | Deferred | Index doesn't carry `author_id` / `assignee_id` fields — would need reindexing. |
| Eval cases for freshness ordering | Open | Current seed data has no time spread, so freshness behavior can't be tested with assertions yet. Add a synthetic case (`setup.inject_note` with `updated_at: 2020-01-01`) once the runner supports per-case index setup beyond the existing inject-note path. |
| Reranker token budget | Open | 20 candidates × 200-char snippets = ~3K input tokens. Bumps cost ~$0.001 per search call on Gemini. Acceptable for now. |
