# Spotlight (Genos AI) — Quality-First Architectural Directions

A companion to the existing architecture docs that re-indexes the forward-looking work **by the quality axis it moves**, not by technique family or by impact-vs-effort. Where [SPOTLIGHT_FUTURE_ARCHITECTURE.md](SPOTLIGHT_FUTURE_ARCHITECTURE.md) sorts patterns into A1–F3 and sequences them for latency/cost ROI, this doc asks a single question of every change: **does it make the answer more correct, better grounded, more complete, better cited — and can we prove it?**

This complements, and does not replace, the other three:

- [SPOTLIGHT_ARCHITECTURE.md](SPOTLIGHT_ARCHITECTURE.md) — what we have today (current state).
- [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md) — concrete tuning tasks **with measured deltas**. This doc treats those measurements as ground truth.
- [SPOTLIGHT_FUTURE_ARCHITECTURE.md](SPOTLIGHT_FUTURE_ARCHITECTURE.md) — the pattern catalog (A1–F3) and impact-vs-effort sequencing. This doc re-uses those codes (§8) rather than redefining them.

> **The honest thesis up front** (§6 expands it): our offline judge scores **three** quality axes. This doc names **ten**. So *half the quality claims you could make about Spotlight are currently unfalsifiable* — there is no scorer that would catch the regression. The single highest-leverage quality investment is therefore not a model or a retriever; it's the **measurement** that turns "felt better" into "shipped delta = +X". Read §6 before treating any §4 lever as a recommendation.

---

## 1. Purpose & what "quality" means here

"Quality" is slippery, so we pin it to something operational: **quality = the axes our eval tooling can (or could) score.** Today that tooling is:

- [judge.py](../backend_django/origin/search_engine/agent/evals/judge.py) — an LLM-as-judge that scores **faithfulness, citation precision, completeness** (0.0–1.0 each), offline, over the behavior-case suite.
- [runner.py](../backend_django/origin/search_engine/agent/evals/runner.py) — assertion substrate: `must_contain_in_top_n` (binary retrieval recall), `tools_used_contains` / `tools_used_excludes` (binary tool-selection), `injection_*` cases (safety).

What that tooling **cannot** score today: continuous retrieval recall@5, retrieval precision (chip-row noise), tool-selection accuracy as a scalar, abstention/correctness-under-uncertainty, conversational coherence across turns, and summarizer fidelity. Those gaps are not an aside — they define the work (§5, Q0).

This doc is a **re-index, not a rewrite.** Every pattern from the catalog still lives in [SPOTLIGHT_FUTURE_ARCHITECTURE.md](SPOTLIGHT_FUTURE_ARCHITECTURE.md); here each gets a *canonical home* under the one quality axis it most moves, plus an honest "can we measure this yet?" verdict.

---

## 2. The quality model (the spine)

### 2.1 The axes

Ten axes, grouped. The split that matters most: **recall and precision pull in opposite directions** (cast a wider net → more noise), so they are separate axes, not one "retrieval" bucket. And **ACL/safety is a different severity class** — a recall miss is annoying, an ACL leak is a breach — so it stands apart from quality proper.

**Primary (answer-shaping):**

| Axis | Plain-English question | Failure it catches |
|---|---|---|
| **Faithfulness / groundedness** | Is every claim backed by a source or tool result? | Hallucination |
| **Citation precision** | Does each `[type:id]` actually support its sentence? | Mis-attribution |
| **Completeness** | Did the answer cover what the sources contain? | Partial / lazy answers |
| **Retrieval recall** | Did we *surface* the right entities at all? | "It didn't find the doc" |
| **Retrieval precision** | Is the surfaced set free of noise? | Junk chips, distracted synthesis |
| **Tool-selection accuracy** | Did the model call the *right* tool? | Right-shaped answer over wrong data |
| **Correctness-with-abstention** | Does it say "I don't know" when it should? | Confident wrong answers |
| **Conversational coherence** | Does multi-turn memory stay faithful? | Context-rot, dropped referents |
| **Summarizer fidelity** | Is the thread/note summary true to the source? | Bad seed → every follow-up degraded |

**Safety (different severity class):**

| Axis | Question | Failure |
|---|---|---|
| **ACL / safety-correctness** | Could the answer leak data the user can't see, or be hijacked? | Authorization breach, prompt injection |

**Secondary (perceived, cross-referenced not owned here):**

| Axis | Question | Owned by |
|---|---|---|
| **Perceived quality / latency** | Does the answer arrive before the user gives up? | [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md) §4.4, FUTURE §6 |

### 2.2 Master mapping table

Every lever in §4, the axis it primarily moves, the expected direction, how you'd measure it, and — the honest column — **whether we can measure it today.** "Yes" must point at an existing scorer; "Partial" means a binary/assertion substrate exists but no continuous metric; "No" means no scorer exists and one is a Q0 prerequisite (§5).

| Lever (§4 home) | Axis(es) moved | Expected direction | How to measure | Measurable today? |
|---|---|---|---|---|
| Abstention gate (4.1) | Faithfulness, correctness | ↑ faith, ↓ confident-wrong | Abstention-correctness eval set | **No** |
| Online faithfulness **gate** (4.1) | Faithfulness | ↑ faith (per-turn) | judge faith pre-emit | **Yes** (judge, online) |
| Online faithfulness **monitor** (4.1 / F2) | Faithfulness | observe drift | sampled judge, async | **Yes** (judge, sampled) |
| Critique-with-retrieval (4.1, 4.2) | Faithfulness, completeness | ↑ both | judge faith + compl | **Yes** for faith/compl; recall gain **No** |
| Constrained citation emission (4.1) | Citation precision, faithfulness | ↑ cite precision | judge citation_precision | **Yes** (judge) |
| Tool-result provenance binding (4.1) | Faithfulness, citation precision | ↑ both | judge + provenance audit | **Partial** |
| Plan-then-execute (4.2) | Completeness | ↑ compl on compound | judge compl on compound subset | **Yes** (judge) |
| Adaptive / multi-query retrieval (4.2, 4.3) | Completeness, recall | ↑ recall | recall@k | **Partial** (binary only) |
| Parent-document retrieval (4.3) | Recall, completeness | ↑ recall w/o noise | recall@k + judge compl | **Partial** |
| Per-entity-type indexes (4.3) | Recall | ↑ cross-type recall | recall@k by type | **Partial** |
| GraphRAG (resharpened) (4.3) | Recall (relational) | ↑ on relationship queries | relational eval cases | **No** (cases don't exist) |
| Query-intent routing (4.3, 4.5) | Recall, tool-selection | ↑ both | recall@k + tool-acc | **Partial** |
| Query rewriting **(enable)** (4.3) | Recall | ↑ recall | behavior pass rate | **Yes** — measured +2/0-reg |
| MMR / diversification (4.4) | Precision | ↓ near-dup noise | precision@k, chip-quality | **No** (no precision metric) |
| Adaptive thresholding (4.4) | Precision | ↓ cliff-cut noise | precision@k | **Partial** (shipped, 2.3) |
| Score fusion (4.4) | Precision, recall | ↑ paraphrase w/o exact-loss | behavior pass rate by query type | **Yes** — only net-positive path |
| Reranker-as-trimmer (4.4) | Precision | situational | behavior pass rate | **Yes** (but rerank-alone = net-zero) |
| Few-shot tool prompts (4.5) | Tool-selection | ↑ accuracy | tools_used_* assertions | **Partial** |
| Per-context tool subsetting (4.5) | Tool-selection | ↑ accuracy | tools_used_* assertions | **Partial** |
| Tool composition (4.5 / B5) | Tool-selection, latency | ↓ round-trips | step count, tool-acc | **Partial** |
| Natural-prose inline citations (4.6) | Citation precision (readability) | ↑ usable attribution | new citation-rate + faith-of-prose eval | **No** (new eval class) |
| Frontend citation convergence (4.6) | Citation precision (consistency) | ↓ divergence bugs | n/a (maintainability) | n/a |
| Vector memory of past convos (4.7) | Conversational coherence | ↑ cross-session recall | multi-turn eval set | **No** |
| Working-memory cache (4.7) | Conversational coherence | ↓ re-fetch drift | multi-turn eval set | **No** |
| Episodic/semantic split (4.7) | Conversational coherence | ↑ fact reliability | multi-turn eval set | **No** |
| Extractive→abstractive summary (4.8) | Summarizer fidelity | ↑ fidelity | summary-fidelity judge | **No** |
| Entity-preservation check (4.8) | Summarizer fidelity | ↑ entity recall | entity-overlap metric | **Partial** (entities preserved in code) |
| Structured summaries (4.8) | Summarizer fidelity, completeness | ↑ downstream Q&A | summary-fidelity judge | **No** |
| Four-layer ACL audit (4.9) | ACL/safety | hold the line | acl_* eval cases | **Partial** (case-level) |
| Prompt-injection resistance (4.9) | ACL/safety | ↓ hijack | injection_* eval cases | **Partial** (case-level) |
| Provider tier split / parallel tools / streaming (4.10) | Perceived/latency | ↓ TTFT | ttft_ms | **Yes** (instrumented) |

### 2.3 Where each axis is enforced & measured along the pipeline

```
                                        ┌──────────────────── ACL / safety (4.9) ────────────────────┐
                                        │  enforced at EVERY box: index filter · tool guard ·         │
                                        │  citation-click · per-edge redaction (redacted_count)       │
                                        └─────────────────────────────────────────────────────────────┘

 user query
    │
    ▼
 ┌─────────────────────┐   recall (4.3)        ┌──────────────────────┐  tool-selection (4.5)
 │ query understanding │   query rewrite,      │  agent loop          │  few-shot, subsetting,
 │  / intent routing   │──▶ multi-query,       │  (MAX_STEPS=5)       │  composition
 │      (4.3, 4.5)     │   intent classify     │  reactive tool calls │
 └─────────────────────┘                       └───────────┬──────────┘
    │                                                       │
    ▼                                                       ▼
 ┌─────────────────────┐  precision (4.4)       ┌──────────────────────┐  faithfulness (4.1)
 │ hybrid retrieval    │  thresholding, MMR,    │  synthesis           │  abstention gate,
 │ BM25 + kNN + RRF    │──▶ score fusion,       │  (final answer)      │  faithfulness gate,
 │  → group by entity  │   rerank-as-trimmer    │                      │  critique-with-retrieval
 └─────────────────────┘                        └───────────┬──────────┘  completeness (4.2)
                                                             │
                          summarizer (4.8) seeds ───────────┤
                          the system prompt for              ▼
                          thread/note follow-up Q&A   ┌──────────────────────┐  citation quality (4.6)
                                                       │ citation resolve +   │  natural-prose inline,
                          conversational (4.7)         │ render (chips today) │  hallucinated-prose
                          memory feeds the loop ───────│                      │  validator
                                                       └──────────────────────┘

 measured offline by judge.py (faithfulness · citation_precision · completeness)
 + runner.py assertions (recall: must_contain_in_top_n · tool: tools_used_* · safety: injection_*/acl_*)
```

---

## 3. Corrected snapshot of what exists today

The catalog doc was written against an earlier state of the code, and the architecture doc has **drifted from the implementation in three independent places.** A quality doc that builds arguments on stale premises is itself unfaithful, so we restate the facts here, each quoted to file:line. (Verify these before trusting them — see §"Verification" in the plan; re-checked against code at authoring time.)

**The three doc-drifts:**

1. **Tool count: 50, not "~25".** `backend_django/origin/search_engine/agent/tools/` holds 52 `.py` files; minus `__init__.py` and `base.py` that is **50 tool modules**, and `grep` finds **50 distinct registered `name=` strings**. The catalog's repeated "~25 tools" is roughly half the real number. **This changes a conclusion, not just a stat:** the catalog's B2 argues multi-agent "rarely pays off below ~50 tools" — we are now *at* that line, and the prompt-bloat / tool-selection-error case is materially stronger (§4.5). Caveat: `_build_tool_declarations(disabled_tools)` subsets per context (thread/note Q&A disable most tools), so per-call the declared count is "50 minus disabled"; the default open-ended ask path declares all 50.

2. **`AGENT_MAX_STEPS` defaults to 5**, at [controller.py:1117](../backend_django/origin/search_engine/agent/controller.py) — `int(settings.SEARCH_ENGINE.get("AGENT_MAX_STEPS", 5))` — while [SPOTLIGHT_ARCHITECTURE.md](SPOTLIGHT_ARCHITECTURE.md) §5 states 8. (Env override possible; the *default* is 5.)

3. **Citations are chips-only**, but [SPOTLIGHT_ARCHITECTURE.md](SPOTLIGHT_ARCHITECTURE.md) §4 still describes the removed inline-title link form. [citationUtils.ts:85](../frontend/weikiy/src/features/agentQA/citationUtils.ts) — `rewriteCitations` does `answer.replace(_CITATION_STRIP_PATTERN, "")`, stripping **every** `[type:id]` token; the comment (lines 59–73) records that inline-title rendering was tried and removed as unreadable, so "every source the model cited surfaces in the `SourceChips` row below the answer instead, which is now the single discovery surface."

**Other load-bearing facts (not drift, but premises the catalog understates):**

4. **The relationship graph is already partly navigable.** `get_task_blockers` ([tools/get_task_blockers.py](../backend_django/origin/search_engine/agent/tools/get_task_blockers.py)) walks `TaskDependency` in both directions (`blocking` / `blocked_by`), tenant-guards on `team_id`, and applies **per-edge `ProjectMembers` ACL with a `redacted_count`** so the model knows how many edges were hidden. So the catalog's pain "structured relationships flattened to text / graph unused at retrieval time" is **overstated**. The honest, still-strong version: the graph is reachable *only via a reactive explicit tool call the model must choose to make*, is *never fused into retrieval ranking*, and exists *only for the blockers relation* — `chat_members` and `ProjectMember` membership are not traversable. That sharper framing is what motivates GraphRAG (§4.3), and it's more credible than "unused."

5. **Self-critique is built but gated off and cannot re-retrieve.** `RAG_AGENT_SELF_CRITIQUE` gates `_drive_loop_with_critique` (controller.py ~1431); it buffers the loop's events and runs **one** critique LLM call that can only **swap the answer text** — it has **no tool budget**. Measured: faith **+0.06**, latency **+68%** (roadmap §3.2). Consequence: it tightens *precision* but is structurally incapable of fixing *completeness/recall* gaps. This is the seed for "critique-with-retrieval" (§4.1).

6. **Query rewriting and the reranker are built but gated off.** The reranker (LLM-judge + Cohere) uses per-call `model_override` via `RAG_RERANKER_MODEL` — which **proves the provider-tier-split scaffolding (B3) already exists**. Query rewriting measured **+2 net pass, zero regressions** on the agent path (roadmap §1.1) → enabling it is the cheapest recall win on the board (§4.3).

7. **The judge scores exactly three axes**, offline. [judge.py](../backend_django/origin/search_engine/agent/evals/judge.py) lines 104–106 and the clamp loop at line 157 score `faithfulness`, `citation_precision`, `completeness` only. No scorer exists for recall, abstention, coherence, summarizer fidelity, or tool-selection.

8. **Recall and tool-selection have a binary substrate but no continuous metric.** `runner.py` has `must_contain_in_top_n` (recall pass/fail) and `tools_used_contains`/`_excludes` (tool pass/fail). Neither yields a continuous score you can trend.

9. **👍/👎 feedback is genuinely absent** — no model, no endpoint, no UI (frontend "feedback" matches are unrelated UI-responsiveness comments). This is a hard gate on F1 and everything that needs a reward signal (D4, F3).

10. **Abstention already exists as instruction, not as mechanism.** [prompts.py:151](../backend_django/origin/search_engine/agent/prompts.py) rule 6 — "If sources don't contain the answer, say so plainly. Never invent." — and prompts.py:127 ("returned no matches, say so plainly — do NOT invent a citation"). So abstention is a **harden-and-measure** lever, not a from-zero build: what's missing is a *programmatic* retrieval-confidence gate and a *measured* abstention axis (§4.1).

11. **The summarizer seeds the agent.** The thread/note summary endpoints are separate from the agent loop, fingerprint-cached, and entity-preserving — and the resulting summary is appended to `AGENT_SYSTEM_PROMPT` (as `system_extra`) when the user asks a follow-up in the Ask-about-thread / Ask-about-note modals ([threadAsk.ts](../frontend/weikiy/src/i18n/locales/en/threadAsk.ts), [noteAsk.ts](../frontend/weikiy/src/i18n/locales/en/noteAsk.ts), [agentApi.ts](../frontend/weikiy/src/services/agentApi.ts)). So **summary quality propagates into every downstream answer** — which is why §4.8 promotes it to a first-class axis.

---

## 4. Quality levers, by dimension

Each lever has one **canonical home** (the axis it most moves) and is explained once. Cross-axis effects are carried by the §2 table and the §8 index — not re-explained. Per-entry template: **What · Axes moved · Direction · How to measure (+ measurable today?) · Effort · Reversibility.**

### 4.1 Faithfulness / anti-hallucination

The highest-stakes axis: a confident wrong answer is worse than no answer. Current baseline is good (faith ≈ 0.91, roadmap §3.1) — the work is closing the long tail.

**Abstention gate (harden + measure).**
- *What:* a programmatic "insufficient evidence" path. When hybrid retrieval returns nothing above the relevance floor (the `min_score` machinery already exists in retrieval), short-circuit to an honest "I couldn't find this in your workspace" instead of letting the model synthesize from weak context. Builds on the *instruction* already in prompts.py rule 6 (§3.10).
- *Axes:* faithfulness, correctness-with-abstention.
- *Direction:* ↑ faithfulness on out-of-corpus queries; ↓ confident-wrong.
- *Measure:* an abstention-correctness eval set (queries with known no-answer + queries that *do* have an answer, scoring both false-abstentions and false-answers). **Not measurable today** — the scorer is a Q0 build.
- *Effort:* low-medium (threshold + prompt-path; the metric is the larger half).
- *Reversibility:* flag-gated; trivially revertible.

**Online faithfulness gate.**
- *What:* run `judge.py`'s faithfulness check (or a lighter grounded-claim check) on the draft answer **before emit**; regenerate or annotate when below threshold. Distinct from the *monitor* below — the gate runs on **every** turn and taxes latency exactly like self-critique does.
- *Axes:* faithfulness.
- *Direction:* ↑ faithfulness; ↓ TTFT (the cost).
- *Measure:* judge faithfulness, online. **Measurable today** (the judge exists) — though using it inline is new.
- *Effort:* medium; *Reversibility:* flag-gated.

**Online faithfulness monitor (≈ F2).**
- *What:* sample N% of production turns, score async with the judge, alert on regression. Cheap, no per-turn tax — this is the *observability* twin of the gate, not a substitute.
- *Axes:* faithfulness (+ all three judge axes for free).
- *Measure:* sampled judge → dashboard. **Measurable today.**
- *Effort:* 2–3 weeks; *Reversibility:* additive, no user-facing change.

**Critique-with-retrieval (the sharpened B4).**
- *What:* give the existing `_drive_loop_with_critique` wrapper a **one-shot tool budget**. Today's critique can only rewrite text (§3.5); letting it fire one more `search_knowledge_base` / structured tool when it detects a gap converts a measured *precision* win into a *completeness/recall* lever. Cap at one extra retrieval round to bound the latency tax.
- *Axes:* faithfulness **and** completeness (its dominant new contribution; cross-listed in 4.2).
- *Direction:* ↑ faith, ↑ compl on hard queries.
- *Measure:* judge faith + compl on the compound/structured subset. Faith/compl deltas **measurable today**; the *recall* it recovers is **not** (no continuous recall metric).
- *Effort:* medium (extends shipped code); *Reversibility:* flag-gated (same flag family as Phase 3.2).

**Chain-of-Verification (D1).** A lighter sibling of critique-with-retrieval: draft → generate verification questions about the draft's claims → answer them independently → revise on inconsistency. Targets factual accuracy specifically, cheaper than full Reflexion. *Axes:* faithfulness. *Measure:* judge `faithfulness` — **measurable today.** *Effort:* ~1 week (same wrapper family as Phase 3.2). Prefer this over critique-with-retrieval only when the failure mode is *unsupported claims*, not *missing* ones.

**Constrained citation emission (D3).**
- *What:* provider structured-output to mechanically require a citation token after factual sentences, instead of the ~85%-reliable prompt rule.
- *Axes:* citation precision, faithfulness.
- *Measure:* judge `citation_precision`. **Measurable today.**
- *Effort:* 1–2 weeks per provider; *Reversibility:* per-provider codepath, gated.

**Tool-result provenance binding (new).**
- *What:* bind each emitted claim to the *specific* tool result / source id that produced it (carry provenance through the loop), so faithfulness becomes mechanically auditable rather than judged after the fact. A foundation for both the gate and constrained citation.
- *Axes:* faithfulness, citation precision.
- *Measure:* judge + a provenance-coverage audit. **Partial** (judge yes; provenance audit is new).
- *Effort:* medium-high (touches the loop's bookkeeping); *Reversibility:* internal, additive.

### 4.2 Completeness

**The axis no shipped feature addresses.** Self-critique can't fix it (no re-retrieval), and retrieval tuning only changes *what's available*, not whether the answer *used* it. This is the biggest open quality gap.

**Critique-with-retrieval** — see §4.1; completeness is its dominant payoff.

**Plan-then-execute (B1).**
- *What:* a planner decomposes compound queries into a sub-query DAG; the executor ensures *every* sub-question is answered before synthesis. The completeness benefit (nothing dropped) matters more here than the latency benefit the catalog emphasizes.
- *Axes:* completeness (+ latency on compound).
- *Measure:* judge `completeness` on the compound subset. **Measurable today.** (Caveat: roadmap §3.3 found the reactive loop *already* passes 8/8 compound cases — so build the eval that would distinguish "passes" from "complete" first.)
- *Effort:* 3–4 weeks; *Reversibility:* new entry point beside `run_agent`, behind a simple/compound classifier.

**Adaptive / multi-query retrieval (A4).** Retrieve enough sub-aspects for a multi-faceted question. *Axes:* completeness, recall. *Measure:* recall@k + judge compl — **partial.** *Effort:* 1–2 weeks prompt-only.

**Parent-document retrieval (A2)** — see §4.3; it also lifts completeness by not truncating context.

### 4.3 Retrieval recall

"Did we surface the right entity at all." **No continuous R@5 baseline exists today** (only binary `must_contain_in_top_n`) — so building that metric is Q0, and most levers below read "partial" until it lands.

**Query rewriting (enable it).**
- *What:* flip on the already-built rewriter for the agent path.
- *Axes:* recall.
- *Direction:* ↑ recall.
- *Measure:* behavior pass rate. **Measurable today — and already measured: +2 net pass, zero regressions** (roadmap §1.1).
- *Effort:* a flag flip + an A/B confirm; *Reversibility:* flag.
- *This is the single cheapest recall win on the board.*

**Parent-document / hierarchical retrieval (A2).** Index small chunks for precision, expand to parent block for context. Native fix for the recall-vs-precision tension that `_group_by_entity` works around post-hoc. *Axes:* recall (+ completeness). *Measure:* recall@k — **partial.** *Effort:* 1–2 weeks + reindex; *Reversibility:* schema add (`parent_chunk_id`), reindexable.

**Per-entity-type indexes (A5).** Split chat/task/note so one type can't crowd out another (the Phase 1.2 "representation floor" exists because of this). *Axes:* recall. *Measure:* recall@k by type — **partial.** *Effort:* 2–3 weeks + reindex.

**GraphRAG (resharpened) (A1).** Fuse the relationship graph into retrieval so "who's blocked by Bob's spike" walks `Bob → owns → spike → blocks → X` at *ranking* time, not only when the model happens to call `get_task_blockers`. Honest scope (§3.4): today only the blockers relation is reachable, reactively; GraphRAG would generalize to `chat_members`/`ProjectMember` and make it retrieval-native. *Axes:* recall on relational queries. *Measure:* a relational eval-case class — **not measurable today (cases don't exist).** *Effort:* 4–6 weeks; *Reversibility:* heavy (graph store + ingestion).

**Query-intent routing (new).** A lightweight classifier (lookup vs analytical vs compound vs navigational vs me-scoped) that routes to the right tool subset and the right retrieval mode. The pieces already exist — search modes (`typeahead`/`ai_search`/`eval`) and the 8 me-scoped tools — but nothing ties them together. Doubles as a tool-selection lever (§4.5). *Axes:* recall, tool-selection. *Measure:* recall@k + tool-acc — **partial.** *Effort:* 1–2 weeks (prompt classifier).

**Long-context hybrid mode (E3).** For *small* workspaces (the demo workspace fits trivially), skip retrieval and stuff the corpus into the model's long context — eliminating a whole class of recall errors for those tenants; fall back to RAG once the corpus exceeds the budget. *Axes:* recall (small workspaces). *Measure:* recall@k — **partial.** *Effort:* ~2 weeks (size estimator + conditional routing). Cost scales with workspace size, so it's a per-tenant routing decision, not a default.

### 4.4 Retrieval precision

The opposite pull from recall: a wider net means more noise in the chip row and more distraction in synthesis. The roadmap's entire Phase 2 is this axis. **No continuous precision metric exists** — the "~50% source-chip quality" north-star is unmeasured.

**Score fusion (D2).**
- *What:* weighted sum of RRF rank + cross-encoder score, calibrated per query type — *not* replacing RRF.
- *Axes:* precision, recall.
- *Direction:* ↑ paraphrase queries without losing exact-phrase.
- *Measure:* behavior pass rate by query type. **Measurable today — and it is the only retrieval path measured net-positive** on paraphrase without an exact-phrase regression.
- *Effort:* 2–3 weeks (score-scale calibration is the hard part); *Reversibility:* flag.

**Adaptive thresholding (shipped, 2.3).** Already in; keeps it from cliff-cutting good results. *Axes:* precision. *Measure:* precision@k — **partial.** Documented here for completeness.

**MMR / diversification (new).** Penalize near-duplicate chunks so the top-K spans facets instead of repeating the loudest one. *Axes:* precision. *Measure:* precision@k / chip-quality — **not measurable today.** *Effort:* ~1 week.

**Reranker-as-trimmer.** Use the built reranker to *trim* noise from an over-fetched set, not to re-order from scratch. **Honest non-win:** roadmap §2.2 found **cross-encoder rerank *alone* nets net-zero/negative** on the 39-case suite (kills 2 paraphrase cases, loses 2 exact-phrase). Do **not** treat rerank-alone as a recall or precision win — only *fusion* (above) qualifies. *Measure:* behavior pass rate — **measurable today.**

### 4.5 Tool-selection accuracy

The axis the 50-tool reality forces onto the table. **The insidious failure mode:** the model calls the wrong tool, gets wrong-but-real data, and writes an answer that is *faithful to the wrong source* — the judge scores `faithfulness = 1.0` on it. No other axis catches this. It is also the one new axis with a north-star already named (≥0.90, roadmap §1).

**Few-shot tool prompts (shipped, 3.1).** In place; keep tightening with measured examples. *Axes:* tool-selection. *Measure:* `tools_used_*` assertions — **partial.**

**Per-context tool subsetting.** `_build_tool_declarations(disabled_tools)` already supports it (thread/note Q&A use it). Generalize: route by intent (§4.3) to declare only the relevant slice of the 50, shrinking the selection space. *Axes:* tool-selection (+ prompt size). *Measure:* `tools_used_*` — **partial.** *Effort:* low (the mechanism exists).

**Tool composition (B5).** Composite tools (e.g. `list_tasks_with_assignees`) collapse N+1 LLM round-trips into one — fewer decision points, fewer chances to mis-select. *Recommendation:* wait for telemetry on which sequences recur; don't pre-compose. *Axes:* tool-selection, latency. *Measure:* step count + tool-acc — **partial.** *Effort:* ~1 day per composite.

**Fast-planner-with-critic (B3, quality framing).** If a fast model picks tools, wrap it in a critic so a cheap mis-pick doesn't poison synthesis. The model-override scaffolding already exists (§3.6). *Axes:* tool-selection (+ latency). *Measure:* `tools_used_*` + ttft. *Effort:* 1 week + A/B.

### 4.6 Citation quality

Citations are currently chips-only (§3.3) — claim-level attribution was traded away for readability. Two levers reclaim it.

**Natural-prose inline citations (D5).**
- *What:* teach the model to emit `[descriptive prose](type:id)` so the link text is a grammatical continuation, then render it as a click-to-preview link — keeping inline attribution *and* readable prose. Keep the `[type:id]` → chips path as the fallback for non-compliant emissions.
- *Axes:* citation precision (and readability).
- *Critical gotcha:* **hallucinated prose** — `[the perf-budget decision](task:42)` when task:42 is something else is *worse* than a bare title. Requires a validator comparing bracket prose to the source title/snippet.
- *Measure:* a new eval class — (i) citation rate, (ii) faithfulness of bracket prose to the linked source. **Not measurable today.**
- *Effort:* 1–2 weeks (prompt is a day; the eval is the rest); *Reversibility:* rewriter keeps both paths.
- *Recommendation:* gate on F1 feedback so you can confirm users prefer inline over chips before investing in the full eval.

**Frontend citation convergence.**
- *What:* the citation logic is **duplicated** — [citationUtils.ts](../frontend/weikiy/src/features/agentQA/citationUtils.ts) and an inline copy in `SpotlightOverlay.tsx` (citationUtils.ts:5 documents the pending convergence onto `useAgentQA`). Two implementations of the same parsing rule will drift, producing inconsistent citation behavior across surfaces — a quality bug even though it's "just a refactor."
- *Axes:* citation precision (consistency).
- *Measure:* n/a (maintainability prerequisite for D5).
- *Effort:* the existing `useAgentQA` migration; *Reversibility:* pure refactor.

### 4.7 Conversational quality

Multi-turn memory today is the last 3 turns verbatim + an optional rolling summary (roadmap §3.5, gated off, +37% latency). Cross-session memory is invisible to the agent even though History persists it.

**Vector memory of past conversations (C1).** Index each completed `AgentRun` into a per-user/team lane; add `search_past_conversations`. Pairs directly with the shipped History feature — same data, two consumers. *Axes:* conversational coherence. *Measure:* a multi-turn eval set — **not measurable today.** *Effort:* 1–2 weeks.

**Working-memory cache (C3).** Cache full tool results within a session so a follow-up "and the assignee?" reads from cache instead of re-fetching (and re-fetching risks *drift* if data changed mid-session). *Axes:* conversational coherence (+ latency). *Measure:* multi-turn eval — **no.** *Effort:* ~1 week.

**Episodic/semantic split (C2).** Background-extract durable facts from episodic turns; prefer semantic on recall. *Axes:* conversational coherence. *Measure:* multi-turn eval — **no.** *Effort:* 3–4 weeks (extraction quality is the hard part). Defer behind C1/C3.

**User profile / preference memory (C4).** Long-term per-user state (role, projects they track, preferred verbosity) to bias retrieval and synthesis. *Axes:* conversational coherence (personalized relevance). *Measure:* multi-turn eval — **no.** *Caution:* this is a privacy + data-minimisation surface — see §7; start with session memory (C3) before persisting per-user state. Defer hardest of the §4.7 group.

### 4.8 Summarizer quality (first-class)

Promoted to its own axis because the thread/note summary **seeds the agent's system prompt** for follow-up Q&A (§3.11) — a bad summary silently degrades *every* downstream answer in that modal. The summarizer is also the surface the user explicitly pointed at. It is currently a single LLM call, fingerprint-cached, entity-preserving — but **unmeasured**.

**Extractive→abstractive generation.** Select source spans first, then abstract over only those — bounds hallucination at the summary stage. *Axes:* summarizer fidelity. *Measure:* a summary-fidelity judge variant — **not today.** *Effort:* medium.

**Entity-preservation check.** The chunkers already preserve entities verbatim; add an explicit check that named entities (people, tasks, dates) in the source survive into the summary. *Axes:* summarizer fidelity. *Measure:* entity-overlap metric — **partial** (preservation exists in code; the *check* is new). *Effort:* low.

**Summary-fidelity judge variant.** `judge.py` grades *answer-vs-sources*; it must be **adapted** (not merely reused) to grade *summary-vs-source-document*. This is the Q0 enabler for the whole §4.8 group. *Axes:* summarizer fidelity. *Measure:* itself. *Effort:* medium.

**Structured summaries.** For task/chat summaries, emit decisions / action-items / open-questions sections — more useful as agent context than free prose, and easier to fidelity-check. *Axes:* summarizer fidelity, downstream completeness. *Measure:* summary-fidelity judge + downstream judge compl — **no.** *Effort:* medium.

*(Staleness is already handled — fingerprint cache + the "new messages arrived" banner; no new lever needed, just don't regress it.)*

### 4.9 ACL / safety-correctness

A *safety* axis, not a quality-of-prose axis: a recall miss is annoying; a leak is a breach. The system is already strong here — enforce-don't-regress.

**Four-layer ACL audit.** Enforcement exists at index-time chunk filters, retrieval filters, per-tool guards, citation-click resolution, **plus** per-edge `redacted_count` in `get_task_blockers` (§3.4). Lever = a standing audit that every *new* tool and retrieval path inherits all four. *Axes:* ACL/safety. *Measure:* `acl_*` eval cases — **partial (case-level).** *Effort:* ongoing discipline.

**Prompt-injection resistance.** The eval suite has `injection_*` cases; as the summarizer (§4.8) and vector memory (§4.7) feed *untrusted* content into the system prompt, this surface grows. Lever = expand injection cases to cover summary-seeded and memory-seeded context. *Axes:* ACL/safety. *Measure:* `injection_*` cases — **partial.** *Effort:* low (eval growth).

### 4.10 Perceived quality / latency (secondary)

Latency *is* a quality factor — users abandon slow answers, and an abandoned answer scores zero on every axis — but the mechanics are already owned by the sibling docs, so this section only cross-references. The faithfulness/critique levers above *add* round-trips, so these latency levers are their necessary counterweight.

- **Provider tier split (B3)** — fast planner + smart synthesiser. Scaffolding exists (§3.6). The biggest TTFT lever; also the enabler for fast-planner-with-critic (§4.5).
- **Parallel tool execution (E1)** — concurrent function-call dispatch. Roadmap-ready (§5.5).
- **Streaming function calls (E4)** — show "Searching for…" before the call completes; cuts *perceived* TTFT.
- **Semantic answer caching (E2)** — careful: a stale cached answer is a *faithfulness* regression, so TTL + invalidation are mandatory.

See [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md) §4.4 and [SPOTLIGHT_FUTURE_ARCHITECTURE.md](SPOTLIGHT_FUTURE_ARCHITECTURE.md) §6 for the detail.

---

## 5. Quality-first sequencing

Sequenced by **quality ROI** (faithfulness/completeness/recall per unit effort), grounded in the roadmap's *measured* deltas — not generic RAG priors. The ordering differs sharply from the catalog's impact-vs-effort tiers because the goal differs.

### Q0 — Measurement (load-bearing, do first)

Not housekeeping. **Without these, the §4 claims for half the axes are unfalsifiable** — you cannot say "lever moved abstention quality +X" when no X can be computed.

| Build | Unlocks |
|---|---|
| Continuous retrieval **recall@k** metric | every §4.3 / §4.4 lever |
| **Abstention-correctness** eval set | §4.1 abstention gate |
| **Summarizer-fidelity** judge variant | all of §4.8 |
| **Tool-selection-accuracy** scalar | every §4.5 lever |
| **F2** online judge sampling | drift detection, regression alerts |
| **F1** 👍/👎 feedback (genuinely absent today) | D5 measurement, D4, F3 — any reward signal |

### Q1 — Highest quality-ROI, contained

The roadmap already measured the first; the rest build on shipped code.

1. **Enable query rewriting on the agent path** — measured **+2 net pass, 0 regressions** (§4.3). A flag flip. Do this first.
2. **Critique-with-retrieval** — gives the shipped, gated critique wrapper a one-shot tool budget (§4.1/§4.2). Converts a measured precision win into the completeness lever nothing else provides.
3. **Abstention gate + metric** — the instruction exists (§3.10); make it programmatic and measured (§4.1). Largest faithfulness ROI on out-of-corpus queries.
4. **Tool-selection tightening** — per-context subsetting + few-shot, leaning on the existing `disabled_tools` path (§4.5). The 50-tool sleeper: mis-selection caps faithfulness upstream.

### Q2 — Transformative

- **Score fusion (D2)** — the only retrieval path measured net-positive on paraphrase without exact-phrase loss (§4.4). Higher effort (calibration), real payoff.
- **Plan-then-execute (B1)** and **vector conversation memory (C1)** — once Q0 gives them a metric to prove on.
- **GraphRAG resharpened (A1)** and **natural-prose citations (D5)** — both need new eval classes built first.

### Q3 — Defer

ColBERT (A3, 10× index), RLHF/DPO (D4, needs F1+F2 data), Tree-of-Thoughts (B6, rarely net-positive in prod), multi-agent (B2 — even at 50 tools, prefer tool-subsetting + B1).

### Explicit NOT-a-win

**Cross-encoder rerank *alone*** — measured net-zero/negative on the 39-case suite (§4.4). Only *fusion* qualifies. Listed here so a future reader doesn't re-litigate a measured dead end.

---

## 6. Quality-vs-X tradeoffs (read this before building)

**Quality costs latency.** The abstention gate, the faithfulness gate, critique-with-retrieval, and CoVe all add LLM round-trips on a system already at p50 ≈ 9s TTFT (roadmap §4.4). Every faithfulness lever in §4.1 must be weighed against a §4.10 counterweight. Cap iteration: critique past ~2 rounds has sharply diminishing returns.

**Quality costs money.** Online gating runs the judge on every turn; provenance and constrained generation grow the prompt. Sampled monitoring (the F2 *monitor*, not the *gate*) gets most of the observability for a fraction of the cost — prefer it unless a gate is provably needed.

**The measurement trap — the most important caveat.** Multiple roadmap measurements (representation floor §1.2, LLM reranker §2.1, cross-encoder §2.2, decomposition §3.3) found that proposed improvements **did not move the metrics on the current 37-case suite.** The usual cause was not a bad lever — it was that *the suite couldn't see the difference*. So the binding constraint on quality is frequently **eval coverage, not the lever.** Concretely: before building a §4 lever for an axis marked "No" in §2.2, build the eval that would show its delta. Otherwise you ship on vibes. This is why §5's Q0 is first, and it echoes [SPOTLIGHT_FUTURE_ARCHITECTURE.md](SPOTLIGHT_FUTURE_ARCHITECTURE.md) §7b's "measure before you build."

**Re-enabling gated features is an experiment, not a flip.** Query rewriting, self-critique, and the reranker are all built and off. They were measured *net-zero or net-negative globally* even when they helped *some* query classes (each helps a population and hurts another). The right move is **per-query-class routing** (bandit/F3 territory), once F1+F2 exist — not a global on-switch. The one exception is query rewriting on the agent path, which measured net-positive with zero regressions (§4.3) and can flip now.

---

## 7. What NOT to do for quality's sake

- **Don't chase faithfulness = 1.0 via constrained generation (D3) before you've measured that the last 9% matters.** Prompt-based discipline already gets ≈0.91 (roadmap §3.1); the mechanical path costs provider-coupled codepaths and formatting flexibility. Confirm the gap hurts users (needs F1) first.
- **Don't stack critique iterations.** One pass measured +0.06 faith; the second and third drop fast while the latency tax compounds. Cap at ~2.
- **Don't fine-tune (D4) before F1 + F2 exist.** You need ≥~10K preference examples and a regression harness; without feedback infra it's 8–12 weeks of building on sand.
- **Don't reach for multi-agent (B2) to improve quality — even at 50 tools.** Anthropic and Cognition both report it rarely beats a well-tuned single agent, and the coordination tax is real. Prefer per-context tool-subsetting (§4.5) + plan-then-execute (§4.2), which buy the narrow-concern benefit without the tax.
- **Don't add a semantic answer cache (E2) without TTL + workspace-change invalidation.** A stale cached answer is a *faithfulness* regression wearing a latency win's clothes.
- **Don't trust an axis you can't score.** If §2.2 says "No," treat any quality claim about it as a hypothesis until the Q0 scorer exists.

---

## 8. Cross-reference index (catalog ↔ quality)

Every catalog pattern (A1–F3) → its primary quality axis → its §4 home → measurable today. The two docs interlock through this table; the catalog keeps the effort/reference detail, this doc owns the quality lens.

| Code | Pattern (catalog name) | Primary quality axis | §4 home | Measurable today? |
|---|---|---|---|---|
| A1 | GraphRAG | Retrieval recall (relational) | 4.3 | No |
| A2 | Hierarchical / parent-doc | Retrieval recall | 4.3 | Partial |
| A3 | ColBERT / multi-vector | Retrieval recall/precision | 4.3/4.4 (Q3) | Partial |
| A4 | Adaptive retrieval (Self-RAG/FLARE) | Completeness, recall | 4.2 | Partial |
| A5 | Per-entity-type indexes | Retrieval recall | 4.3 | Partial |
| B1 | Plan-then-execute | Completeness | 4.2 | Yes (judge) |
| B2 | Multi-agent | — (anti-pattern for quality) | 4.5/§7 | n/a |
| B3 | Provider tier split | Tool-selection, latency | 4.5 / 4.10 | Yes (ttft) |
| B4 | Reflexion / self-critique 2.0 | Faithfulness, completeness | 4.1 | Yes (faith/compl) |
| B5 | Tool composition | Tool-selection, latency | 4.5 | Partial |
| B6 | Tree-of-Thoughts | (broad reasoning) | §5 Q3 | No |
| C1 | Vector memory of past convos | Conversational coherence | 4.7 | No |
| C2 | Episodic / semantic split | Conversational coherence | 4.7 | No |
| C3 | Working-memory cache | Conversational coherence | 4.7 | No |
| C4 | User profile memory | Conversational coherence | 4.7 (§7 caution) | No |
| D1 | Chain-of-Verification (CoVe) | Faithfulness | 4.1 | Yes (judge) |
| D2 | Cross-encoder + score fusion | Retrieval precision | 4.4 | Yes |
| D3 | Constrained generation | Citation precision, faithfulness | 4.1 | Yes (judge) |
| D4 | RLHF / DPO | (workspace-specific, all axes) | §5 Q3 | No (needs F1) |
| D5 | Natural-prose inline citations | Citation precision | 4.6 | No (new eval) |
| E1 | Parallel tool execution | Latency | 4.10 | Yes (ttft) |
| E2 | Semantic answer caching | Latency (faith risk) | 4.10 / §7 | Yes (ttft) |
| E3 | Long-context hybrid mode | Recall (small workspaces) | 4.3 | Partial |
| E4 | Streaming function calls | Perceived latency | 4.10 | Yes (ttft) |
| F1 | Human 👍/👎 feedback | (reward signal for all) | §5 Q0 | n/a (absent today) |
| F2 | Online eval with judge | Faithfulness (monitor) | 4.1 / §5 Q0 | Yes (judge) |
| F3 | Bandit config selection | (per-query routing) | §6 / §5 | No (needs F1+F2) |

**New levers (no catalog code) and their homes:** abstention gate (4.1), online faithfulness *gate* (4.1, distinct from F2 monitor), tool-result provenance binding (4.1), query-intent routing (4.3/4.5), MMR diversification (4.4), per-context tool subsetting (4.5), frontend citation convergence (4.6), and the entire summarizer-quality group (4.8: extractive→abstractive, entity-preservation check, summary-fidelity judge variant, structured summaries), plus the ACL audit / injection-surface expansion (4.9).

---

## 9. Further reading

- Current state, tooling, and the three sibling docs: [SPOTLIGHT_ARCHITECTURE.md](SPOTLIGHT_ARCHITECTURE.md), [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md), [SPOTLIGHT_FUTURE_ARCHITECTURE.md](SPOTLIGHT_FUTURE_ARCHITECTURE.md) (catalog A1–F3 + foundational-paper references for each pattern).
- The judge that defines "measurable today": [judge.py](../backend_django/origin/search_engine/agent/evals/judge.py); the assertion substrate: [runner.py](../backend_django/origin/search_engine/agent/evals/runner.py).
- The agent loop, critique wrapper, and summary seeding: [controller.py](../backend_django/origin/search_engine/agent/controller.py); abstention instruction: [prompts.py](../backend_django/origin/search_engine/agent/prompts.py).
- Citation rendering (chips-only, duplicated): [citationUtils.ts](../frontend/weikiy/src/features/agentQA/citationUtils.ts).
