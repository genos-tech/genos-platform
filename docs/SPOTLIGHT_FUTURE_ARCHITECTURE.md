# Spotlight (Genos AI) — Future Architectural Directions

A forward-looking survey of architectural patterns that would meaningfully change what Spotlight can do, sequenced by impact-vs-effort for the specific shape of this workspace (chats + tasks + notes with explicit relationships, multi-turn conversations, ACL).

This complements:
- [SPOTLIGHT_ARCHITECTURE.md](SPOTLIGHT_ARCHITECTURE.md) — what we have today
- [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md) — concrete tuning tasks within the current architecture

The patterns here are **architectural changes**, not knob tuning. They typically require schema changes, new services, or rethinking how data flows. Each entry includes what it is, what problem it solves *in this codebase specifically*, the rough effort, and references to where the pattern is established in the field.

> **Read the honest disclaimer first** (§7) before treating any of this as a recommendation.

---

## 1. Where the current architecture hits a ceiling

Five concrete pain points the current architecture isn't well-shaped for. These motivate everything below.

| Pain | Where it hurts today | Why it's architectural, not tuneable |
|---|---|---|
| **Structured relationships are flattened to text** | "Who's blocked by Bob's spike?" relies on text matching; the explicit `Task.blocked_by` / `ProjectMember` / `chat_members` graph is unused at retrieval time. | No amount of better embeddings can navigate a relationship that isn't in the embedding. |
| **Compound queries are reactive, not planned** | "Perf budget and who's blocking it" decomposes inside the model on a step-by-step basis (measured in 3.3). Works, but pays ~2-3× the latency of a parallel dispatch. | Loop architecture is inherently sequential; no planner means no DAG. |
| **One model handles planning AND synthesis** | TTFT measurement (Phase 4.4) showed Gemini 2.5 Pro spends ~3-5s per round-trip even on trivial tool selection. The smart-model floor is the dominant cost. | One client per loop; no notion of "use Flash for planning, Pro for the final answer". |
| **Memory is text-shaped, not semantic** | Past conversations are stored as `final_answer_text` blobs. The rolling summary is one LLM call over recent turns. Asking "what did we discuss about Q3 OKRs last week" requires retrieving the right past Q&A — which is *also* a search problem we don't solve. | Conversation memory is a different retrieval surface than workspace memory; they're conflated today. |
| **Tools are atomic; no composition** | "List overdue tasks then get each assignee" is N+1 LLM round-trips. The model's tool-selection prompt grows linearly with tool count (~25 today). | Tool registry has no notion of composition or sub-routines; every call is a model decision. |

The rest of this doc is patterns that address one or more of these.

---

## 2. Retrieval architecture upgrades

### A1. GraphRAG (Microsoft Research, 2024)

**What**: Build an entity-relationship graph from the corpus *offline* (LLM-based entity extraction + relationship inference + community detection). At query time, two retrieval modes work side-by-side:
- **Local mode** — entity-centric retrieval (start from named entities in the query, walk the graph).
- **Global mode** — pre-computed "community summaries" answer broad questions ("summarize Q3 priorities") without retrieving individual chunks.

**Why it fits here**: Workspace data is *already* a graph. Tasks belong to projects, have assignees, block other tasks. Chats have participants, threads, and references to tasks. Notes link to chats or tasks. Today this structure is reduced to ACL filters and text — the graph itself is never traversed. GraphRAG would let "who's blocked by Bob's spike" navigate `Bob → owns → Spike Task → blocks → DownstreamTask` directly.

**Cost**: Heavy ingestion pipeline. Needs a graph DB (Neo4j, AGE) or graph-aware Postgres extension. The entity-extraction LLM cost amortises to ~$0.01-0.05 per indexed doc. Re-ingestion on workspace changes needs incremental graph updates (non-trivial).

**Effort**: 4-6 weeks for a real implementation. Could prototype against the existing index in 1-2 weeks.

**References**:
- Microsoft GraphRAG: <https://github.com/microsoft/graphrag>
- Paper: Edge, Trinh et al. "From Local to Global: A Graph RAG Approach to Query-Focused Summarization" (2024)

### A2. Hierarchical / Parent-Document retrieval

**What**: Index *small* chunks (sentence-level, ~50-150 tokens) for retrieval precision. On hit, expand to a larger parent block (paragraph, section, or full document) for the context window. Inverts the current tradeoff between recall (large chunks = noisy embedding) and precision (small chunks = miss context).

**Why it fits here**: Current `_group_by_entity` post-hoc grouping is a workaround for this — chunks compete at the chunk level then get merged. Native parent-doc retrieval gets the best of both lanes natively.

**Cost**: Schema change (`parent_chunk_id` field), reindex required. The parent expansion is a follow-up query (fast on OpenSearch with `terms` lookup).

**Effort**: 1-2 weeks + reindex.

**References**:
- LangChain ParentDocumentRetriever
- "Dense X Retrieval: What Retrieval Granularity Should We Use?" Chen et al. 2023

### A3. Multi-vector / late interaction retrieval (ColBERT)

**What**: Each chunk has *multiple* vectors (one per token, or one per concept). Query also tokenised. Similarity is "max-sim" over all query-token × chunk-token pairs (late interaction), not single-vector cosine. State-of-the-art on retrieval benchmarks (BEIR, etc.).

**Why it fits here**: Single-vector dense embeddings collapse a chunk's meaning into one point. For complex chunks (a task body discussing perf + accessibility + design), the embedding favours whatever dominates — losing the other facets. ColBERT preserves them.

**Cost**: **~10× index size** (one vector per token). ColBERT model deploy required (not just an API call). PLAID-style compression mitigates somewhat.

**Effort**: 3-4 weeks (model deploy + retrieval rewrite + reindex). High-risk, high-reward.

**References**:
- ColBERT / ColBERTv2: <https://github.com/stanford-futuredata/ColBERT>
- Production-friendly variants: BGE-M3 (BAAI), Cohere Compass

### A4. Adaptive retrieval (Self-RAG / FLARE)

**What**: Train (or prompt) the model to decide:
1. **Whether to retrieve at all** ("who am I?" doesn't need retrieval).
2. **What to retrieve** (multiple sub-queries vs one).
3. **Whether retrieved chunks are *actually* relevant** (self-critique on retrieval, drop irrelevant ones before answering).

**Why it fits here**: Current loop always calls `search_knowledge_base` for open-ended queries. Some don't need it (handled by structured tools); some need multiple parallel searches; some chunks the search returns are noise the model still includes. Adaptive retrieval addresses all three.

**Cost**: Mostly prompt engineering. Self-RAG paper fine-tunes a model with special tokens; can be approximated with prompting + structured output.

**Effort**: 1-2 weeks prompt-only; 4-6 weeks if fine-tuning.

**References**:
- Self-RAG: Asai et al. 2023, <https://github.com/AkariAsai/self-rag>
- FLARE: Jiang et al. 2023

### A5. Per-entity-type specialised indexes

**What**: Today, one OpenSearch index holds chat, task, and note chunks with a shared analyzer + mapping. Split into per-type indexes so each can have:
- Type-specific analyzers (chat: participant tokenization, message-id boost; task: status/priority filters; note: heading-aware tokenization).
- Type-specific embeddings (could use different models per type).
- Type-specific RRF tuning.

**Why it fits here**: The Phase 1.2 "representation floor" exists *because* one entity type can crowd out another in the shared index. Per-type indexes let each compete on its own merits, then fuse cross-type with explicit weights.

**Cost**: Index multiplexing in `search.py`; per-index alias management; cross-index fusion logic.

**Effort**: 2-3 weeks + reindex.

---

## 3. Agent architecture upgrades

### B1. Plan-then-Execute (LangGraph / AutoGen patterns)

**What**: Split the agent into two phases:
1. **Planner** (one LLM call) — decomposes the user query into a DAG of sub-queries with declared dependencies.
2. **Executor** — runs independent sub-queries in parallel, then dependent ones, then a final synthesis.

The plan can include "use these tools", "search these terms", "verify with this check".

**Why it fits here**: We measured (Phase 3.3) that compound queries succeed in the current reactive loop, but at 2-3× latency. Plan-then-execute exchanges N reactive steps for 1 planner + parallel executor + 1 synthesiser. Net: similar quality, ~50% faster on compound queries.

**Critical gotcha**: For *simple* queries (the majority), plan-then-execute adds an extra LLM call vs the current loop. Right answer is hybrid: classifier picks "simple" vs "compound" first, simple goes through current path, compound goes through planner. Adds one more decision point.

**Cost**: New entry point next to `run_agent`; planner prompt + DAG executor; classifier.

**Effort**: 3-4 weeks for a real implementation. 1 week prototype against the compound subset of the eval suite.

**References**:
- Anthropic — "Building effective agents" blog (2024): <https://www.anthropic.com/research/building-effective-agents>
- LangGraph: <https://github.com/langchain-ai/langgraph>
- Plan-and-Solve prompting: Wang et al. 2023

### B2. Multi-agent / role specialization (CrewAI, AutoGen)

**What**: Replace one big agent with multiple narrow-prompt agents: Researcher (retrieval), Critic (validates), Planner (decomposes), Synthesiser (writes final answer). Each agent has its own prompt + tool subset + (optionally) model.

**Why it fits here, potentially**: One big agent's prompt grows with tool count. At ~25 tools today the system prompt is large. Role split keeps each prompt focused.

**Why it might NOT fit**: Empirically, multi-agent systems often *don't* outperform a single well-tuned agent (see Anthropic's "Building Effective Agents" — they explicitly recommend against multi-agent for most use cases). The coordination overhead and prompt-rewriting cost rarely pays off below ~50 tools or very heterogeneous tasks.

**Recommendation**: Don't reach for this first. Reach for **B1 (plan-then-execute)** instead — same benefit (narrow concerns, parallel execution) without the coordination tax.

**References**:
- Anthropic — "Building effective agents" (the warning section)
- CrewAI: <https://github.com/joaomdmoura/crewAI>
- AutoGen: <https://github.com/microsoft/autogen>

### B3. Provider tier split (fast planner + smart synthesiser)

**What**: Two LLM clients in the loop:
- **Planning steps** (tool selection, sub-query generation) → fast model (Gemini Flash, Claude Haiku) — ~0.5-1.5s per call.
- **Final synthesis** (writing the answer) → smart model (Gemini Pro, Claude Sonnet/Opus) — ~3-5s.

**Why it fits here**: This is the single biggest TTFT lever available without rearchitecting retrieval. TTFT measurement (Phase 4.4) showed `p50 ≈ 9s`; ~2/3 of that is one Pro round-trip on the planning step that Flash could do in <1s.

**Risk**: Fast model may pick worse tools, propagating errors into the synthesis. Mitigate with: (a) wrap the planner in a critic pass; (b) A/B against the eval suite before flipping the default.

**Cost**: Per-call `model_override=...` infrastructure already exists (used by `RAG_RERANKER_MODEL`). Tag tools as "planning" vs "synthesis" — controller picks the right client.

**Effort**: 1 week + eval A/B. **The cheapest big TTFT win available.**

**References**:
- Anthropic — "Building effective agents" (model routing pattern)
- Already flagged as a Phase 4.4 follow-up in [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md)

### B4. Reflexion / iterative self-critique 2.0

**What**: Phase 3.2 shipped a *single* critique pass (draft → critique → maybe revise). Full Reflexion goes further: the model generates *verbal feedback* on its own output, stores it in memory, and uses that feedback to try again on the same query. Iterates until a quality threshold is met.

**Why it fits here**: Phase 3.2 already showed faith=+0.06 from one critique. The marginal value of a 2nd or 3rd critique drops fast, but on hard queries (compound, structured) iteration could matter.

**Cost**: Per-query cost roughly doubles for each iteration. Caps at ~2 iterations typically.

**Effort**: 1-2 weeks (Phase 3.2 wrapper extends naturally).

**References**:
- Reflexion: Shinn et al. 2023, <https://github.com/noahshinn/reflexion>

### B5. Tool composition / sub-routines

**What**: A tool can call other tools internally without round-tripping to the LLM. E.g. `list_tasks_with_assignees` could be a composite that calls `list_tasks` + `get_team_members` and joins them — one LLM call instead of N.

**Why it fits here**: The model spends LLM calls on glue-code that humans would write as a SQL JOIN. Composite tools are SQL-JOIN-shaped.

**Cost**: Risk of tool explosion (a composite for every common pattern). Mitigate by adding only the top-5 measured compositions from eval data.

**Effort**: ~1 day per composite tool (just Python).

**Recommendation**: Wait until you have telemetry on which sequences happen most. Don't pre-compose.

### B6. Tree-of-Thoughts / Beam search

**What**: At each step, generate N candidate continuations, score them (with a verifier prompt), expand only the top-K. Tree search instead of greedy.

**Why it fits here, maybe**: For *hard* queries with multiple valid approaches, beam search finds better answers.

**Why it usually doesn't fit**: ~N× cost per step. The user-experience cost (latency) is huge. Empirically rarely wins on production workloads.

**Recommendation**: Skip unless you have a specific hard-query class that beam search beats by a wide margin in offline eval.

---

## 4. Memory architecture upgrades

### C1. Vector memory of past conversations

**What**: Index every completed `AgentRun` (query + answer) into a separate vector lane keyed by user + team. Add a new tool `search_past_conversations(query)` so the agent can retrieve relevant prior discussions.

**Why it fits here**: Today, multi-turn memory is the last 3 turns verbatim + an optional rolling summary. Conversations from yesterday or last week are *persisted* (AgentSession + AgentRun + AgentStep) but invisible to the agent. "What did we discuss about Q3 OKRs?" can't find it.

**Cost**: Adds a `conversations` index (or namespace in the existing index). Per-`AgentRun` post-completion embedding cost. Storage modest.

**Effort**: 1-2 weeks.

**Synergy**: Pairs naturally with the History feature shipped this session — same data, two consumers (user browsing, agent retrieving).

### C2. Episodic vs semantic memory split

**What**: Two memory layers:
- **Episodic** ("Tuesday I asked about perf budget and we discussed Lighthouse 95")
- **Semantic** (extracted facts: "perf budget = Lighthouse 95, bundle 120KB")

The model writes to episodic during conversation, then a background job extracts semantic facts. Retrieval prefers semantic where available.

**Why it fits here**: Vector memory (C1) gives you episodic for free. Semantic adds reliability for facts the agent has surfaced before — no need to re-search.

**Cost**: New `extracted_facts` table; background extraction job; promotion logic.

**Effort**: 3-4 weeks (extraction quality is the hard part).

**References**:
- MemGPT (Letta): <https://github.com/letta-ai/letta>
- Generative Agents: Park et al. 2023

### C3. Working memory / persistent context cache

**What**: Within one conversation, cache the FULL tool results (not just the chip summary) so a follow-up "and what's the assignee?" can read from cache instead of re-calling `list_tasks`.

**Why it fits here**: Today, every turn rebuilds context from scratch (modulo the last-3-turns text). The agent re-fetches data it had 30 seconds ago. Wasted LLM call + wasted tool latency.

**Cost**: Per-session in-memory dict (or Redis), TTL'd to the session.

**Effort**: 1 week.

### C4. User profile / preference memory

**What**: Long-term per-user state: their role, the projects they care about, common queries, preferred verbosity. Injected into the system prompt or used to bias retrieval.

**Why it fits here**: A PM asking "what's blocking us?" cares about different stuff than a designer. Currently the agent has no idea.

**Cost**: New `user_agent_profile` table; periodic update from user behavior or explicit settings.

**Effort**: 2-3 weeks.

---

## 5. Reasoning / quality upgrades

### D1. Chain-of-Verification (CoVe)

**What**: Generate draft answer → generate a set of verification questions about claims in the draft → answer those questions independently → revise draft based on inconsistencies.

**Why it fits here**: Cheaper than full Reflexion; targets specifically factual accuracy (which is what citation discipline tries to enforce via prompt).

**Cost**: 2-3× LLM calls per query.

**Effort**: 1 week (similar wrapper to Phase 3.2).

**References**:
- CoVe: Dhuliawala et al. 2023

### D2. Cross-encoder reranking + score fusion (not replacement)

**What**: Phase 2.2 tried *replacing* RRF with a cross-encoder reranker and found no net win (2 paraphrase wins balanced by 2 exact-phrase regressions). The next step is *fusion*: weighted sum of RRF rank + cross-encoder score, calibrated per query type.

**Why it fits here**: This is the only path that's been measured to be net-positive on paraphrase queries without losing exact-phrase queries. Hard to calibrate (different score scales), but well-trodden in the IR literature.

**Cost**: Score normalization + per-query-type calibration logic.

**Effort**: 2-3 weeks (mostly tuning).

### D3. Constrained generation (citation-required mode)

**What**: Use provider-specific structured output (Gemini constrained decoding, OpenAI JSON mode, Anthropic tool-use with output schema) to enforce that every factual sentence is followed by a citation token. Today's "citation discipline" is via prompt — works ~85% of the time.

**Why it fits here**: We measured (Phase 3.1) that prompt-based discipline gets faith ≈ 0.91. Constrained generation could push it to 1.00 mechanically.

**Cost**: Provider-coupled (need separate codepaths per provider). Less flexibility in answer formatting.

**Effort**: 1-2 weeks per provider.

### D4. Source attribution learning (RLHF / DPO)

**What**: Collect user feedback (👍/👎 + free-text) on agent answers. Fine-tune a smaller model on this preference data via DPO to learn citation and tool-selection patterns specific to your workspace.

**Why it fits here**: Generic models hallucinate generic things. A workspace-specific fine-tune learns your workspace's structure.

**Cost**: Substantial. Need: feedback collection UI (Phase 6.5), feedback storage at scale (~10K examples min), fine-tuning infrastructure (Gemini fine-tuning API, OpenAI fine-tuning, or open-source w/ LoRA), eval harness for fine-tuned model.

**Effort**: 8-12 weeks end-to-end. **Don't start this until feedback infra exists** (Phase 6.5 is a hard prerequisite).

### D5. Natural-prose inline citations

**What**: Today the agent emits `[type:id]` tokens, and the frontend either (a) replaces them with the cited entity's title-as-link — which reads awkwardly because titles aren't grammatical continuations ("...we shipped the perf-budget *Lighthouse >= 95 task*"), or (b) — the current behaviour — strips them entirely and routes everything to the chips row below. The improved approach: teach the agent to write citations as `[<descriptive prose>](<type:id>)`, where the descriptive text lives inside the brackets and the id is the link target. Rewriter parses that form and wraps it as a click-to-preview link, preserving the natural reading.

Example before/after for the same source:

```text
Before:  We chose CSS animations over framer-motion.
         (chips below: framer-motion vs CSS animations spike)

Awkward: We chose CSS animations over framer-motion (framer-motion vs CSS animations spike).

After:   We chose CSS animations over framer-motion [per Bob's spike](task:42).
                                                    ^^^^^^^^^^^^^^^^^^ clickable
```

**Why it fits here**: Removes the inline-vs-chips tradeoff this session settled on (b) for. Today: inline-link-with-title was unreadable; chips-only sacrifices claim-level attribution. Natural-prose gets both: inline clickable affordance + readable prose + claim-level attribution. Particularly useful for long agent answers where chip-scanning to figure out which source supports which sentence is real cognitive load.

**Critical gotcha**: **Hallucinated prose.** A model writing `[the perf-budget decision](task:42)` when task:42 is actually about something else is *worse* than title-as-text, because at least a title is verifiably the source's name. Need a validator that compares the bracket prose against the source title/snippet and either logs or rejects mismatches above a threshold. Cohere-style faithfulness scoring works here.

**Risks**:

- **Model compliance** — Pro models follow the new format; Flash may drift back to plain title or skip the citation. The current `[type:id]` path remains a valid fallback in the rewriter so non-compliant emissions still produce chips.
- **Mixed legacy** — eval-harness baselines and saved-Q&A notes from before the change use the old token format. Rewriter keeps both paths.
- **Citation density discipline** — agent has to pick *something* descriptive to put in the brackets; risk of inflating prose ("as discussed in [the thread where Bob raised the concern](chat:dm:5:thread:3)") for citation's sake.

**Cost**: System-prompt rewrite (teach the agent the new format + give 3-4 in-prompt examples) + rewriter change in two places ([citationUtils.ts](../genos-frontend/src/features/agentQA/citationUtils.ts) + the inline copy in [SpotlightOverlay.tsx](../genos-frontend/src/features/spotlight/SpotlightOverlay.tsx)) + a new eval case class measuring (i) citation rate, (ii) faithfulness of the bracket prose to the linked source.

**Effort**: 1-2 weeks. Prompt change is fast (~1 day); the time goes into the eval — measuring whether the model reliably puts honest descriptive prose in the brackets vs hallucinated framings.

**Recommendation**: Worth doing once F1 (👍/👎 feedback) exists, so you can measure whether users prefer inline links over chips-only. Could prototype against the existing `chips-only` baseline on 3-5 hand-picked agent answers first to gauge how clean the resulting prose looks before investing in the full rewriter + eval.

**References**:

- Anthropic Claude's tool-use schema (which is shaped like this approach for tool selection — could extend the same pattern to citation emission).
- WebGPT (OpenAI 2021) — early example of an LLM trained to emit inline references with descriptive anchor text.

---

## 6. Efficiency / cost upgrades

### E1. Parallel tool execution

**What**: Already in [roadmap §5.5](SPOTLIGHT_OPTIMIZATION_ROADMAP.md). LLM emits a *batch* of function calls (both Gemini and Anthropic support this); controller dispatches them concurrently.

**Effort**: 1-2 weeks. Concurrency edge cases (one fails, others succeed) need care.

### E2. Semantic answer caching

**What**: Cache `(query_embedding → answer)` per team. Match incoming queries by semantic similarity (cosine > threshold) → return cached answer + sources. Invalidate on workspace changes (or TTL).

**Why it fits here**: "What's the perf budget" gets asked 5× per week by different team members; each costs ~9s + a Pro call. Cache hit is ~50ms.

**Risks**: Stale answers (cached answer references data that's changed). Mitigate with TTL + invalidation hooks.

**Cost**: New Redis namespace. Workspace-change-invalidation logic (Django signals).

**Effort**: 2-3 weeks.

### E3. Long-context hybrid mode

**What**: For *small* workspaces (< N entities) or *long* conversations, skip retrieval and stuff everything into Gemini 2.5 Pro's 1-2M context window. RAG only when corpus exceeds context budget.

**Why it fits here**: Avoids all retrieval errors for small workspaces (the demo workspace fits trivially). Costs more per query but eliminates a whole class of bugs.

**Risks**: Cost scales with workspace size; quality may not improve over good RAG.

**Effort**: 2 weeks (workspace-size estimator + conditional routing).

### E4. Streaming function calls

**What**: Provider APIs increasingly stream tool arguments as they're generated. The frontend can show "Searching for 'perf budget'..." before the call even completes — perceived TTFT drops by ~100-500ms.

**Why it fits here**: Phase 4.4 baseline was p50 ≈ 9s TTFT-to-answer; this could shave the *perceived* portion meaningfully.

**Cost**: Provider-specific (Gemini supports, Anthropic supports, OpenAI partial). Frontend renderer changes.

**Effort**: 1-2 weeks.

---

## 7. Feedback loops / continuous improvement

### F1. Human feedback collection (already in roadmap §6.5)

**What**: 👍/👎 per turn + free-text. Persisted with turn id, correlatable to AgentRun.

**Why it fits here**: Every other improvement in §5 depends on this signal. Without it, you're flying blind on what users actually find useful.

**Effort**: 2 weeks.

### F2. Online eval with judge model

**What**: Sample N% of production turns, score via LLM judge ([judge.py](../backend_django/origin/search_engine/agent/evals/judge.py) already exists), persist scores. Dashboard alerts on regression.

**Why it fits here**: Today's offline eval (37 cases) catches regressions in the test set but not in production drift. Real users ask different queries.

**Cost**: Sampling job + dashboard + alerting.

**Effort**: 2-3 weeks.

### F3. Bandit-based config selection

**What**: Multi-armed bandit over `{reranker on, rewrite on, critique on}` configs per query type. Routes each query to the historically-best config for its class.

**Why it fits here**: Phase 1-3 measurements showed that each knob helps *some* queries and hurts others. Per-query routing wins both populations.

**Cost**: Query classifier + config router + bandit state.

**Effort**: 3-4 weeks. **Only valuable after F1+F2 exist** — bandits need a reward signal.

---

## 8. Recommended sequencing

This is opinion-shaped, not gospel. Adapt to actual user complaints + product priorities.

### Tier 1 — High value, contained scope (do these first)

> **Status (2026-07-04): Tier 1 complete.** Per-item dispositions,
> measured A/B numbers, and flag flip criteria live in
> [SPOTLIGHT_Q0_Q2_PROGRESS.md](SPOTLIGHT_Q0_Q2_PROGRESS.md) § "Tier 1 +
> Tier 2 completion pass".

| # | Pattern | Why first | Status |
|---|---|---|---|
| B3 | Provider tier split | Cheapest big TTFT fix; per-call model override scaffolding already exists | ✅ shipped flag-gated (api #13; −61% on the compound case vs a pro baseline) |
| E1 | Parallel tool execution | Roadmap-ready; substantial compound-query speedup | ✅ shipped flag-gated (api #14; −24% at parity) |
| C3 | Working memory / context cache | Avoids wasted re-fetches inside a session | ✅ shipped flag-gated (api #15; session tool-result cache) |
| A2 | Hierarchical retrieval | Clean precision-vs-recall fix | ✅ closed on measurement (api #16 — the agent path already recovers adjacent context; regression cases stand guard) |
| F1 | Human feedback (👍/👎) | Unlocks all of §F | ✅ completed on the main surface (frontend #15 — Spotlight had no thumbs and dropped run_id) |

### Tier 2 — Higher investment, transformative

> **Status (2026-07-04): Tier 2 complete** (same log as above; B1 was
> closed on measurement back in Q2.2 — completeness already 1.00).

| # | Pattern | Why | Status |
|---|---|---|---|
| B1 | Plan-then-execute (with simple/compound classifier) | Real architectural answer to compound queries; the path the roadmap §3.3 measurement pointed toward | ✅ closed on measurement (reactive loop completeness=1.00; eval stands guard) |
| C1 | Vector memory of past conversations | Long-conversation users benefit massively; pairs with the History feature | ✅ completed (api #12 — index-on-completion + the `started_at`-window bug fix) |
| A1 | GraphRAG | The place your structured workspace data finally pays off | ✅ extended (api #17 multi-hop default 2 + direction provenance; #18 membership tools; vector-only entry measured blocked on RRF's rank flattening — red case stands) |
| D2 | Cross-encoder + score fusion | Only retrieval path that's measured net-positive on paraphrase without exact-phrase regression | ✅ done (Q2.1, enabled) |
| D5 | Natural-prose inline citations | Reclaims claim-level attribution we gave up by switching to chips-only; gated on F1 feedback to measure win | ✅ completed (api #9/#11 + frontend #14 — emission, rendering, adoption metric, nullable prose-faithfulness judge axis on the live F2 sampler) |

### Tier 3 — Speculative, expensive, defer

| # | Pattern | Why defer |
|---|---|---|
| A3 | ColBERT / multi-vector | 10× index size; needs model deploy; state-of-the-art but heavy |
| D4 | RLHF / fine-tuning | 8-12 weeks; needs F1+ data first |
| B6 | Tree-of-Thoughts | Empirically rare net-positive in production |
| B2 | Multi-agent | Anthropic and others recommend against unless you really need it |

---

## 9. What NOT to rush into

**Multi-agent for its own sake (B2).** The empirical record is mixed; Anthropic's "Building Effective Agents" explicitly warns against it for most use cases. Start with B1 (plan-then-execute) which gets you most of the benefit (narrow concerns, parallel execution) without the coordination tax.

**LangGraph as a runtime (vs as a pattern).** The *pattern* (DAG of LLM nodes with state) is useful. The *runtime* (LangGraph the library) couples you to LangChain conventions and a particular state model. Build a small planner in plain Python first; only adopt LangGraph if you find yourself reinventing it.

**Replacing the function-calling API.** Provider APIs are converging on a similar shape. Custom protocols save short-term effort but cost long-term flexibility (can't swap providers, can't use new provider features).

**Vector DB swap-out.** OpenSearch's hybrid story (BM25 + kNN + filtering + reranking + analyzers) is genuinely good for workspace data with ACL. The Pinecone / Weaviate / Qdrant grass isn't greener — each has gaps OpenSearch covers (full-text + filters + analyzers in one query). Migrate only if you hit a specific limit, not because vector DBs are trendy.

**Premature personalization.** C4 (user profile memory) sounds great but is a privacy + data-minimisation surface. Start with simple session memory (C3) first.

---

## 7b. Honest disclaimer

The patterns above are summarised from published research, industry blogs, and personal calibration on what's been shipping at production scale. Three caveats worth taking seriously:

1. **The empirical literature is noisy.** Many of these papers test on academic benchmarks (HotpotQA, BEIR) that may not predict performance on your specific workspace data. Always A/B-evaluate before commit.

2. **Architectural changes have second-order effects.** GraphRAG sounds great until your ingestion takes 6 hours per workspace update. ColBERT's 10× index size sounds OK until your OpenSearch costs jump 10×. Effort estimates above are *minimum* — real numbers are often 1.5-2× higher.

3. **The current architecture is already good.** Multiple measurements in this session (Phase 1.2 representation floor, 2.1 LLM reranker, 2.2 cross-encoder, 3.2 self-critique, 3.3 decomposition) found that proposed improvements *didn't* move metrics meaningfully on the current suite. The right next step is often "build the eval that would actually show this difference", not "build the change".

The single piece of advice that's most reliable: **measure before you build.** [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md) §0 (Foundations) is what makes everything else measurable — keep growing the eval suite, keep the judge running, keep `agent_eval_compare` ready. Then every change becomes "shipped delta = +X" instead of "felt better in my head".

---

## 10. Further reading

### Foundational papers

- **GraphRAG** — Edge, Trinh et al. "From Local to Global: A Graph RAG Approach to Query-Focused Summarization" (2024). <https://arxiv.org/abs/2404.16130>
- **Self-RAG** — Asai et al. "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection" (2023). <https://arxiv.org/abs/2310.11511>
- **Reflexion** — Shinn et al. "Reflexion: Language Agents with Verbal Reinforcement Learning" (2023). <https://arxiv.org/abs/2303.11366>
- **CoVe** — Dhuliawala et al. "Chain-of-Verification Reduces Hallucination in Large Language Models" (2023). <https://arxiv.org/abs/2309.11495>
- **ColBERT** — Khattab & Zaharia (2020); ColBERTv2 (2022). <https://github.com/stanford-futuredata/ColBERT>
- **Tree-of-Thoughts** — Yao et al. 2023. <https://arxiv.org/abs/2305.10601>

### Frameworks worth knowing (even if you don't adopt them)

- **LangGraph** — Stateful DAG-based agent runtime. <https://github.com/langchain-ai/langgraph>
- **DSPy** — Programmatic prompting + compiler. <https://github.com/stanfordnlp/dspy>
- **MemGPT / Letta** — Memory-as-a-tool agent architecture. <https://github.com/letta-ai/letta>
- **AutoGen** — Multi-agent conversation framework. <https://github.com/microsoft/autogen>
- **CrewAI** — Role-based multi-agent. <https://github.com/joaomdmoura/crewAI>

### Production-shipped agent writing (calibrating what actually works)

- **Anthropic — "Building effective agents"** (Dec 2024). <https://www.anthropic.com/research/building-effective-agents> — The single most pragmatic essay on what to build vs avoid. Read this first.
- **Cognition (Devin) — "Don't build multi-agents"** (Jun 2024). <https://cognition.ai/blog/dont-build-multi-agents> — Field report from a team that tried multi-agent and pulled back.
- **LangChain — "In-the-loop" patterns** — Various posts on plan-execute, agent supervision.

### Internal cross-references

- Current state: [SPOTLIGHT_ARCHITECTURE.md](SPOTLIGHT_ARCHITECTURE.md)
- Concrete tuning tasks: [SPOTLIGHT_OPTIMIZATION_ROADMAP.md](SPOTLIGHT_OPTIMIZATION_ROADMAP.md)
- Hybrid search internals: [appendix_opensearch_hybrid_search_guide.md](appendix_opensearch_hybrid_search_guide.md)
- Phase-by-phase implementation: [04_spotlight_agentic_ai_implementation.md](04_spotlight_agentic_ai_implementation.md) → [14_agent_phase13_14_implementation.md](14_agent_phase13_14_implementation.md)
