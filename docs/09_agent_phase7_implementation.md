# Agentic AI — Phase 7: Write-Tool Approval Protocol

Companion to [`08_agent_phase6_implementation.md`](./08_agent_phase6_implementation.md). That doc covers Phase 6 (RAG quality: retrieval evals, freshness, dedup, reranker). This doc describes Phase 7: implementing the full approve/reject loop for write tools, plus the first write tool — `create_task`.

---

## 1. What was built

### A. The approve/resume protocol

When the model invokes a tool flagged `requires_approval=True`, the agent loop no longer errors. Instead:

```
/api/v2/agent/ask/
  ↓
  controller hits create_task(...) proposal
  ↓
  emit: {"type": "tool_call_pending_approval",
         "step": N, "tool_name": "create_task",
         "arguments": {...},
         "approval_token": "<uuid>",
         "run_id": "<uuid>"}
  ↓
  AgentRun.status = "awaiting_approval"
  AgentRun.pending_approval_token = <uuid>
  stream closes (loop is paused, not terminated)

User sees Approve / Reject card in Spotlight.

/api/v2/agent/decide/  {run_id, approval_token, decision}
  ↓
  validate token (one-shot: cleared before resume)
  ↓
  resume_agent(run, decision, ctx, emit)
    ↓
    _rebuild_messages(run)   ← walks AgentStep rows
    ↓
    approve → execute tool → emit tool_call_start + result
    reject  → inject error  → emit tool_call_start + error
    ↓
    continue _drive_loop from step_index + 1
    ↓
  stream resumes → answer_delta ... done
```

The server is **stateless across the pause** — conversation history is reconstructed from `AgentStep` rows on the `/decide/` call. No in-memory state, no session affinity required.

### B. `create_task` — the first write tool

Creates a new `TaskMaster` row under a specified project. ACL enforced at call time: requesting user must be a project member (same check as `fetch_task`).

```
create_task(
    title,
    project_id,
    content_text?,   # optional plain text body
    priority?,       # "Low" | "Normal" | "High" | "Critical"
    effort_level?,   # "Low" | "Medium" | "High" | "Extensive"
    due_date?,       # ISO 8601 date string
)
```

Content is wrapped into the minimal BlockNote document shape (`[{"type":"paragraph","content":[{"type":"text","text":"..."}]}]`) so the task body is natively parseable by `extract_text()` when the task is later indexed.

### C. Frontend approval card

When the NDJSON stream emits `tool_call_pending_approval`, the Spotlight answer panel shows an inline card with the proposed tool name + arguments and Approve / Reject buttons:

```
✓ Searched knowledge base — 3 matches
⚠ awaiting your approval: create_task
┌─────────────────────────────────────────┐
│ APPROVAL REQUIRED: create_task          │
│ title: Phase 7 smoke test               │
│ project_id: 1                           │
│ [Approve]  [Reject]                     │
└─────────────────────────────────────────┘
```

Clicking Approve calls `decideAgent({runId, approvalToken, decision:"approve", ...})`, which opens a new NDJSON stream against `/decide/`. The resumed events — `tool_call_start`, `tool_call_result`, `answer_delta`, `done` — are dispatched through the same handlers as the original stream. The user sees one continuous answer panel.

---

## 2. Code layout

### New files

```
backend_django/origin/search_engine/
├── agent/tools/
│   └── create_task.py                           # NEW — first write tool
└── migrations/
    └── 0003_agentrun_pending_approval_token.py  # NEW
```

### Modified files

| File | Change |
|---|---|
| `origin/search_engine/models.py` | `AgentRun` gains `pending_approval_token` (UUIDField, nullable) and two new status values: `awaiting_approval`, `rejected`. |
| `origin/search_engine/agent/controller.py` | Full refactor: `run_agent` returns `None` or a pause descriptor. New `resume_agent(run, decision, ctx, emit)`. Shared `_drive_loop`. New `_rebuild_messages(run)`. `_persist_step` now returns the saved row. `PENDING_APPROVAL_MARKER = "awaiting_approval"` constant. |
| `origin/search_engine/agent_views.py` | New `AgentDecideView` at `POST /api/v2/agent/decide/`. Shared `_stream_ndjson` adapter handles both endpoints. Token validated and consumed before resume. |
| `origin/search_engine/agent/tools/__init__.py` | Imports and registers `CREATE_TASK`. |
| `origin/search_engine/agent/prompts.py` | Lists 5 tools (4 read-only + `create_task`). New rules govern write-tool usage and `user_rejected` handling. |
| `origin/search_engine/urls.py` | `/api/v2/agent/decide/` route. |
| `frontend/.../services/agentApi.ts` | `PendingApprovalPayload` type; `AgentEvent` union extended; `decideAgent()` function; shared `runNdjsonStream` consumer used by both `askAgentStream` and `decideAgent`. |
| `frontend/.../features/spotlight/useSpotlight.ts` | `AskState.pendingApproval`; `onApprove`/`onReject` exposed; `buildStreamHandlers(askedQuery)` shared factory; `decide(decision)` callback. |
| `frontend/.../features/spotlight/SpotlightOverlay.tsx` | `ApprovalCard` component; "awaiting your approval" header indicator; `hasContent` includes pending approval. |
| `frontend/.../App.tsx` | `onApprove` and `onReject` props threaded through to `SpotlightOverlay`. |

---

## 3. NDJSON protocol — Phase 7 addition

One new event type emitted only from `/ask/` (not `/decide/`):

| Event | Payload | Meaning |
|---|---|---|
| `tool_call_pending_approval` | `{step, tool_name, arguments, approval_token, run_id}` | Agent wants to run a write tool. Loop is paused. The frontend stores `approval_token` + `run_id` and shows the Approve/Reject card. |

All existing event types (`tool_call_start`, `tool_call_result`, `tool_call_error`, `sources`, `answer_delta`, `done`, `error`) are emitted unchanged from both `/ask/` and `/decide/`.

The `/decide/` stream emits:

1. `tool_call_start` — same step/tool_name as the original pending event
2. `tool_call_result` or `tool_call_error` — depending on execution outcome or rejection
3. `answer_delta` × N → `done` — the model's final answer

---

## 4. The state model

### Why stateless reconstruction

The most natural implementation would hold the in-progress `messages` list in memory between `/ask/` and `/decide/`. This is fragile: it breaks with multiple workers, restarts, or network reconnects. Instead, the controller persists enough in `AgentStep` rows to fully reconstruct the conversation.

### How `_rebuild_messages` works

Walk `AgentStep` rows for `run` ordered by `(step_index, step_id)`:

| Row shape | Reconstructed as |
|---|---|
| `answer_text` set, no `tool_name` | `AgentMessage(role="assistant", text=answer_text)` |
| `tool_name` set, `result_json` set | assistant function-call + tool-response turn |
| `tool_name` set, `error` set | assistant function-call + tool-response with `{"error": ...}` |
| `summary == "awaiting_approval"`, no result, no error | **pending step** — returned to caller, NOT replayed into messages |
| no `tool_name`, no `answer_text` | skip (bookkeeping rows: `step_cap`, `empty_response`) |

Stop once the pending step is found — nothing after it belongs in the pre-decision history.

### Approval token lifecycle

1. Controller generates a fresh UUID and emits it with `tool_call_pending_approval`.
2. View stores it on `AgentRun.pending_approval_token` and sets `status = "awaiting_approval"`.
3. `/decide/` validates: `str(run.pending_approval_token) == approval_token`.
4. **Before calling `resume_agent`**: clear the token and set `status = "running"`. This ensures concurrent decide requests get a 409 (`run is not awaiting approval`) rather than a double-execute.

---

## 5. Design decisions

| Decision | Rationale |
|---|---|
| Stateless reconstruction | Works with multiple workers; survives restarts; simpler than distributed state. |
| One-shot token | Prevents replay attacks and double-executes. Token is consumed before resume, not after. |
| `run_id` in the pause event | Frontend needs it to call `/decide/`. Including it in the NDJSON event keeps the protocol self-contained — the frontend doesn't need a separate channel to learn the run_id. |
| Resume stream reuses same handlers | `decideAgent` uses the same `buildStreamHandlers(askedQuery)` as `askAgentStream`. The resumed `tool_call_start` is deduped at the `useSpotlight` level so the UI shows one unified row transitioning from pending → done/error. |
| `create_task` writes directly on approve | The approval IS the gate. Once the user approves, there's no separate "draft" step. The task is created in the DB by the tool's `_run`. |
| Resume sets `status = "running"` before execute | If `resume_agent` raises mid-stream, the run ends up in `"error"` state instead of stuck in `"awaiting_approval"`. |
| Loop can pause again | If the resumed loop encounters a second write tool, it returns another pause descriptor and the same protocol repeats. Currently no chained write tools exist, but the design handles them. |

---

## 6. Settings reference

No new `SEARCH_ENGINE` settings keys in Phase 7. All keys from Phases 1–6 carry over unchanged.

---

## 7. Quick verification

### Backend protocol smoke test

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.models import AgentRun
from origin.search_engine.agent.controller import run_agent, resume_agent
from origin.search_engine.agent.tools import ToolContext

team_id = '<your-team-uuid>'
user_id = '<your-user-uuid>'
ctx = ToolContext(team_id=team_id, user_id=user_id)

# 1. Ask — should pause on create_task
run = AgentRun.objects.create(team_id=team_id, user_id=user_id,
                              query='Create a task in project 1 titled Test')
events = []
pause = run_agent(run.query, ctx, events.append, run_id=run.run_id)
print('Paused:', bool(pause), '| tool:', pause['tool_name'] if pause else None)

# 2. Reject — no actual write
run.status = 'awaiting_approval'
run.pending_approval_token = pause['approval_token']
run.save(update_fields=['status', 'pending_approval_token'])
run.refresh_from_db()

events2 = []
resume_agent(run, 'reject', ctx, events2.append)
ans = ''.join(e.get('text','') for e in events2 if e.get('type')=='answer_delta')
print('Reject answer:', ans[:100])
"
```

### HTTP-level end-to-end

```bash
JWT=<your-jwt>
TEAM=<your-team-uuid>

# /ask/ — should return a tool_call_pending_approval event
curl -sN -X POST http://localhost:8890/api/v2/agent/ask/ \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"Create a task in project 1 titled Smoke test\",\"team_id\":\"$TEAM\"}" \
  > /tmp/ask.ndjson

RUN_ID=$(cat /tmp/ask.ndjson | jq -r 'select(.type=="tool_call_pending_approval").run_id')
TOKEN=$(cat /tmp/ask.ndjson | jq -r 'select(.type=="tool_call_pending_approval").approval_token')

# /decide/ approve — creates the real task
curl -sN -X POST http://localhost:8890/api/v2/agent/decide/ \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d "{\"run_id\":\"$RUN_ID\",\"approval_token\":\"$TOKEN\",\"decision\":\"approve\"}" \
  | jq -c '{type, tool_name, summary}'
```

Expected output: `tool_call_start` → `tool_call_result` (summary: "Created task #N: Smoke test") → `answer_delta` × N → `done`.

### Behavior regression check

```bash
docker exec -w /home/django python python manage.py agent_eval --no-color
```

Expected: 18/18. `create_task` is in the registry but none of the behavior cases ask to create a task, so no regressions.

---

## 8. Eval results

| Suite | Before Phase 7 | After Phase 7 |
|---|---|---|
| Behavior (18 cases, Gemini) | 18/18 | **18/18** — no regression |
| Retrieval (13 cases) | 12/13 | 12/13 — unrelated to Phase 7 |

No new eval cases were added for the approval flow in Phase 7. Testing was done through direct controller calls and HTTP-level smoke tests (§7 above).

---

## 9. Known limitations / non-goals

| Item | Status | Notes |
|---|---|---|
| Conversation memory | Deferred (Phase 8) | Each run is still one-shot. The approval round-trip doesn't change this; the resumed loop still runs in the same context window. |
| More write tools | Future | `create_task` is the only write tool so far. The protocol is designed to support any number: register with `requires_approval=True` and the rest is automatic. |
| Abandoned runs | Open | If the user closes Spotlight after a pause, the run stays in `awaiting_approval` forever. A TTL cleanup command (e.g. `manage.py expire_approvals --older-than-minutes 30`) should be added. |
| Double-click protection on Approve | Open | The server's one-shot token consumption handles concurrent requests correctly (second request gets 409); the frontend could additionally disable buttons after first click for a cleaner UX. |
| Per-tool approval policies | Deferred | Currently a binary flag. Future: finer-grained policies (e.g. "approve once per session", "auto-approve in dev mode", "require a second factor"). |
| Streaming approval args preview | Deferred | The approval card appears only after the stream pauses — args are already complete at that point. If the model ever streams a long `content_text` incrementally, consider rendering the card as soon as the `tool_call_pending_approval` event arrives rather than buffering. |
| Provider abstraction for write tools | N/A | Write tools are pure ORM — they don't call the LLM. The provider abstraction from Phase 5 is irrelevant here. |
