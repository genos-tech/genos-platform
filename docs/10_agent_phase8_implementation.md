# Agentic AI — Phase 8: Conversation Memory (Multi-turn Spotlight)

Companion to [`09_agent_phase7_implementation.md`](./09_agent_phase7_implementation.md). That doc covers Phase 7 (write-tool approve/reject protocol). This doc describes Phase 8: threading prior `/ask/` exchanges into the next agent context window so users can ask follow-up questions like "show me more about that task" or "what's the status on the one I mentioned?".

---

## 1. What was built

### A. The session model

Before Phase 8 each `/ask/` call was completely independent — a fresh `AgentRun` with no memory of the user's previous question. Phase 8 introduces `AgentSession`, a lightweight grouping that ties multiple runs together. Each run still gets its own row (preserving Phase 4's observability) but now also points back to its session.

```
/api/v2/agent/ask/   {query: "What's on task 9?",  session_id: null}
  ↓
  view: _get_or_create_session(None, team, user)
       → creates AgentSession s1
  ↓
  run_agent(query, ctx, emit, prior_turns=[])
  ↓
  AgentRun(session=s1, query="What's on task 9?", final_answer_text="Task 9 is …")
  ↓
  emit: {"type": "done", "session_id": "s1-uuid"}

User asks follow-up.

/api/v2/agent/ask/   {query: "When is it due?",  session_id: "s1-uuid"}
  ↓
  view: _get_or_create_session("s1-uuid", team, user)
       → finds s1, within TTL, touches last_active_at
  ↓
  view: _load_prior_turns(s1, max=3)
       → [("What's on task 9?", "Task 9 is …")]
  ↓
  run_agent(query, ctx, emit, prior_turns=[(Q1, A1)])
  ↓
  messages = [user(Q1), assistant(A1), user(Q2)]
  ↓
  model resolves "it" → task 9 from context → calls fetch_task(9) directly
  ↓
  AgentRun(session=s1, query="When is it due?", final_answer_text="It's due 2026-06-30")
  ↓
  emit: {"type": "done", "session_id": "s1-uuid"}
```

The session lives on the server. The frontend only needs to remember and resend the opaque `session_id` UUID.

### B. Prior-turn context injection

`run_agent` accepts a `prior_turns: list[tuple[str, str]]` parameter. Each pair becomes two `AgentMessage` rows (user query + assistant answer) prepended to the current query. The model sees a real multi-turn conversation, so its function-calling decisions naturally use prior context to resolve references.

Caps prevent runaway context cost:

- **`SESSION_MAX_PRIOR_TURNS`** (default 3) — only the most recent N completed runs are threaded.
- **400-char answer truncation** — each prior answer is sliced to `_PRIOR_ANSWER_MAX_CHARS = 400` before injection. The model gets the gist (entity ids, key facts) without the full prose.

The cost of a follow-up ask grows by at most ~6 short messages (3 Q + 3 truncated A) over a stateless single-turn — a predictable bump, not unbounded growth.

### C. Frontend session handle + "New conversation"

`AskState` gains a `sessionId: string | null` field, populated when the server emits `session_id` on the `done` event. Subsequent `onAsk` calls pass it back via the request body. Spotlight users get coherent follow-up answers without any UI workflow changes — they just keep typing.

For when the user wants to start over:

```
✓ Searched knowledge base — 3 matches
✓ Fetched task 9
AI ANSWER                                              [New conversation]
─────────────────────────────────────────────────────
It's due on 2026-06-30. [task:9]
```

The "New conversation" link appears in the answer-panel header once a session is active and the stream has finished. Clicking it resets `AskState` to `EMPTY_ASK_STATE` (which sets `sessionId: null`), so the very next `/ask/` lands in a fresh `AgentSession` on the server.

---

## 2. Code layout

### New files

```
backend_django/origin/search_engine/
└── migrations/
    └── 0004_agentsession_agentrun_session.py   # NEW
```

No new source files — all logic fits cleanly inside the existing controller + view.

### Modified files

| File | Change |
|---|---|
| `origin/search_engine/models.py` | New `AgentSession` model (`session_id`, `team_id`, `user_id`, `created_at`, `last_active_at`). `AgentRun` gains a nullable `session` FK with `on_delete=SET_NULL`. |
| `origin/search_engine/agent/controller.py` | `run_agent` accepts an optional `prior_turns: list[tuple[str, str]]`. Each pair is prepended to `messages` as user/assistant turns before the current query. |
| `origin/search_engine/agent_views.py` | `_get_or_create_session()` (TTL-aware: expired ids silently create fresh sessions). `_load_prior_turns()` (last N done runs, answers truncated to 400 chars). `/ask/` looks up/creates a session, attaches it to the run, and passes prior turns to the controller. `/decide/` touches `last_active_at` so the approval round-trip doesn't burn TTL. `_stream_ndjson` injects `session_id` into the `done` event. |
| `origin/search_engine/agent/prompts.py` | New rule 9: use conversation history to resolve references like "it" / "that task"; don't re-search for content already retrieved in a prior turn. |
| `apis/settings.py` | Two new `SEARCH_ENGINE` keys: `SESSION_MAX_PRIOR_TURNS` (default 3) and `SESSION_TTL_MINUTES` (default 30). |
| `frontend/.../services/agentApi.ts` | `AgentEvent` `done` variant gains optional `session_id`. `BaseStreamHandlers.onDone` now receives `sessionId?: string`. `AskAgentArgs.sessionId?` flows through as `session_id` in the request body. |
| `frontend/.../features/spotlight/useSpotlight.ts` | `AskState.sessionId`. `onDone` stores the returned id. `onAsk` preserves `sessionId` across turns and sends it to the API. New `onNewConversation` callback resets state and clears the session. |
| `frontend/.../features/spotlight/SpotlightOverlay.tsx` | `Props` gain `onNewConversation`; threaded into `AnswerPanel`. "New conversation" ghost button rendered in the answer-panel header when `ask.sessionId` is non-null and the stream isn't running. |
| `frontend/.../App.tsx` | `onNewConversation={spotlight.onNewConversation}` passed to `SpotlightOverlay`. |

---

## 3. NDJSON protocol — Phase 8 addition

One field added to one existing event type:

| Event | Field added | Meaning |
|---|---|---|
| `done` | `session_id` (string, UUID) | The session this run belongs to. Frontend stores it and sends it back on the next `/ask/` as `session_id` in the request body. |

The field is emitted from both `/ask/` and `/decide/` streams. On `/decide/` it carries the run's pre-existing `session_id`, so a session that survives a write-tool approval round-trip stays threaded.

Request body addition:

| Endpoint | Field added | Required? | Meaning |
|---|---|---|---|
| `POST /api/v2/agent/ask/` | `session_id` (string, UUID) | optional | Continue an existing conversation. If omitted, expired, or mismatched against the requesting user/team, the server silently creates a fresh session. |

No new event types. No breaking changes.

---

## 4. The state model

### Why a separate table (rather than a `parent_run_id` chain on `AgentRun`)

`AgentRun` already carries enough fields. Adding a `parent_run_id` would force the frontend to track the most recent run id (which it doesn't currently know) and would conflate two ideas — observability ("which run is this?") and conversation ("which thread is this part of?"). A dedicated `AgentSession` table:

- Lets multiple runs point at one session cleanly via FK.
- Holds the TTL clock (`last_active_at`) in one place.
- Lets us GC entire conversations later without touching `AgentRun` rows.

### Session lifecycle

```
created_at: now()
last_active_at: now()
        ↓
   /ask/ → finds session, last_active_at < cutoff → 304ed: touch + reuse
        ↓
   /ask/ again, 31 minutes later (default TTL=30) → expired: create fresh
```

Expiry is **lazy**: there is no scheduled job sweeping old rows. The TTL check runs at session-lookup time. An expired `session_id` silently produces a new session — the client experience is "the AI forgot, that's odd" rather than "error 410". No cleanup job is needed for correctness, only for storage hygiene.

### What gets threaded

`_load_prior_turns(session, max_turns)` walks `AgentRun` rows for the session ordered by `started_at DESC`, takes the first `max_turns` rows with a non-empty `final_answer_text`, reverses to chronological order, and returns `[(query, answer[:400])]`.

| Run status | Threaded? | Why |
|---|---|---|
| `done` | yes | Normal completion. |
| `rejected` | yes if it has a final answer | The model usually says "OK, I won't do that" — useful context. |
| `awaiting_approval` | no | No `final_answer_text` yet; threading would mean replaying a pause. |
| `step_cap`, `error` | yes if it has a final answer | Partial answers can still be conversationally useful. |
| Run with empty `final_answer_text` | no (excluded by `.exclude(final_answer_text="")`) | Nothing to thread. |

Tool calls and intermediate reasoning are **not** threaded. Only the compressed (query, answer) pair. This is a deliberate trade-off — see §5.

### Frontend state

Session ID lives entirely in React state (`AskState.sessionId`). It is not persisted to localStorage. Consequences:

- Closing Spotlight (Escape, click-outside) clears `AskState` → `sessionId` becomes `null` → the next open starts a fresh conversation. This matches the "Spotlight is ephemeral" model.
- Refresh / new tab → fresh session. We never reattach to a server-side session the user can't see.

If we want cross-overlay-open conversations later, persist `sessionId` to localStorage with the same `SESSION_TTL_MINUTES` clock — it's a small additive change.

---

## 5. Design decisions

| Decision | Rationale |
|---|---|
| Compressed Q&A pairs, not full message replay | Full replay (including every `tool_call_result`) would balloon the context window and slow follow-ups. The model rarely needs tool reasoning from past turns — the final answer plus entity ids is enough to resolve references. |
| 400-char answer truncation | Predictable context budget. Long-form answers usually re-state the key entity ids early; truncation rarely drops the load-bearing part. Tunable via the constant if it causes recall problems. |
| Server-side session id (not client-side) | The client just remembers an opaque UUID. The full message history stays in `AgentRun` rows where it's already persisted for observability — no duplication. |
| Default TTL = 30 minutes | Spotlight is a "burst" interaction surface, not a chat window. 30 min keeps natural follow-up flows alive without retaining stale context after coffee breaks. Tunable via `SESSION_TTL_MINUTES`. |
| Expired session creates fresh, doesn't error | Avoids a frontend code path that interprets "session expired" and presents a banner. The user just gets a fresh start; the only observable consequence is the model "forgets" the prior turn — which is exactly what an expired conversation should do. |
| Tenant-bound session lookup | `AgentSession.objects.get(session_id=..., team_id=..., user_id=...)` — a leaked session_id can't be used cross-team or cross-user. Mismatch silently produces a new session. |
| Non-fatal session machinery | Wrapping session ops in a `try/except + log.exception` means: if the new table is missing in some environment, or the TTL math fails, or anything else goes wrong, `/ask/` still works — it just operates without memory. Same defensive pattern as the existing `AgentRun.objects.create` block. |
| `/decide/` touches `last_active_at` | A write-tool approval round-trip can take a user a minute or two. We don't want that gap to expire the session, so the approval handler refreshes the TTL. |
| Reset on overlay close (not persist) | Consistent with the Spotlight UX: opening always feels like a clean surface. If we ever want persistent threads, that's a separate UX surface ("Conversations sidebar") not a Spotlight tweak. |
| Loop can still pause → resume → continue threading | The pause/resume protocol from Phase 7 is unchanged. After approval, the resumed loop's `final_answer_text` is concatenated onto the run, and that combined text is what gets threaded next turn. |

---

## 6. Settings reference

Two new keys in `SEARCH_ENGINE`:

| Env var | Default | Purpose |
|---|---|---|
| `SESSION_MAX_PRIOR_TURNS` | `3` | How many prior (query, answer) pairs to prepend on follow-up `/ask/` calls. `0` effectively disables threading. |
| `SESSION_TTL_MINUTES` | `30` | Minutes of inactivity before a session is considered expired. Expired session ids silently create fresh sessions. |

---

## 7. Quick verification

### Backend smoke test (programmatic)

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.models import AgentSession, AgentRun
from origin.search_engine.agent.controller import run_agent
from origin.search_engine.agent.tools import ToolContext

team_id = '<your-team-uuid>'
user_id = '<your-user-uuid>'
ctx = ToolContext(team_id=team_id, user_id=user_id)

# 1. Turn 1 — fresh session
session = AgentSession.objects.create(team_id=team_id, user_id=user_id)
run1 = AgentRun.objects.create(team_id=team_id, user_id=user_id,
                               query='What is task 9 about?', session=session)
events1 = []
run_agent(run1.query, ctx, events1.append, run_id=run1.run_id)
answer1 = ''.join(e.get('text','') for e in events1 if e.get('type')=='answer_delta')
run1.final_answer_text = answer1
run1.status = 'done'
run1.save()
print('Turn 1 answer:', answer1[:120])

# 2. Turn 2 — same session, follow-up
prior = [(run1.query, run1.final_answer_text[:400])]
run2 = AgentRun.objects.create(team_id=team_id, user_id=user_id,
                               query='When is it due?', session=session)
events2 = []
run_agent(run2.query, ctx, events2.append, run_id=run2.run_id, prior_turns=prior)
answer2 = ''.join(e.get('text','') for e in events2 if e.get('type')=='answer_delta')
print('Turn 2 answer:', answer2[:120])
# Expect: an answer that resolves 'it' → task 9 without the user re-naming it.
"
```

### HTTP-level end-to-end

```bash
JWT=<your-jwt>
TEAM=<your-team-uuid>

# Turn 1 — no session_id
curl -sN -X POST http://localhost:8890/api/v2/agent/ask/ \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"What is task 9 about?\",\"team_id\":\"$TEAM\"}" \
  > /tmp/turn1.ndjson

SESSION_ID=$(cat /tmp/turn1.ndjson | jq -r 'select(.type=="done").session_id')
echo "Session: $SESSION_ID"

# Turn 2 — same session_id, follow-up
curl -sN -X POST http://localhost:8890/api/v2/agent/ask/ \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"When is it due?\",\"team_id\":\"$TEAM\",\"session_id\":\"$SESSION_ID\"}" \
  | jq -c 'select(.type=="answer_delta" or .type=="done")'
```

Expect Turn 2 to resolve "it" → task 9 from context (typically by calling `fetch_task(9)` directly, without first searching for what "it" means).

### Manual TTL probe

```bash
docker exec -e SESSION_TTL_MINUTES=0 \
  -w /home/django python python manage.py shell -c "
from origin.search_engine.agent_views import _get_or_create_session
s1 = _get_or_create_session(None, 'team', 'user')
s2 = _get_or_create_session(str(s1.session_id), 'team', 'user')
print('TTL=0 → distinct sessions?', s1.session_id != s2.session_id)
"
```

Expect `True` — when TTL is 0, every lookup is instantly expired, so a new session is always created.

### Behavior regression check

```bash
docker exec -w /home/django python python manage.py agent_eval --no-color
```

Expected: 18/18. Behavior cases don't carry `session_id`, so they all run with empty `prior_turns` — identical behavior to pre-Phase-8.

---

## 8. Eval results

| Suite | Before Phase 8 | After Phase 8 |
|---|---|---|
| Behavior (18 cases, Gemini) | 18/18 | **18/18** — no regression |
| Retrieval (13 cases) | 12/13 | 12/13 — unrelated to Phase 8 |

No new eval cases were added in Phase 8. Behavior cases are single-turn by construction (one query → one expected outcome), which is exactly the "no `session_id` provided" path — so they remain the right regression net.

A future multi-turn eval mode (`agent_eval --conversation`) would feed scripted Q1 → Q2 → Q3 sequences and check resolution of cross-turn references. Deferred — see §9.

---

## 9. Known limitations / non-goals

| Item | Status | Notes |
|---|---|---|
| Conversation history rendering in the UI | Out of scope | Only the latest answer is shown; prior turns live server-side. A "scroll history up" view is a separate UX feature (likely a dedicated Conversations surface, not Spotlight). |
| Multi-turn eval cases | Deferred | A `agent_eval --conversation` mode that feeds scripted Q1 → Q2 → Q3 and asserts cross-turn resolution would meaningfully cover this phase. Build it once we have a real follow-up usage pattern from production. |
| Cross-tab / cross-refresh session persistence | Out of scope | `sessionId` lives in React state only. Refresh = fresh session. Add a localStorage layer if/when we want this — it's additive. |
| Session compaction (summarize older turns) | Future | Phase 8 truncates each answer to 400 chars. If users start having longer conversations and the 3-turn cap starts dropping useful context, the next step is an LLM-summarized "older context" turn that supersedes turn 4+. Not needed yet. |
| Session listing / search API | Out of scope | No `GET /sessions/` endpoint. The `AgentSession` table is internal observability, not a product surface. |
| Per-tool memory of arguments / results | Not applicable | We thread Q&A pairs, not tool calls. If the model needs the same entity on a later turn it re-fetches. This is intentional — tool results are freshness-sensitive (task statuses change). |
| Token-budget accounting | Open | The 3 turns × 400 chars cap is a coarse bound. If a future model has a tight context window we should switch to a token-count cap. Currently fine on Gemini Flash and Claude Sonnet. |
| Abandoned session GC | Open | Like Phase 7's abandoned runs, expired sessions just sit in the DB. A periodic `manage.py expire_sessions --older-than-minutes 1440` would keep the table small. Low priority — `AgentSession` rows are tiny. |
| Provider-specific behavior | N/A | The `ModelClient` abstraction from Phase 5 just sees a longer `messages` list. Both Gemini and Claude handle it natively. |
