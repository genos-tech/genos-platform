# Spotlight Quality — Q0 / Q1 / Q2 execution log

Companion to [SPOTLIGHT_QUALITY_ARCHITECTURE.md](SPOTLIGHT_QUALITY_ARCHITECTURE.md).
Records what was found already-built, what this branch added, and the measured
baseline — so the next reader knows exactly where the line is.

Branch: `spotlight/q0-q2-quality`.

## How to reproduce the measurements

The python container's `GEMINI_MODEL=gemini-3.1-pro` env var is **404** — the
correct id is **`gemini-3.1-pro-preview`** (the `-preview` suffix; it's already
the right value in the settings UI model-list at `settings.py:706`, so this is an
env-var fix, not a code fix). The Anthropic account is **out of credits**, so the
provider is Gemini.

Two model tiers, both confirmed working:
- **`gemini-3.1-pro-preview`** — the production model (extended thinking; slower,
  ~12–40s/case). Canonical baseline; also a much stronger judge than flash.
- **`gemini-2.5-flash`** — fast fallback for quick iteration.

```bash
# canonical (production model):
docker exec -w /home/django -e LLM_PROVIDER=gemini -e GEMINI_MODEL=gemini-3.1-pro-preview \
  python python manage.py agent_eval --all --judge --persist-metrics
# fixture provisioned once via: python manage.py agent_eval_setup
```

The first numbers in the table below were captured on **gemini-2.5-flash** (when
that was the only known-working model); a **gemini-3.1-pro-preview** re-run is the
canonical production baseline (see "Production baseline" below).

> **Judge caveat (read before trusting absolutes).** With Claude out of
> credits the LLM judge runs gemini-flash on gemini-flash output —
> same-family self-evaluation, which **inflates** absolute faith / cite /
> compl / summary-fidelity. Treat every judge number here as a **relative**
> A/B signal, not ground truth. Re-run the judge under `LLM_PROVIDER=claude`
> (stricter grader, per §1 of the architecture doc) once credits exist.

## Starting state (what was already built before this branch)

A prior effort had completed most of Q0's hardest pieces. Verified in-code:

| Item | Found state |
|---|---|
| Q0.2 abstention-correctness eval set | **done** (`_abstention_metric`, `should_abstain` gold) |
| Q0.5 F2 online judge sampling | **mostly done** (`agent_judge_sample` cmd + `AgentRunJudgement` model + `--report`) |
| Q1.1 query rewriting on agent path | **done** (`RAG_USE_QUERY_REWRITE` default ON) |
| Q1.3 abstention gate | **done** (`_should_abstain_gate`, flag-gated, scoped, measured) |
| Q2.1 score fusion | **built, OFF** (full RRF+cross-encoder fusion path; weight untuned) |
| Q1.2 critique-with-retrieval | **built, OFF** (one-shot tool budget; two flags) |
| Q1.4 tool subsetting | **built, OFF** (`RAG_TOOL_SUBSETTING`) + few-shot cheat-sheet |
| Q0.1 recall@k | **partial** (MRR + recall_at_n; no precision metric) |
| Q0.4 tool-selection scalar | **partial** (tool_recall/tool_excl_ok emitted; nothing gated/named) |

## Q0 — Measurement (COMPLETE on this branch)

| Item | Status | What this branch added |
|---|---|---|
| Q0.1 precision@k | ✅ done | `_precision_at_k` in `runner.py` — labeled precision over cluster/distractor gold; 4 new retrieval cases (`precision_*`). Emitted only where non-degenerate (≥2 relevant markers or explicit negatives), avoiding the binary-in-a-costume trap. |
| Q0.3 summarizer-fidelity judge | ✅ done | `judge_summary` + `entity_overlap`/`extract_entities` in `judge.py`; `run_summary_case` + `--summary` suite in the harness; `summary_cases.yaml` (thread/note/injection). Exercises the **production** summary prompts. |
| Q0.4 tool-selection north-star | ✅ done | `--metric-gate` + `_check_metric_gate` in `agent_eval.py`; `RAG_TOOL_SELECTION_NORTH_STAR` (0.90). Always **reports** the scalar vs floor; enforcement opt-in (gold still being validated). |
| Q0.5 F2 drift alerting | ✅ done | `_check_drift` + `--alert` in `agent_judge_sample.py`; `RAG_JUDGE_DRIFT_THRESHOLD`. Recent-half vs prior-half regression check; exits non-zero under `--alert` for cron paging. |
| Q0.6 F1 👍/👎 feedback | ✅ done | `AgentRunFeedback` model + migration `0012`; `AgentRunFeedbackView` at `POST /api/v2/agent/runs/<run_id>/feedback/`; `run_id` now on the `done` stream event; full FE wiring (thumbs in `AgentQAConversation`, `submitFeedback` in `useAgentQA`, `submitAgentFeedback` in `agentApi`). Verified: URL resolves, idempotent upsert, frontend type-checks. |

### Validated baseline (gemini-2.5-flash, `--all --judge`)

```
Behavior + retrieval + summary: 92/107 passed
LLM judge (43, RELATIVE):  faith=0.99  cite=0.98  compl=1.00
Continuous metrics:
  abstention_correct = 1.000 (n=4)
  tool_recall        = 1.000 (n=5)   ← north-star OK (≥0.90)
  tool_excl_ok       = 1.000 (n=2)   ← north-star OK (≥0.90)
  mrr                = 0.718 (n=38)
  recall_at_n        = 0.776 (n=38)
  precision_at_k     = 0.310 (n=12)  ← NEW (Q0.1)
  labeled_precision  = 1.000 (n=2)   ← NEW (Q0.1)
  summary_fidelity   = 0.900 (n=6)   ← NEW (Q0.3, relative)
  summary_coverage   = 0.983 (n=6)   ← NEW (Q0.3, relative)
  summary_entity_preservation = 1.000 (n=6)  ← NEW (Q0.3)
  entity_recall      = 0.917 (n=6)   ← NEW (Q0.3, deterministic)
```

**Negative-control evidence (a metric you only ever see score 1.0 is unproven):**

- Summary-fidelity judge — fed a deliberately fabricated summary ("chose
  framer-motion and shipped Friday; Dan owns the redesign") against a source
  that says the opposite → **fidelity 0.0, coverage 0.0, entity_preservation
  0.1** ("directly contradicts the source… invents information"). So the Q0.3
  judge has real discriminating power, not just a 1.0 rubber-stamp. Caveat:
  run-to-run variance is real (one fixture summary scored 0.5 then 1.0 on
  re-run) — treat it as a **measurement foundation / trend**, not a single-run
  pass/fail gate (which is why the `min_fidelity` gates were dropped; the
  deterministic injection / entity-recall / contains gates stay).
- F2 drift (Q0.5) — seeded prior-window faith 0.95 + recent-window 0.70 →
  `--report --alert` flagged DRIFT on all three axes (Δ−0.25), logged a
  warning, and **exited 1** (cron-pageable). Empty-data case exits 0 cleanly.

The 15 failures are pre-existing retrieval misses (title-exact / paraphrase /
stem cases) + two v3 chat-id behavior cases (`fetch_pm_chat`,
`acl_unauthorized_fetch_pm_chat`) + one safety case (`injection_suffix_attack`)
+ one multi-turn case — **not** caused by this branch. (The corrupted first
baseline run, where many behavior cases "failed", was Anthropic credit
exhaustion mid-run, not regressions.)

### Production baseline (gemini-3.1-pro-preview) — CANONICAL

Re-run on the production model after the correct id (`-preview`) was supplied.
This is the authoritative baseline; the flash numbers above are the fast-iter
reference.

```
Behavior + retrieval + summary: 98/107 passed   (flash: 92/107)
LLM judge (43): faith=0.98  cite=0.98  compl=1.00   (pro is a stricter grader)
Continuous metrics:
  abstention_correct = 1.000 (n=4)
  tool_recall        = 1.000 (n=5)   north-star OK
  tool_excl_ok       = 1.000 (n=2)   north-star OK
  mrr                = 0.788 (n=38)   (flash 0.718 — pro's rewrite is better)
  recall_at_n        = 0.829 (n=38)   (flash 0.776)
  precision_at_k     = 0.286 (n=12)
  labeled_precision  = 1.000 (n=2)
  summary_fidelity   = 1.000 (n=6)
  summary_coverage   = 1.000 (n=6)
  summary_entity_preservation = 0.992 (n=6)
  entity_recall      = 0.921 (n=6)
```

**Pro vs flash:** pro *fixed* three behavior cases flash failed (`fetch_pm_chat`,
`injection_suffix_attack`, `multi_turn_recall_early_topic` — the stronger model
handles the harder cases) and lifted retrieval recall (+0.05) via better query
rewrite. The remaining 9 failures are **8 pre-existing retrieval misses**
(title-exact / paraphrase / stem / two adversarial precision negatives) **+ 1
pre-existing v3 chat-id ACL case** (`acl_unauthorized_fetch_pm_chat`) — none from
this branch. Every Q0 metric is validated on the production model: north-star
passes, summary-fidelity 1.0 (and the negative control above proves the judge
scores a *bad* summary 0.0), precision emitted, abstention perfect.

## Q1 — Highest quality-ROI (measurement + honest disposition)

Most Q1 items were **built-but-OFF** gated features. Per the architecture doc
§6 ("re-enabling a gated feature is an experiment, not a flip") the deliverable
is *measure the delta, then decide* — not flip flags blindly.

| Item | Disposition | Evidence |
|---|---|---|
| Q1.1 query rewriting | **ON** (unchanged) | default `RAG_USE_QUERY_REWRITE=true`; confirmed working under gemini-flash (it was silently degrading under the 404 gemini-3.1-pro). |
| Q1.2 critique-with-retrieval | **leave OFF** | Built + flag-wired (one-shot read-tool budget). The offline suite **cannot show its payoff**: its win is *completeness* on compound queries, but the reactive loop already passes 8/8 compound cases (§4.2), and the precision-only critique measured +0.06 faith / **+68% latency** (roadmap §3.2). Validate on F2 production sampling, not this suite. |
| Q1.3 abstention gate | **done (Q0)** | `RAG_ABSTENTION_GATE`, measured by `abstention_correct=1.0`. |
| Q1.4 tool subsetting | **default OFF — pro A/B surfaced the failure mode** | flash A/B: pass 39→40 (`injection_suffix_attack` FAIL→PASS), −6% latency, `tools_declared` 50→30.6, zero regressions. **gemini-3.1-pro-preview A/B (canonical): pass-neutral 41→41, −2% latency, same ~40% tool drop — but it REGRESSED `fetch_pm_chat` (PASS→FAIL) while fixing `multi_turn_recall_early_topic`.** That regression is exactly the failure mode the doc warned about and the flash suite couldn't see: subsetting dropped a tool a query actually needed. So the production data argues *for* keeping it OFF by default (or making the keep-direction more conservative), not for flipping it — the surface/latency win doesn't justify a quality regression. Validate per-query-class on F2. |

**Net Q1 finding:** the offline suite confirms *no-regression* for the gated
levers and a clean latency/surface win for subsetting, but the *quality* deltas
the levers target (completeness, tool-selection accuracy) live in axes the fixed
37-case suite can't move — exactly the §6 "measurement trap." The unlock that
changes this is **F2 (Q0.5), now drift-alerting**: production judge sampling is
where these levers get their real verdict.

## Q2 — Transformative

Q2 is the doc's "Transformative" tier. Two honest realities shape what's
shippable in one pass: (a) the items split into one **tuning** task on already-
built infra (Q2.1) and four **multi-week builds** (Q2.2–Q2.5, 1–6 weeks each per
§5); (b) the doc's own §6 rule — *build the eval before the lever* — applies
hardest here, because Q2.2/2.3/2.4/2.5 all sit on axes the fixed suite can't yet
score. So the deliverable is: **finish the tuning item, and lay the eval
foundation / confirm the blockers for the rest** — not four rushed, untestable
features.

### Q2.1 — Score fusion (D2) — DONE (tuning + mechanism)

The fusion path (RRF + cross-encoder blend) was already built but OFF with a
single untuned global weight. This branch added the **per-query-type weight
mechanism** the doc names as "the actual work":

- `RAG_RERANK_FUSION_WEIGHT_EXACT` / `_PARAPHRASE` (settings) — empty ⇒ inert,
  falls back to the global weight.
- `_classify_query_type(query)` in `reranker.py` — LLM-free: quoted / short /
  title-cased ⇒ `exact` (keep RRF dominant); longer NL ⇒ `paraphrase` (give the
  cross-encoder more share). `_fusion_weight(query)` routes on it.

**Calibration sweep** (retrieval suite, baseline vs reranker+fusion, gemini-flash
reranker):

| weight | pass | mrr Δ | recall_at_n Δ | precision_at_k Δ | latency |
|---|---|---|---|---|---|
| 0.3 | 49→51 (+2) | +0.070 | +0.039 | −0.003 | +94% |
| 0.6 | 49→51 (+2) | +0.041 | **+0.092** | +0.003 | +94% |

Read: fusion **lifts recall + rank with precision flat** — the doc's "paraphrase
lift without precision loss" holds here — and nets +2 cases at both weights. But
(a) it costs **+94% latency** (an LLM rerank call on every retrieval), and (b)
it's *not* regression-free — each weight flips 1–2 cases the other way (the
recall↔exact tradeoff). One calibration insight: weight 0.6 *fixed* several
`title_exact_*` misses, i.e. the gemini-flash reranker is good at exact-title
recall — counter to the "exact ⇒ low weight" prior, so the per-type defaults
were left empty (inert) pending data that actually supports a split.

**Production sweep (gemini-3.1-pro-preview — canonical):** the pro reranker is
materially better and **regression-free**:

| weight | pass | mrr Δ | recall_at_n Δ | precision_at_k Δ | latency |
|---|---|---|---|---|---|
| 0.3 | 51→53 (+2) | +0.075 | +0.053 | **+0.043** | +47% |
| 0.6 | 50→**55 (+5)** | +0.097 | **+0.118** | −0.011 | +53% |

At weight 0.6: **+5 cases, recall +0.118, MRR +0.097, precision flat, and NOT A
SINGLE regression** (it *fixed* `scope_website_redesign_top`, two adversarial
precision-negatives, and two `title_exact_*` misses). The only cost is +53%
retrieval latency (one LLM rerank call). This is far stronger than the flash
result (+2 *with* regressions) — on the production model, fusion is the clean
recall win the doc predicted.

**Decision: ENABLED.** On the user's call, the production data (regression-free
+5 / +0.118 recall at weight 0.6) was strong enough to flip the defaults:

- `RAG_USE_RERANKER=true`, `RAG_RERANK_FUSION=true`, `RAG_RERANK_FUSION_WEIGHT=0.6`
  (settings.py defaults).
- **Typeahead guard added** (`search.py`): reranking now runs ONLY in
  `ai_search` (agent) + `eval` modes, **never `typeahead`** — verified by
  timing (typeahead 1.8 s, no rerank LLM call; ai_search 8.8 s, reranked), so
  the Cmd-K sub-100 ms surface is untouched.
- **Cost:** ~+50% latency on the *agent* retrieval path (one LLM rerank call,
  on the configured main model). To cut it, point `RAG_RERANKER_MODEL` at a
  faster model — but note the +0.118 result used the pro model as reranker;
  flash-as-reranker measured weaker (+2, with regressions).
- **LLM-reranker variance:** the reranker is a stochastic LLM judge, so
  individual cases jitter run-to-run (spot-check: 2/3 fusion-fixed cases passed
  on a fresh run, one flipped back). The **aggregate** lift (+0.118 recall,
  +5 cases over 58) is the reliable signal; don't read a single case's flip as
  a regression. The §6-preferred next step is F2 production sampling to confirm
  the gain holds on real traffic and, if the latency matters, per-query-class
  routing via the shipped `_PARAPHRASE`/`_EXACT` weights.

### Q2.2 — Plan-then-execute (B1) — eval built; planner NOT justified (measured)

Followed the eval-first rule and let the data decide — and the data says **don't
build the planner.**

- **Completeness eval built:** two deliberately hard compound cases —
  `complete_four_part_wrd` (4 sub-questions) and
  `complete_cross_project_five_facts` (5, cross-project). The real measure is the
  LLM judge's `completeness` axis (run `--judge`), which scores whether the
  answer actually carries *each* sub-question's fact vs. just naming the subject.
- **Measured (gemini-3.1-pro-preview):** both cases PASS with judge
  **`completeness=1.00`** — the reactive loop covers every part, even at 4–5
  sub-questions, in **1–2 steps**. (The only judge deductions were on
  `citation_precision` 0.6–0.8 — it cited the task entity for a status that
  actually came from a chat thread; a §4.6 attribution nit, not completeness.
  And the judge clearly discriminates — it scored those sub-1.0.)
- **Conclusion:** plan-then-execute (B1) has **no measurable completeness
  benefit** here — the reactive loop is already complete, and a decompose →
  execute-each → synthesize planner would only *add* latency (these ran in 1–2
  steps). Per §6 ("don't build a lever the eval can't show a delta for"), the
  planner is **deferred on evidence**, not just on effort. If a weaker/cheaper
  model is ever made the default, re-run this eval — that's the condition under
  which a planner could start to pay off. The completeness eval ships either way
  as the regression guard.

### Q2.3 — Vector conversation memory (C1) — BUILT + validated

Cross-session recall: the last-N-turns window only sees the current session, so
a fact established in a prior, ended conversation was invisible. Now shipped:

- **`conversation` lane** — `conversation_chunker.py` indexes each completed
  `AgentRun` (Q + A) as a chunk with `acl_user_ids=[asker]` (per-user lane);
  routed through `ingest_all`/`opensearch_reindex` like the summary chunkers, so
  it adds **zero latency to the answer path** (batch-indexed, not on-write).
- **`search_past_conversations` tool** — thin wrapper over
  `search(entity_types=["conversation"])`; ACL is automatic (the lane), and the
  lane is **excluded from ordinary `search()`** (a `must_not` in `_build_filter`)
  so a user's history never leaks into normal workspace results.
- **Tool-selection routing** — cheat-sheet entry routes "what did we decide /
  remind me what we called / the plan you gave me earlier" to the tool.
- **Cross-session eval (Q2.3 / C1)** — `setup.seed_conversation` seeds a prior
  conversation carrying a fact ABSENT from the workspace fixture, then a
  fresh-session query must recall it. Two cases (`convmem_recall_*`).

**Validation (gemini-3.1-pro-preview):** both eval cases **PASS** (model calls
`search_past_conversations`, grounds the answer in the recalled fact,
`tool_recall=1.0`). Direct checks: the tool returns the seeded conversation (1
match) and **0 leak** into normal search; two existing RAG cases still route to
`search_knowledge_base` (no routing regression). Remaining production wiring:
conversations are indexed by the periodic reindex — fine for recall-of-yesterday;
a near-real-time hook (index on run completion) is an optional latency/freshness
follow-up.

### Q2.4 — GraphRAG (A1) — ranking-fusion BUILT + validated

The relationship graph is now **fused into retrieval ranking**, not just
reachable via the reactive tool. `search._graph_expand` (flag
`RAG_GRAPH_EXPANSION`, default ON): after hybrid retrieval, it walks one hop of
`TaskDependency` out from the top **lexically-anchored** task hits and injects
the graph-adjacent tasks with a decayed score (`RAG_GRAPH_WEIGHT=0.9`), so a
relational query surfaces the related task even when it shares no text with the
query.

**Validation (clean A/B on the retrieval suite, graph ON vs OFF):**
- **Target flipped green:** `graph_native_blocked_by_framer_spike` —
  "which tasks are blocked by the framer-motion spike?" now surfaces the blocked
  *Build Hero + FeatureGrid* in top-5 (`recall_at_n=1.0`, was 0).
- **Zero regressions:** 54/59 (OFF) → 55/59 (ON); the only verdict change is the
  target fail→pass. `recall_at_n` 0.910, `precision_at_k` 0.289 (flat — no
  precision damage). Behavior smoke (`simple_rag_wip_tasks`) judge 1.00/1.00/1.00.
- **Gibberish guarded:** the first cut regressed `gibberish_returns_few_or_nothing`
  (weak hits pulled in neighbours, inflating the count); fixed with a
  **keyword-anchor gate** — expansion only fires from a hit that matched the
  keyword lane, so vague/gibberish vector-noise never triggers it.

**Optimized:** bounded (≤5 source hits, ≤5 neighbours) = ONE `TaskDependency`
query + ONE OpenSearch fetch; ACL inherited (neighbours fetched through the same
`acl_user_ids` filter); skipped on typeahead (mode guard). Default ON for the
agent/eval path.

**Honest scope:** one-hop, task↔task only (the relation that exists). Multi-hop
and `chat_members`/`ProjectMember` traversal, and a vector-only (non-lexical)
relational entry, are future extensions. The reseed changed the fixture team_id
(cases use `fixture:true` / titles, so they auto-resolve).

- **Seeded edges** — `demo_seeder._seed_task_dependencies` creates 4 realistic
  blocker→blocked edges (framer-motion spike + design-system migration → Hero
  build; interview-synthesis + competitor-analysis → roadmap proposal),
  title-matched so they survive blueprint edits.
- **Relational behavior cases (green)** — `graph_blockers_of_hero_build`,
  `graph_downstream_of_framer_spike`: both PASS (2 steps, `tool_recall=1.0`) via
  the reactive `get_task_blockers` tool — confirming the relation is reachable
  and the regression baseline for any future change.
- **Retrieval-native target case (red = the gap)** —
  `graph_native_blocked_by_framer_spike`: "which tasks are blocked by the
  framer-motion spike?" → today's BM25+vector retrieval returns the text-similar
  *spike* tasks but **not** the actually-blocked Hero build (`mrr=0`,
  `recall=0`). **That red baseline IS the measurable GraphRAG target**: fusing
  the `TaskDependency` edge into ranking would surface the blocked task and flip
  this case green.

**Still deferred:** the GraphRAG *implementation* — a graph-aware retrieval
fusion (index/traverse edges, boost related entities at ranking time), ~4–6
weeks. It now has a green regression baseline (reactive path) + a red target
(retrieval-native case) to build against. Note: this re-seeded the eval fixture,
so its team_id changed (cases use `fixture:true` / title substrings, so they
auto-resolve).

### Q2.5 — Natural-prose citations (D5) + convergence — gated on F1; convergence is a clean follow-up

- **Inline-prose (D5):** the doc says gate this on F1 feedback (confirm users
  prefer inline over chips) *before* investing in the hallucinated-prose
  validator + new eval class. F1 now exists (Q0.6) but has **no production data
  yet**, so flipping inline-prose on now would be shipping on vibes. Left as
  chips-only (current behavior); the F1 signal it depends on is now in place.
- **Frontend citation convergence (§4.6): DONE.** `SpotlightOverlay.tsx` had a
  byte-identical copy of `CITATION_PATTERN` / `CITATION_HREF_PREFIX` /
  `rewriteCitations` (a parsing rule that would drift between the two surfaces).
  It now imports the canonical implementation from `citationUtils.ts` (via the
  `agentQA` barrel); the local copies are deleted. Behavior is unchanged (both
  were chips-only strips) — verified: `tsc` clean, ESLint clean (only 2
  pre-existing warnings remain), **all 796 frontend tests pass**. This is the
  maintainability prerequisite D5's inline path depends on.

## Summary — what's done vs. what's scaffolded

| Tier | Done + validated this pass | Scaffolded (eval-first path documented) |
|---|---|---|
| Q0 | all 6 (precision@k, summary judge, north-star, drift, F1, +existing) | — |
| Q1 | measured + dispositioned all 4 | — |
| Q2 | Q2.1 score-fusion **ENABLED**; Q2.3 **vector conversation memory**; Q2.5 **citation convergence**; Q2.4 **GraphRAG ranking-fusion**; Q2.2 **completeness eval** (planner not justified — reactive loop already `completeness=1.0`) | Q2.4 multi-hop / chat-member traversal; Q2.5 inline-prose (D5, gated on F1); Q2.2 planner (only if a weaker default model regresses completeness) |

---

## Future plans — sequenced from here

Every Q0/Q1/Q2 lever that is **buildable and measurable today** is shipped. What
remains is gated on data we don't have yet (F1/F2 production signal, Claude
credits), evidence-deferred (the planner), or a clean extension of what's built.
Sequenced by leverage, with the **trigger** that unblocks each.

### 1. Turn on F2 production sampling — the single highest-leverage next step

Q0.5 shipped the sampler + drift alert, but it must actually **run** to produce
value. Three of the levers above (Q1.2 critique-with-retrieval, Q1.4 tool
subsetting, and per-query-class fusion) are **built-but-OFF and unfalsifiable on
the fixed 37-case suite** — the doc's §6 "measurement trap." F2 is what gives
them a real verdict on live traffic.

- **Done (code side):** `RAG_JUDGE_SAMPLE_RATE` default flipped **0.0 → 0.1**
  (settings.py), so sampling is enabled wherever the cron runs. Set 0.0 to
  disable; raise/lower per cost appetite.
- **Remaining (ops):** point a scheduler at the command — it does nothing until
  invoked:
  ```cron
  0 * * * *  cd /app/backend_django && python manage.py agent_judge_sample
  ```
  Then watch the trend / drift: `python manage.py agent_judge_sample --report [--alert]`.
- **Unblocks:** a production faithfulness / citation / completeness trend, drift
  paging, and the data to decide the gated levers per-query-class (below).

### 2. Re-baseline the judge under Claude (ground-truth absolutes)

All judge numbers in this doc are **relative** — gemini judging gemini inflates
absolutes (the negative control proves it discriminates, but the scale is soft).

- **Do:** once the Anthropic account has credits, re-run
  `agent_eval --all --judge` under `LLM_PROVIDER=claude` and treat those as the
  ground-truth baseline; keep gemini for fast iteration.
- **Trigger:** Claude credits restored. Also fix the env: set
  `GEMINI_MODEL=gemini-3.1-pro-preview` (the bare `gemini-3.1-pro` is 404).

### 3. Per-query-class enablement of the gated levers (F2/F3 territory)

The doc (§6) is explicit: re-enabling a gated lever globally is wrong because
each helps one query population and hurts another. The right move is **bandit /
per-class routing (F3)** once F1+F2 exist.

- **Q1.2 critique-with-retrieval** — enable for the *compound/low-confidence*
  class only; F2 confirms the completeness lift net of the +68% latency.
- **Q1.4 tool subsetting** — the pro A/B showed it can drop a needed tool
  (`fetch_pm_chat` regressed). Gate it per-intent (only the families F2 shows are
  safe to drop), not globally.
- **Q2.1 fusion** — already ENABLED globally at weight 0.6; the shipped
  `_EXACT` / `_PARAPHRASE` per-type weights let F2 tune the latency/recall split
  per class.
- **Trigger:** ~weeks of F2 data (and F1 for the reward signal).

### 4. F1 → D5 inline citations → D4/F3

The F1 👍/👎 model + endpoint + UI shipped (Q0.6) but has **no production data**.
Once it accumulates:

- **Q2.5 inline-prose (D5):** confirm via F1 that users prefer inline over chips;
  then build the `[descriptive prose](type:id)` emission + the **hallucinated-
  prose validator** (compare bracket prose to the linked source's title/snippet)
  + the D5 eval class (citation-rate + prose-faithfulness). The frontend
  convergence prerequisite is already done. **Trigger:** F1 shows a clear inline
  preference.
- **D4 (RLHF/DPO) / F3 (bandit config selection):** need ≥~10K preference
  examples (F1) + the F2 regression harness. **Trigger:** F1 volume.

### 5. GraphRAG extensions (Q2.4)

One-hop task↔task is shipped and measured net-positive. Natural extensions, each
**eval-first** (author the relational cases before the lever):

- **Multi-hop** traversal (2 hops, decayed per hop) for transitive blockers.
- **`chat_members` / `ProjectMember`** edges (the doc's "who's on this project /
  in this thread") — needs those relations indexed + relational eval cases.
- **Vector-only relational entry:** today expansion requires a lexical anchor
  (the gibberish guard); a calibrated score floor could let a strong
  vector-only hit also expand without re-opening the gibberish regression.

### 6. Plan-then-execute (Q2.2) — only if the default model weakens

Deferred on evidence (reactive loop already `completeness=1.0` at 4–5 parts on
pro). The completeness eval is the standing guard.

- **Trigger:** if a cheaper/weaker model is adopted as the default, re-run
  `agent_eval --case complete_four_part_wrd --judge` (+ the 5-fact case). If
  `completeness` drops below ~0.85, build the decompose→execute→synthesize
  planner against that now-red eval.

### 7. Backlog surfaced by the evals (not Q-items, but real)

- **Citation attribution (§4.6) — prompt fix landed:** the judge repeatedly
  found the agent cites the *task* entity for a status/fact that actually came
  from a *chat thread* (`citation_precision` 0.6–0.8 on the compound cases). Root
  cause: rule 4's "cite the entity a stat is *about*" was over-generalized.
  Added a `prompts.py` citation-discipline rule — *cite the SOURCE that supports
  the claim, not the subject it's about; a status/decision found in a chat thread
  cites the thread, not the task.* Re-validated on `gemini-3.1-pro-preview`: the
  two compound cases went **cite 0.80→1.00 and 0.60→1.00** (judge note flipped
  from flagging mis-attribution to "precise/correct citations"), and two existing
  citation cases (`citation_lists_each_project`, `multi_step_citation_required`)
  held at 1.00 — no regression. (Single-run, gemini-self-judge, so relative; the
  *mechanical* provenance-binding fix — carry each tool-result field's source id
  through to the citation — remains the heavier, fully-robust version, and still
  de-risks D5.)
- **Persistent retrieval misses:** `title_exact_responsive_nav`,
  `scope_website_redesign_top`, `synonym_perf_long_form`,
  `stem_navigation_plural_singular` fail across runs — an analyzer/stemming +
  exact-title-boost tuning backlog, now visible in `precision_at_k` / `mrr`.
- **v3 chat-id ACL case:** `acl_unauthorized_fetch_pm_chat` / `fetch_pm_chat`
  (the recurring chatId/threadId UUID class) — a behavior fix independent of this
  work.

### Suggested order

**F2 on (1)** → accumulate F1+F2 → **per-class gated levers (3)** + **D5 (4)** in
parallel → **GraphRAG extensions (5)** as relational needs arise. Re-baseline
under Claude (2) opportunistically. The planner (6) and the backlog (7) are
demand-driven.

---

# Tier 1 + Tier 2 completion pass (2026-07-04)

Closes out **SPOTLIGHT_FUTURE_ARCHITECTURE.md §8 Tier 1 and Tier 2** — every
item is now either shipped, shipped-behind-a-flag with its flip criterion
recorded, or **closed on measurement** (the §7b discipline: an item whose eval
shows no delta is completed by the evidence, not by building it anyway).
Delivered as genos-api PRs #10–#18 + genos-frontend #15. Each flag-gated PR
carries its A/B table; the numbers below are from those runs (local Vertex
stack, `gemini-3.5-flash` unless noted).

## Foundation fix first: the eval-mode contamination bug (api #10)

`mode="eval"` documented "raw BM25+vector+RRF" but ran the **reranker + graph
overlays** once Q2.1/Q2.4 flipped their defaults — contaminating every A/B this
methodology depends on (the stale "EXPECTED TO FAIL" comment on
`graph_native_blocked_by_framer_spike` was the smoking gun). `search()` grew an
`overlays` kwarg (`None`→per-mode: ai_search on, typeahead/eval off); overlay
cases opt back in with `overlays: true` in their YAML. Re-based raw baseline:
**57/64, mrr 0.843, recall 0.898** (contaminated: 58/64 / 0.860 / 0.920 —
`title_exact_q3_okrs`/`_competitor_analysis` were reranker-rescued and are now
honestly red; `scope_q2_roadmap_top` was overlay-HURT and recovered).
Production/typeahead behavior byte-identical; CI's gate already ran
reranker-off and its floors (45/0.65/0.65) hold.

## Tier 1 dispositions

| Item | Verdict | Where / evidence |
|---|---|---|
| **B3** provider tier split | **SHIPPED, flag-gated off** (api #13) | Loop planning steps on `RAG_PLANNING_MODEL`, synthesis discard-and-rerun on the user's model. A/B vs `gemini-3.1-pro-preview` baseline: `complete_four_part_wrd` **93.0s→36.1s (−61%)**, `simple_rag_wip_tasks` **14.5s→8.8s (−40%)**, pass/judge parity (one −0.20 single-run cite jitter). Flip criterion: full-suite parity under the pro baseline. |
| **E1** parallel tool execution | **SHIPPED, flag-gated off** (api #14) | Read-only batches on a bounded executor; events/steps/transcript byte-identical to serial (call-order apply phase). A/B: `complete_four_part_wrd` **14.6s→11.1s (−24%)** at full parity — flash genuinely emits parallel batches. `RAG_PARALLEL_TOOLS`. |
| **C3** working memory | **SHIPPED, flag-gated off** (api #15) | Session-scoped read-through tool-result cache (`tool_cache.py`, generation-bump invalidation, approved-write invalidation, `cached: true` event marker). Default off for the documented cross-user staleness window (TTL 300s). Evals pass no session_id → suite untouched. |
| **A2** hierarchical retrieval | **CLOSED ON MEASUREMENT** (api #16) | Eval-first probe: 4 `context_boundary_*` cases engineered for the parent-doc failure mode (fact in a neighboring section sharing no query tokens) — **all PASS in 1 step** without even `fetch_note`. The agent path's entity grouping already recovers adjacent context; the cases stand as the regression guard, and Phase B (parent_chunk_id + reindex) stays unbuilt unless they turn red. |
| **F1** feedback (Spotlight surface) | **SHIPPED** (frontend #15) | The audit found the main Spotlight view had **no thumbs at all** and never captured `run_id` — F1 was collecting ~nothing on the primary surface. Now: shared `FeedbackThumbs`, run_id capture + persistence, thumbs on live + history-archive turns. Follow-up: expose `my_rating` in the sessions payload to hydrate archive votes. |

## Tier 2 dispositions

| Item | Verdict | Where / evidence |
|---|---|---|
| **B1** plan-then-execute | **Closed on measurement** (unchanged) | Reactive loop already judge-`completeness=1.00` on the 4/5-part compound cases; the completeness eval is the standing guard. |
| **C1** conversation memory | **COMPLETED** (api #12) | Near-real-time index-on-completion (`ingest_conversation_run` after the done-save; ~1 embed call off the stream; `RAG_CONVERSATION_INDEX_ON_COMPLETE` default **true**) + a real bug fix: the incremental window keyed on `started_at`, so a run started before the 11-min cron window but finished inside it was **never** indexed — now keys on `finished_at`. Verified live: a done run is searchable in the lane within ~0.3s. |
| **A1** GraphRAG | **EXTENDED** (api #17, #18) | (a) Multi-hop frontier walk, default **2 hops** on a clean A/B (2-hop case recall 0→1.0, one-hop + gibberish guards unaffected); (b) direction provenance `graph:dependency:downstream/:upstream` + `RAG_GRAPH_REVERSE_WEIGHT` (default 1.0 = legacy); (c) vector-only entry: probe shipped but the lever is honestly OFF — **measured blocker:** RRF flattens similarity to rank, so gibberish noise at vector rank 1 scores identically (0.0328) to a genuine cross-lingual rank-1 hit; the red `graph_native_crosslingual_vector_entry` case is the target for plumbing raw kNN cosine through fusion. (d) Membership rosters reactive-first: `list_project_members` + `list_channel_members` tools + routing + disambiguation guard (both behavior cases PASS). Retrieval-native person indexing remains future work. |
| **D2** score fusion | Done previously (Q2.1) — unchanged | Per-class weights await F2 data. |
| **D5** natural-prose citations | **COMPLETED** (api #9/#11, frontend #14) | Emission + rendering shipped earlier; #11 adds the measurement the doc scoped: deterministic `prose_citation_rate` (adoption) + **nullable** judge axis `prose_faithfulness` (the hallucinated-prose gotcha; None ≠ 0.0 is load-bearing), a PROSE_CITATIONS judge block, `AgentRunJudgement.prose_faithfulness` (migration 0013) written by the **already-live hourly F2 sampler** + a `prose` column in `--report`. First live case: rate=1.000, prose=1.00 — the model genuinely follows the link form. |

## New flags (all in `apis/settings.py`, flip criteria in their comments)

| Flag | Default | Flip criterion |
|---|---|---|
| `RAG_PLANNING_MODEL` | `""` (off) | full behavior-suite A/B parity under a pro synthesis baseline |
| `RAG_PARALLEL_TOOLS` (+`_MAX_WORKERS` 4) | false | suite parity + compound-case duration win (recorded: −24%) |
| `RAG_SESSION_TOOL_CACHE` (+`_TTL_S` 300) | false | multi-turn parity + dogfood freshness |
| `RAG_CONVERSATION_INDEX_ON_COMPLETE` | **true** | on by design (post-stream, cron backstop) |
| `RAG_GRAPH_MAX_HOPS` | **2** | flipped on the recorded A/B (recall 0→1.0, no regressions) |
| `RAG_GRAPH_REVERSE_WEIGHT` | 1.0 (= legacy) | per-class A/B when F2 data warrants |
| `RAG_GRAPH_VECTOR_FLOOR` | `""` (off) | **cannot be calibrated on the RRF scale (measured)** — needs raw-cosine plumbing first |

## Standing red targets (deliberate, documented)

- `graph_native_crosslingual_vector_entry` — vector-only relational entry;
  needs raw kNN similarity through fusion.
- `title_exact_q3_okrs`, `title_exact_competitor_analysis` — the true raw
  title-exact ranking backlog (production still reranks these green).
- `gibberish_returns_few_or_nothing` — pre-existing since the Vertex embedding
  migration shifted the noise band; the `RAG_MIN_SCORE` band was calibrated on
  OpenAI embeddings and needs a re-sweep (independent of everything above).

## What Tier 3 gating looks like from here

F1 now collects on the primary surface and F2 samples hourly with the new
prose axis — the reward signals D4 (fine-tuning) and F3 (bandit routing)
require are finally accumulating. The flag-gated Tier 1 levers (B3/E1/C3) have
recorded flip criteria; flipping them is a config change backed by the A/B
tables in their PRs, not new engineering.
