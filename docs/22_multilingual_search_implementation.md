# 22 · Multilingual Search (BM25) — Implementation

Status: **Shipped (local/dev)** — the OpenSearch keyword lane now works for all
7 UI languages (`en, ja, es, fr, zh, ar, hi`). Index schema bumped **v2 → v3**.
This doc covers the problem, what was built, how it was verified, the known
limitations, and how to roll it out to production.

## Why

The app ships 7 UI languages (`frontend/weikiy/src/i18n/locales/`), but the
search engine that powers **Spotlight** and the **AI Agent** was tuned for
English only. Two clarifications that shaped the whole design:

- **It's a tokenization problem, not a chunking problem.** Chunking
  (`ingestion.py` + `chunkers/`) splits by message / heading / character
  count — already language-agnostic. The "Japanese has no spaces" issue
  bites at the **BM25 analyzer layer**, where text is broken into searchable
  terms.
- **The Agent needed no frontend change.** `frontend/weikiy/src/services/agentApi.ts`
  just sends the query; the Agent's `search_knowledge_base` tool calls the
  backend `search()`. Once `search()` is multilingual, the Agent improves
  automatically.

### What was actually broken

The hybrid retriever has two lanes:

| Lane | Before | Notes |
|------|--------|-------|
| **Vector (k-NN)** | ✅ already multilingual | active provider is `EMBEDDING_PROVIDER=vertex`, `gemini-embedding-001` (multilingual). |
| **Keyword (BM25)** | ❌ degraded for CJK | used Lucene's `standard` tokenizer. |

The `standard` tokenizer shatters spaceless CJK into **per-character unigrams**
(`東京都` → `東 / 京 / 都`): high recall, **low precision**, and bad ranking. For
**typeahead** it was worse — a Kanji title produced 1-char tokens that the
`edge_ngram(min=2)` filter dropped entirely, so CJK prefix-search returned
nothing. Latin languages with accents (es/fr) and Arabic also lacked
Unicode/accent normalization (`café` ≠ `cafe`).

So this is a **precision + exact-keyword + typeahead upgrade** — Japanese/Chinese
were "mushy", not dead (the vector lane carried them).

## What was built

Two OpenSearch analysis plugins + additive analyzer subfields. **No
per-request language signal** is needed — one analyzer set serves every
language, and the Japanese morphological analyzer degrades gracefully on
non-Japanese text.

### Analyzer strategy

| Analyzer | Plugin | Role |
|----------|--------|------|
| `multilingual_icu` | `analysis-icu` | Universal base for all 7 languages. `icu_tokenizer` does dictionary-based word segmentation for ja/zh; `icu_folding` folds accents/Unicode (`café`→`cafe`); `icu_normalizer` (NFKC) unifies full/half-width forms. |
| `icu_prefix_index` / `icu_prefix_search` | `analysis-icu` | CJK/JA-aware typeahead (edge n-gram over ICU word tokens). |
| `japanese_kuromoji` | `analysis-kuromoji` | Best-in-class Japanese: base-form/inflection match (`走った`/`走って` → `走る`), `cjk_width` kana normalization, `ja_stop` particle removal. |

### Index mapping (additive — `index_config.py`)

Base fields (`title`, `search_text`, `snippet_text`) and the existing
`.en`/`.prefix` subfields are **untouched**, so English / exact-phrase
behavior is byte-for-byte preserved. New subfields added:

```
title.icu          search_text.icu          snippet_text.icu      (multilingual_icu)
title.ja           search_text.ja           snippet_text.ja       (japanese_kuromoji)
title.icu_prefix                                                   (CJK/JA typeahead)
```

`INDEX_SCHEMA_VERSION` bumped `v2 → v3`.

### Query (`search.py :: _run_keyword`)

`_run_keyword` is the **only** `multi_match` builder. It now fans the query
across the new subfields (and highlights them). `.ja` is weighted just above
`.icu` (kuromoji is the higher-precision Japanese lane); all new fields sit
**under** the base/`standard` boosts so an exact-phrase hit still wins ties.

```
fields: title^4, title.prefix^4, title.icu^3, title.ja^3.2, title.icu_prefix^3,
        snippet_text^2, snippet_text.icu^1.6, snippet_text.ja^1.7,
        search_text, search_text.en^0.8, search_text.icu^0.9, search_text.ja^1.0
```

### Query rewriter (`query_rewriter.py`)

The agent-path query rewriter's system prompt was English-only and could emit
English variants for a non-English query (polluting the RRF pool). Added a rule:
*"Write every variant in the same language and script as the user's query."*
(Agent path only; rewrite is off for Spotlight typeahead.)

### Architecture

```
user query (any language)
   │
   ├─ keyword lane  (_run_keyword)                       ┐
   │     multi_match best_fields over:                   │
   │       base (standard) ── exact phrase               │
   │       .en   (english_basic) ── EN stemming          │ analyzers applied
   │       .icu  (icu_tokenizer + icu_folding) ── all 7  │ at INDEX time;
   │       .ja   (kuromoji baseform) ── Japanese         │ query analyzed by
   │       .icu_prefix ── CJK/JA typeahead               │ each field's analyzer
   │                                                     ┘
   ├─ vector lane   (k-NN over `embedding`)  ── already multilingual
   ↓
 Reciprocal Rank Fusion (RRF) → group by entity → top-N
```

## Files changed

| File | Change |
|------|--------|
| `docker/opensearch/Dockerfile` (new) | `FROM opensearch:3.6.0` + install `analysis-icu` & `analysis-kuromoji` |
| `docker/docker-compose.yml` | `opensearch` service switched from `image:` to `build:` (image `opensearch-multilingual:3.6.0`) |
| `backend_django/origin/search_engine/index_config.py` | ICU + kuromoji analyzers, additive subfields, `INDEX_SCHEMA_VERSION` v2→v3 + v3 docstring |
| `backend_django/origin/search_engine/search.py` | new fields + highlights in `_run_keyword()` |
| `backend_django/origin/search_engine/query_rewriter.py` | same-language variant rule |
| `backend_django/origin/search_engine/agent/evals/fixture.py` | `_seed_multilingual_notes()` (ja/zh/es/ar) |
| `backend_django/origin/search_engine/agent/evals/retrieval_cases.yaml` | section "MULTI" — 5 multilingual cases |

## Rollout (local / dev)

The plugins must be in the running container **before** the index is created
(index creation references `icu_tokenizer`/`kuromoji_tokenizer`).

```bash
# 1. Build the ICU+kuromoji image and recreate the container on it
docker compose -f docker/docker-compose.yml --env-file docker/.env build opensearch
docker compose -f docker/docker-compose.yml --env-file docker/.env up -d --force-recreate opensearch
docker exec opensearch bin/opensearch-plugin list        # expect: analysis-icu, analysis-kuromoji

# 2. Recreate the v3 index + repopulate (re-embeds the corpus)
docker exec python bash -lc "cd /home/django && python manage.py opensearch_setup --recreate"
docker exec python bash -lc "cd /home/django && python manage.py opensearch_reindex"

# 3. (optional) eval fixture + suite
docker exec python bash -lc "cd /home/django && python manage.py agent_eval_setup --reseed"
docker exec python bash -lc "cd /home/django && python manage.py agent_eval --retrieval"
```

> `--update-mapping` alone is **insufficient**: analyzers live in index
> *settings* (require close/open), and `put_mapping` does **not** re-analyze
> existing documents. See the production path below for the zero-re-embed route.

## Verification

Run against the live v3 index (see `OPENSEARCH_COMMANDS.md` for the `_analyze`
and search helpers).

**1. Tokenization proofs (`_analyze`) — the definitive evidence:**

| Input | Field | Output |
|-------|-------|--------|
| `東京都に住んでいます` | `search_text` (old) | `東 京 都 に 住 ん で い ま す` (per-char unigrams) |
| `東京都に住んでいます` | `search_text.icu` | `東京 都 に 住 …` (word segments) |
| `走った` / `走って` / `走る` | `search_text.ja` | all → `走る` (base-form collapse — ICU can't do this) |
| `自然语言处理` | `search_text.icu` | `自然 语言 处理` |
| `café` / `cafe` | `search_text.icu` | both → `cafe` (accent folded) |

**2. End-to-end BM25-only (`use_vector: false`)** found the right doc for ja
(keyword + inflection), zh, es (bare `cafe` → `café` note via folding), and ar.

**3. Rewriter:** `機械学習の進捗について` → Japanese variants; `自然语言处理的项目状态`
→ Chinese variants.

**4. Retrieval eval (regression):** baseline **56/64** (v2 query) →
**59/64** (v3), with **zero regressions** — the v3 failure set is a strict
subset of baseline (additive invariant held), and 3 English cases even
improved (ICU normalization helped English recall too). All 5 multilingual
cases pass.

> Note on the eval cases: the CJK *recall* cases (`ml_ja_*`, `ml_zh_*`) also
> pass on v2 via shared-unigram recall, so they are **regression guards**, not
> v2-vs-v3 discriminators. The real before/after evidence is the `_analyze`
> proofs and `ml_es_accent_folding_cafe` (bare `cafe`, which only matches via
> `icu_folding`).

## Limitations

- **ICU over-folds Japanese kana.** `icu_folding` strips dakuten in the `.icu`
  field (`住んで` → `住んて`). Harmless here because the higher-boosted `.ja`
  kuromoji lane carries Japanese precision; the `.icu` field is the fallback.
- **ICU is not morphological for Chinese.** `icu_tokenizer` dictionary
  segmentation beats unigrams but is below a dedicated analyzer. If Chinese
  quality lags, add `analysis-smartcn` + a `search_text.zh` subfield
  (same pattern as `.ja`).
- **Single-char CJK typeahead.** `edge_ngram(min_gram=2)` drops 1-char word
  tokens, so typing a single Kanji won't hit the typeahead prefix lane (the
  full-token `.icu`/`.ja` fields still match). Lowering `min_gram` to 1 would
  make Latin "f" match everything, so it's left at 2.
- **No per-language ranking signal.** All languages share one boost profile.
  Boosts (`.ja^…`, `.icu^…`) were set by hand and should be tuned via eval as
  the multilingual corpus grows.
- **Re-embed on the dev rollout.** `opensearch_setup --recreate` clears the
  `RagChunk` table, so `opensearch_reindex` re-embeds everything. The accent
  folding / subfields don't *require* re-embedding (embeddings are independent
  of analyzers) — the production path below avoids it.

## Applying to production

The analyzer changes are **additive**, so production can adopt them **without
re-embedding** the corpus — embeddings are derived from text, not analyzers.

### 1. Plugins

- **AWS OpenSearch Service:** `analysis-icu` and Japanese (`kuromoji`) Analysis
  are bundled on all domains — **no action**. (`analysis-smartcn`, if you add
  Chinese later, is an optional associable package.)
- **Self-hosted / k8s:** bake the same `docker/opensearch/Dockerfile`
  (`opensearch-plugin install analysis-icu analysis-kuromoji`) onto every data
  node, or install + restart node-by-node.

### 2. Zero-re-embed migration (analyzers live in index settings → need close/open)

```
POST /<index>/_close
PUT  /<index>/_settings            # add the v3 analysis block (icu_normalizer,
                                   # icu_folding, multilingual_icu, icu_prefix_*,
                                   # japanese_kuromoji) — copy from index_config.py
POST /<index>/_open
PUT  /<index>/_mapping             # add .icu / .ja / .icu_prefix subfields
POST /<index>/_update_by_query?conflicts=proceed
  { "query": {"match_all": {}},
    "script": {"source": "ctx._source.index_schema_version = 'v3'"} }
```

`_update_by_query` rebuilds each document from its own `_source` (which already
contains the stored `embedding` vector), re-analyzing the text into the new
subfields while **preserving every vector** — no embedding-API calls, no DB
round-trip. The `_close`/`_open` window is the only brief unavailability
(seconds). Then deploy the `search.py` / `index_config.py` / `query_rewriter.py`
code (the `_run_keyword` field list must reference the new subfields).

**Alternative (zero downtime):** create a fresh `knowledge_chunks_v3` index with
the v3 settings, `_reindex` from the v2 index into it (preserves embeddings),
then atomically repoint the `knowledge_chunks_current` alias (see
`OPENSEARCH_COMMANDS.md` §8). This avoids the close/open window at the cost of
temporary double storage.

### 3. Rollback

The change is additive, so rollback is just reverting the `search.py` field
list (query-time only). The extra subfields can stay in the index harmlessly,
or be removed on the next recreate.

## Future work

- **Chinese morphology** — `analysis-smartcn` + `search_text.zh` if eval shows
  Chinese lagging.
- **Per-language boost tuning** — grow the multilingual eval set and tune the
  `.icu`/`.ja` boosts; add precision (not just recall) multilingual cases.
- **Korean** — `analysis-nori` + `.ko` if Korean is added to the UI languages.

## Related docs

- `OPENSEARCH_COMMANDS.md` — operator commands (`_analyze`, search, alias swap, reindex)
- `02_opensearch_mvp_search_engine_design.md` — original index/chunk design
- `appendix_opensearch_hybrid_search_guide.md` — hybrid (BM25 + vector + RRF) guide
- `SPOTLIGHT_QUALITY_ARCHITECTURE.md` — retrieval-quality / eval framework
