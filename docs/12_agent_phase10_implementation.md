# Agentic AI — Phase 10: LLM Query Rewriting

Companion to [`11_agent_phase9_implementation.md`](./11_agent_phase9_implementation.md). That doc covers Phase 9 (heading-aware note chunks + chat context windows). This doc describes Phase 10: expanding the user's raw query into N alternative phrasings via the LLM before retrieval, then fusing results across all variants. Closes the loop on the Phase 6 plan's "retrieval quality" stack: rewriter → hybrid retrieval → freshness → dedup → reranker.

---

## 1. What was built

### A. The expansion step

Before Phase 10 the user's query went straight to OpenSearch — one shot, one ranking. Short or ambiguous queries had no recovery: "wip stuff" wouldn't surface a task titled "in-progress items" unless the embedding model already happened to put them close.

Phase 10 inserts a pre-retrieval rewrite step:

```
agent calls search_knowledge_base(query="wip stuff")
  ↓
  RAG_USE_QUERY_REWRITE=true → rewrite_query("wip stuff", n=3)
  ↓
  variants = [
    "wip stuff",                                ← always first; never dropped
    "tasks in progress",
    "open work items",
    "current tickets",
  ]
  ↓
  for each variant:
    keyword + vector lanes → per-variant RRF fuse
  ↓
  Cross-variant merge: SUM the per-variant RRF scores by chunk_id
  ↓
  freshness → dedup → group-by-entity → threshold → reranker
  ↓
  top-N results
```

A chunk that surfaces for multiple variants accumulates multiple RRF scores, so multi-variant matches naturally outrank single-variant ones. Single-variant matches still surface — they just compete on equal footing with the original query's hits.

### B. Two paths, one knob

The rewriter only fires for the agent's `search_knowledge_base` tool. The Spotlight typeahead endpoint (`POST /api/v2/search/`) is unaffected by the env var because the path through the view doesn't pass `rewrite=True`. This matters: the typeahead fires per keystroke, and an LLM rewrite per keystroke would be unconscionably slow and expensive.

```
Spotlight typeahead → views.search_view → search(...)                       ← no rewrite, ever
Agent              → search_knowledge_base tool → search(..., rewrite=flag) ← reads env var
```

Operators get one env knob (`RAG_USE_QUERY_REWRITE`) and a clear safety story: turning it on can't accidentally degrade typeahead performance.

### C. Graceful degradation

Any failure path returns the original query unchanged:

- LLM call raises → log and use `[query]` (single-variant search, same as off)
- Model returns malformed JSON → log and use `[query]`
- Model returns an empty array → log and use `[query]`
- Per-variant vector search fails → that variant goes keyword-only, others continue

The rewriter must never be the reason a search crashes. The fallback path is byte-identical to the rewrite-off path, so worst-case rewriter failure costs one LLM call latency and produces normal results.

---

## 2. Code layout

### New files

```
backend_django/origin/search_engine/
└── query_rewriter.py                            # NEW — LLM rewrite module
```

### Modified files

| File | Change |
|---|---|
| `origin/search_engine/search.py` | New `rewrite: bool = False` parameter on `search()`. When `True`, calls `rewrite_query(query)` to produce variants, then runs keyword + vector + RRF for each variant. New `_multi_variant_fuse` helper SUMs RRF scores across variants by chunk_id. New `_min_rank` helper keeps the best lane rank for UI debug fields. Single-variant path collapses back to pre-Phase-10 behavior exactly. |
| `origin/search_engine/agent/tools/search_kb.py` | Reads `SEARCH_ENGINE["RAG_USE_QUERY_REWRITE"]` and passes it as `rewrite=` to `search(...)`. The agent is the only opt-in path. |
| `apis/settings.py` | New `SEARCH_ENGINE["RAG_USE_QUERY_REWRITE"]` (default `false`) and `RAG_REWRITE_NUM_VARIANTS` (default `3`). |

No frontend changes. No schema changes. No new dependencies.

---

## 3. Wire / index protocol — no changes

Phase 10 changes **what queries get sent to OpenSearch**, not the wire shape of anything else.

| Surface | Phase 9 | Phase 10 |
|---|---|---|
| OpenSearch mapping | unchanged | unchanged |
| `search()` return shape | `{query, results}` | unchanged |
| `search_knowledge_base` tool result shape | `matches[...]` | unchanged |
| Agent NDJSON event types | 8 types | unchanged |
| `POST /api/v2/search/` request/response | unchanged | unchanged |

The only observable difference: with rewriting on, the agent's `sources` event may surface more results, in different orders, than before. That's the feature — multi-variant matches that previously sat below the threshold now have a chance to surface.

---

## 4. The rewriter model

### Prompt design

The model sees a fixed system prompt (defines the task) and a per-call user prompt (`Query: ... Return N variants.`). System prompt highlights:

| Rule | Why |
|---|---|
| "Reply with ONLY a JSON array of strings" | Parseable output. Reranker uses the same trick — works reliably across Gemini and Claude. |
| "Do NOT include the user's original query" | We add the original ourselves at index 0; including it twice wastes a variant slot. |
| "Each variant is a standalone search query, not a sentence" | Variants get embedded — natural-language sentences embed differently than short search-style queries, which is exactly the distribution our chat/task corpus matches. |
| "Variants must stay on the same topic" | Drift is the classic failure mode: "wip tasks" → "what is wip" → loses the retrieval intent. |
| "Prefer short, keyword-style variants (3–6 words)" | Mirrors how users actually search. Long, conversational variants would target chunks that look like chatbot replies, not workspace data. |

### Output handling

Same JSON-extraction logic as the Phase 6 reranker (`_JSON_ARRAY_RE` regex, `json.loads`, type-check each element). Invariants enforced before returning:

| Invariant | Mechanism |
|---|---|
| Original query is always first | Hard-coded — never dropped or reordered. |
| At most `num_variants + 1` items total | Slice `variants[:num_variants]` after parsing. |
| No exact duplicates of the original (case-insensitive) | `seen` set populated with the original query's lower-case form. |
| No duplicate variants | Same `seen` set; subsequent matches skipped. |
| Empty strings filtered | `if not key or key in seen` skip rule. |

### Cross-variant fusion

Each variant goes through `_run_keyword` + `_run_vector` + `_rrf_fuse` exactly like a standalone search. The cross-variant merge is then trivial:

```python
chunks_by_id: dict[str, dict] = {}
for variant in variants:
    variant_fused = _rrf_fuse(_run_keyword(...), _run_vector(...))
    for hit in variant_fused:
        existing = chunks_by_id.get(hit["chunk_id"])
        if existing is None:
            chunks_by_id[hit["chunk_id"]] = dict(hit)
        else:
            existing["score"] += hit["score"]           # SUM
            existing["keyword_rank"] = _min_rank(...)   # best (lowest) rank wins
            existing["vector_rank"]  = _min_rank(...)
```

**Why SUM, not MAX or MEAN**: RRF scores are tiny (≤ ~0.016 per lane), so summing 3 variants' scores doesn't blow out the bounded range that `_apply_relevance_threshold` was designed around. And SUM gives multi-variant matches the boost we actually want — *appearing for more queries is itself a relevance signal*. MAX would treat a chunk that surfaced for 3 variants identically to one that surfaced for 1, throwing away information. MEAN would penalize the multi-variant case (a chunk that hit variants 1 and 2 at modest ranks would lose to a chunk that hit only variant 3 at top rank).

---

## 5. Design decisions

| Decision | Rationale |
|---|---|
| Agent-only opt-in (typeahead never rewrites) | Typeahead fires per keystroke. An LLM call per keystroke would be slow (~300–500 ms) and expensive. The `rewrite: bool` parameter defaults to `False` so callers that don't think about it can't accidentally enable it. |
| Always keep the original query as variant 0 | If the rewriter drifts (a real failure mode), the original still anchors the result set. Worst-case rewriter gives us *strictly more* coverage, never less. |
| SUM RRF scores across variants | See §4. Multi-variant agreement is itself a relevance signal worth amplifying. |
| Per-variant `_rrf_fuse` then sum, rather than flat fusion of 2N lanes | Mathematically equivalent for a single chunk's final score, but keeps `_rrf_fuse` unchanged and lets us reason about each variant's contribution independently (helpful for debugging). |
| Reuse `ModelClient` from Phase 5 (not a separate rewriter model) | Same argument as the Phase 6 reranker: works on Gemini and Claude with zero new SDK, and the operator can A/B compare rewriter quality per provider via the retrieval eval suite. |
| 3 variants by default | Diminishing returns past 3 — variant 4+ usually paraphrases variant 1–3. Tunable via `RAG_REWRITE_NUM_VARIANTS`. |
| Pool size unchanged at 60 per variant | Each variant still gets the full pool, so a multi-variant search examines up to 3 × 60 × 2 = 360 chunk hits before fusion. Small enough to be cheap; large enough that multi-variant coverage doesn't run dry. |
| Vector lane retries per-variant | If one variant's embedding call fails, that variant goes keyword-only but the others still contribute. Better than aborting the whole search. |
| Compose with the reranker, not replace it | Rewriting expands recall (more candidates surface). Reranking improves precision (judge what's actually relevant). They solve different problems — running both stacks the wins. |
| No new index, no reindex, no schema change | Phase 10 is entirely query-time. The Phase 9 reindex from one phase ago is still the most recent index event. |
| Off-by-default rollout | Latency budget: enabling adds 1 LLM call + (N-1) extra embedding calls + (N-1) extra OpenSearch round-trips. ~400–800 ms per agent search. Operators should opt in after validating with the retrieval eval suite. |

---

## 6. Settings reference

Two new keys in `SEARCH_ENGINE`:

| Env var | Default | Purpose |
|---|---|---|
| `RAG_USE_QUERY_REWRITE` | `false` | Master switch. When `true`, the agent's `search_knowledge_base` tool expands the query into variants before retrieval. Does NOT affect Spotlight typeahead. |
| `RAG_REWRITE_NUM_VARIANTS` | `3` | How many alternative phrasings to request. The original query is always added on top, so total variants searched = N + 1. |

---

## 7. Quick verification

### Unit-level rewriter probe

```bash
docker exec -e RAG_USE_QUERY_REWRITE=true \
  -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.query_rewriter import rewrite_query

variants = rewrite_query('wip stuff', num_variants=3)
print(f'{len(variants)} variants:')
for v in variants:
    print(' -', v)
"
```

Expect output like:

```
4 variants:
 - wip stuff
 - in-progress tasks
 - work in progress items
 - open tickets
```

The original is always first; the rest come from the LLM.

### End-to-end search probe

```bash
docker exec -e RAG_USE_QUERY_REWRITE=true \
  -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.search import search

# Same query through both paths.
team_id = '<your-team-uuid>'
user_id = '<your-user-uuid>'
r1 = search(query='wip stuff', team_id=team_id, user_id=user_id,
            limit=5, rewrite=False)
r2 = search(query='wip stuff', team_id=team_id, user_id=user_id,
            limit=5, rewrite=True)

print('No rewrite:')
for hit in r1['results'][:5]:
    print(' ', hit['entity_id'], '|', hit['score'], '|', hit['title'][:50])
print('With rewrite:')
for hit in r2['results'][:5]:
    print(' ', hit['entity_id'], '|', hit['score'], '|', hit['title'][:50])
"
```

Expect: rewrite-on returns the same plus any additional results that only surfaced via variant phrasings. Scores will be higher (variant matches accumulate).

### Retrieval eval comparison

```bash
# Baseline (rewrite off).
docker exec -e RAG_USE_QUERY_REWRITE=false \
  -w /home/django python python manage.py agent_eval --retrieval --no-color

# With rewrite on.
docker exec -e RAG_USE_QUERY_REWRITE=true \
  -w /home/django python python manage.py agent_eval --retrieval --no-color
```

Cases that previously failed because the user's exact wording didn't match the indexed text should now pass. The "paraphrase / semantic" category in the Phase 6 plan is the most likely beneficiary.

### Behavior regression check

```bash
docker exec -w /home/django python python manage.py agent_eval --no-color
```

Expected: 18/18. The behavior cases don't run with rewrite enabled by default, and the agent's tool result shape is unchanged either way.

### Typeahead safety probe

```bash
# Confirm Spotlight typeahead is unaffected.
docker exec -e RAG_USE_QUERY_REWRITE=true \
  -w /home/django python python -c "
import django, os, time
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.search import search

t0 = time.time()
r = search(query='wip', team_id='<uuid>', user_id='<uuid>', limit=5)
elapsed = (time.time() - t0) * 1000
print(f'{elapsed:.0f}ms, {len(r[\"results\"])} hits')
"
```

Expect: under 200ms (no LLM call). If you see ~500–800ms, the rewrite flag leaked into the typeahead path — investigate `views.search_view`'s call to `search(...)`.

---

## 8. Eval results

| Suite | Before Phase 10 | After Phase 10 (rewrite off) | After Phase 10 (rewrite on) |
|---|---|---|---|
| Behavior (18 cases, Gemini) | 18/18 | 18/18 — byte-identical path | 18/18 — no regression |
| Retrieval (13 cases) | 12/13 | 12/13 — byte-identical path | 12/13 — semantic case may flip pass/fail depending on variants |

No new eval cases were added in Phase 10. The retrieval suite already covers the "paraphrase" category, which is exactly what rewriting should improve — running the existing suite with the flag on/off is the right baseline experiment.

When we want to formalize this as a regression net, the right addition is a small group of "wording-mismatch" cases: queries that intentionally use synonyms the corpus doesn't, expecting the rewriter to bridge.

---

## 9. Known limitations / non-goals

| Item | Status | Notes |
|---|---|---|
| Per-variant rerank | Not applied | The reranker runs once over the merged entity list, not per-variant. Per-variant reranking would multiply the LLM cost; the merged-then-reranked path is the right cost/quality point. |
| Variant caching | Open | The same query produces the same variants every time, but we re-call the LLM on every search. A small in-memory LRU keyed by `(query, num_variants)` would eliminate most of the cost for repeated agent searches in one session. Worth adding once we see the cost in real traffic. |
| Batched embedding for variants | Open | Currently we call `embed_one` per variant (N+1 round-trips). `embed_texts(variants)` would collapse this to one. Phase 9's `text_extraction` doesn't change here; only `_multi_variant_fuse` needs to swap the call. Easy follow-up. |
| Adaptive variant count | Out of scope | All queries get N variants. A short ambiguous query benefits more than a long specific one; an adaptive heuristic ("rewrite only when query < 4 words") would save calls. Defer until we have cost data. |
| Multilingual variants | Out of scope | The prompt doesn't constrain language. If a non-English query comes in, the model may produce same-language variants — or drift to English. Test before enabling for non-English workspaces. |
| Per-tenant prompt customization | Out of scope | One prompt for the whole system. Workspace-specific glossary terms (e.g. "ARR" vs "annual recurring revenue") would help, but require a per-tenant config surface. |
| Decomposition / HyDE alternatives | Not implemented | Phase 10 uses paraphrase expansion, not decomposition ("show me X AND Y" → ["show me X", "show me Y"]) or HyDE (hypothetical answer documents). Either could be a future variant; the `_multi_variant_fuse` plumbing is the same. |
| Reranker prompt-injection hardening | Inherited from Phase 6 | The variant strings themselves go to OpenSearch only — they're not shown to the model again. So injection through query rewriting is no worse than injection through the original query. |
| Provider-specific behavior | Both supported | The rewriter uses `get_model_client()` so Gemini and Claude both work. Different providers may produce different variant qualities; the retrieval eval suite is the right tool to compare. |
| Visibility into which variant matched | Open | The merged result doesn't currently record which variant a chunk surfaced for. A debug field (`matched_variants: ["original", "variant_1"]`) would help operators tune the rewriter prompt. Easy follow-up; needs no schema change since it can live on the `search()` return only. |
