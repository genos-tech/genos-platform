# Agentic AI — Phase 11: Write-Tool Surface Expansion

Companion to [`12_agent_phase10_implementation.md`](./12_agent_phase10_implementation.md). That doc covers Phase 10 (LLM query rewriting before retrieval). This doc describes Phase 11: expanding the agent's write-tool surface from one tool (`create_task`) to four, by adding `update_task`, `add_comment`, and `create_note`. Each new tool plugs into the Phase 7 approval-resume protocol exactly like `create_task` did — no controller or wire changes required.

---

## 1. What was built

### A. Three new write tools

Phase 7 shipped the approve/reject machinery and one write tool to prove it (`create_task`). Phase 11 takes the obvious next step: enough tools that the agent can actually *maintain* the workspace, not just file new tasks. Three additions, all flagged `requires_approval=True`:

```
create_task   — file a new task          (Phase 7)
update_task   — edit an existing task    ← Phase 11
add_comment   — comment on a task        ← Phase 11
create_note   — file a new note          ← Phase 11
```

Each one re-uses the existing pause/resume protocol: model proposes args → controller emits `tool_call_pending_approval` → user sees an Approve/Reject card → `/decide/` resumes the loop. Zero changes to the controller, the NDJSON event vocabulary, or the frontend approval card.

### B. `update_task` — partial-update an existing task

Most workspace edits are *patches* — change the status, bump priority, fix a due date. `update_task` accepts any subset of `title`, `content_text`, `status`, `priority`, `effort_level`, `due_date` and writes only the supplied fields:

```
User: "Mark task 9 as WIP and bump priority to High."

Agent:
  1. fetch_task(9)                       — read current state
  2. propose update_task(9, status="WIP", priority="High")
  3. [pending approval]
  4. user approves → applies both fields
  5. "Updated task #9: status, priority"
```

The "fetch first" step is encouraged in the system prompt — without it the model can't tell whether its proposal is a no-op or a meaningful change. `update_task` itself also short-circuits no-ops: if every supplied field already matches the current value, the tool returns `changed_fields: []` and never touches the DB.

Clearing a due date uses the empty-string sentinel: `due_date: ""` → `NULL`. Omitting `due_date` entirely leaves it as-is.

### C. `add_comment` — append to a task discussion

```
User: "Comment on task 42: ping me when this lands."

Agent:
  1. add_comment(42, "ping me when this lands")
  2. [pending approval]
  3. user approves → inserts TaskComments row with the next per-task comment_id
  4. "Added comment #5 to task #42"
```

`TaskComments.comment_id` is a per-task sequence (constraint `UniqueConstraint(task, comment_id)`), so we compute the next id as `count + 1` — same pattern as the existing `TaskCommentsView`. The SELECT-then-INSERT is wrapped in a `transaction.atomic` block with `select_for_update` to prevent two concurrent agent runs from colliding on the same id; the unique constraint surfaces any remaining race as a `ToolError`.

### D. `create_note` — file a personal or task note

```
User: "Save a note titled 'auth migration plan' in project 7."

Agent:
  1. create_note(note_type="task", title="auth migration plan",
                 content_text="...", project_id=7)
  2. [pending approval]
  3. user approves → creates a TaskNoteMaster row
  4. "Created task note #128: auth migration plan"
```

Two types supported:

| `note_type` | Backing model | Required args | ACL |
|---|---|---|---|
| `personal` | `PersonalNoteMaster` | `title` | none beyond ownership — the creator IS the only person who can see it |
| `task` | `TaskNoteMaster` | `title`, `project_id` (`task_id` optional) | requesting user must be a project member |

Chat-attached notes (`ChatNoteMaster`) are deliberately *not* supported by this tool — they need `chat_type`/`chat_id`/`thread_id` wiring and the agent rarely needs to file one. Easy to add as a fifth case later.

When `task_id` is supplied, the tool also verifies that the task belongs to the supplied project — prevents an oblique write of a task-note that the user never intended to attach to that project.

---

## 2. Code layout

### New files

```
backend_django/origin/search_engine/agent/tools/
├── update_task.py          # NEW — partial-update TaskMaster
├── add_comment.py          # NEW — TaskComments insert with per-task id
└── create_note.py          # NEW — PersonalNoteMaster / TaskNoteMaster
```

### Modified files

| File | Change |
|---|---|
| `origin/search_engine/agent/tools/__init__.py` | Imports + registers the three new tools. `REGISTRY` now contains 8 entries (4 read + 4 write). |
| `origin/search_engine/agent/prompts.py` | System prompt updated: "five tools — four read-only, one write" → "eight tools — four read-only, four write". Rule 4 now governs all four write tools (single rule: only fire on explicit user request; call `fetch_task` first before `update_task`). |

No controller changes. No frontend changes. No new settings. No migrations.

---

## 3. Wire / index protocol — no changes

Phase 11 is pure additive write-tool surface — every byte the agent emits on the wire is unchanged.

| Surface | Phase 10 | Phase 11 |
|---|---|---|
| OpenSearch mapping | unchanged | unchanged |
| `/api/v2/agent/ask/` request shape | unchanged | unchanged |
| `/api/v2/agent/decide/` request shape | unchanged | unchanged |
| NDJSON event types | 8 types | unchanged |
| `tool_call_pending_approval` payload | `{step, tool_name, arguments, approval_token, run_id}` | unchanged — `tool_name` just takes one of three new values |
| `ApprovalCard` in `SpotlightOverlay.tsx` | shows `tool_name + arguments` | unchanged — already generic over arg shape |

The frontend approval card is rendered by iterating `Object.entries(pending.arguments)`. It doesn't care whether the arguments are `{title, project_id}` or `{task_id, status, priority}` — it just shows each key/value pair. So the four-arg `update_task` proposal renders correctly with zero frontend work.

---

## 4. The new tool contracts

### `update_task`

| Argument | Required | Type | Validation |
|---|---|---|---|
| `task_id` | yes | int | Must exist + not deleted; tenant + ACL gates apply |
| `title` | no | str | Non-empty if provided |
| `content_text` | no | str | Wrapped into BlockNote shape on save; `""` clears the body |
| `status` | no | str | One of `Open`, `WIP`, `Pending`, `Closed`, `Deleted` |
| `priority` | no | str | One of `Low`, `Normal`, `High`, `Critical` |
| `effort_level` | no | str | One of `Low`, `Medium`, `High`, `Extensive` |
| `due_date` | no | str | ISO 8601 date (`2026-06-30`); `""` clears |

Return shape:

```json
{
  "task_id": 9,
  "changed_fields": ["status", "priority"],
  "status": "WIP",
  "title": "OpenSearch improvement",
  "__summary__": "Updated task #9: status, priority"
}
```

If every supplied field matches the current value, `changed_fields: []` and `__summary__: "No changes applied to task #9."` — the DB is not touched.

### `add_comment`

| Argument | Required | Type | Validation |
|---|---|---|---|
| `task_id` | yes | int | Must exist + not deleted; tenant + ACL gates apply |
| `body_text` | yes | str | Non-empty after `strip()` |

Return shape:

```json
{
  "task_id": 42,
  "comment_id": 5,
  "__summary__": "Added comment #5 to task #42"
}
```

`comment_id` is per-task (computed as `count + 1`); same value the existing UI would produce when the user posts via the comment box.

### `create_note`

| Argument | Required | Type | Validation |
|---|---|---|---|
| `note_type` | yes | str | One of `personal`, `task` |
| `title` | yes | str | Non-empty after `strip()` |
| `content_text` | no | str | Wrapped into BlockNote shape; missing → empty body |
| `project_id` | conditional | int | Required iff `note_type='task'`; project must exist and be in the tenant |
| `task_id` | no | int | Optional; only valid with `note_type='task'`; must belong to the supplied `project_id` |

Return shape (task note variant):

```json
{
  "note_id": 128,
  "note_type": "task",
  "project_id": 7,
  "task_id": 9,
  "title": "auth migration plan",
  "__summary__": "Created task note #128: \"auth migration plan\" (attached to task #9)"
}
```

---

## 5. Design decisions

| Decision | Rationale |
|---|---|
| One tool per action verb (not a single `task_action` tool with a `verb` arg) | Smaller, type-checked schemas. The model picks `update_task` vs `add_comment` from the function name alone; mixing them under one signature would require the model to learn a verb dispatch on top of the existing function-call mechanism. |
| `update_task` is purely additive — no field clears unless explicitly asked | Three states for any field: omit (leave), set to value (update), set to `""` (clear, where supported). The model can't accidentally null out a due date by forgetting to include it. |
| No-op detection inside `update_task` | If the model proposes `status="WIP"` on a task that's already `WIP`, the tool returns `changed_fields: []` and skips the write. Avoids polluting `ts_updated_at` (which would force the indexer to re-embed an unchanged chunk on the next pass). |
| `add_comment` uses `transaction.atomic + select_for_update` | `comment_id` is a per-task sequence. The legacy `TaskCommentsView` just does `count + 1` outside a transaction — racy under concurrent calls. We inherit the constraint shape but harden the race. |
| `add_comment` is plain-text only (no mentions, no rich formatting) | The model could synthesize mentions (`@alice`), but resolving the right user_id is a separate problem and getting it wrong sends notifications to the wrong person. Keep it plain text; users add mentions through the UI. |
| `create_note` only supports `personal` and `task`, not `chat` | Chat notes need `chat_type` + `chat_id` + `thread_id` — three more args, three more failure modes. Low frequency use case; deferred to keep the first cut simple. |
| Task-note `task_id` must belong to the supplied `project_id` | Otherwise the agent could attach a note to a task in a project the user isn't a member of, by colluding two ids it found through search. The cross-check costs one DB query and closes the gap. |
| Same `_wrap_blocknote` helper duplicated across `create_task` / `update_task` / `add_comment` / `create_note` | Three lines, single owner per file. Pulling into a shared module would save 12 lines but couple four tools to a shared shape. The duplication is the cheaper read. |
| All four write tools have `requires_approval=True` — no fine-grained policy yet | Phase 7's known limitation: per-tool approval policies ("auto-approve in dev mode", "approve once per session"). Still deferred. With four tools the binary flag is starting to feel coarse; first real use will tell us whether we need policies before more write tools land. |
| No per-tool eval cases added | The 18-case behavior suite tests agent *decision* shapes ("did it call the right tool?"). Adding write-action regression tests means seeding write data and asserting it landed — bigger lift. Plausible to defer until we see a real regression. |

---

## 6. Settings reference

No new keys. All four write tools inherit the Phase 7 protocol settings (`AGENT_MAX_STEPS`, etc.). No env knob distinguishes the four tools — the binary `requires_approval=True` flag on each tool is the only gate.

---

## 7. Quick verification

### Backend smoke test — `update_task` no-op + real change

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.agent.tools import REGISTRY
from origin.search_engine.agent.tools.base import ToolContext

tool = REGISTRY['update_task']
ctx = ToolContext(team_id='<team>', user_id='<user>')

# No-op (assumes task 9 already has status='WIP')
r = tool.run({'task_id': 9, 'status': 'WIP'}, ctx)
print('No-op:', r['__summary__'])

# Real change
r = tool.run({'task_id': 9, 'status': 'Pending', 'priority': 'High'}, ctx)
print('Change:', r['__summary__'])
print('Fields:', r['changed_fields'])
"
```

Expect: first call returns `"No changes applied to task #9."`, second returns `"Updated task #9: status, priority"`.

### Backend smoke test — `add_comment` round-trip

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.models.task.task_models import TaskComments
from origin.search_engine.agent.tools import REGISTRY
from origin.search_engine.agent.tools.base import ToolContext

tool = REGISTRY['add_comment']
ctx = ToolContext(team_id='<team>', user_id='<user>')
r = tool.run({'task_id': 9, 'body_text': 'smoke test from Phase 11'}, ctx)
print(r['__summary__'])

c = TaskComments.objects.get(task_id=9, comment_id=r['comment_id'])
print('DB:', c.comment_body[0]['content'][0]['text'])
"
```

Expect: the comment text round-trips through the BlockNote wrap.

### Backend smoke test — `create_note`

```bash
docker exec -w /home/django python python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'apis.settings')
django.setup()
from origin.search_engine.agent.tools import REGISTRY
from origin.search_engine.agent.tools.base import ToolContext

tool = REGISTRY['create_note']
ctx = ToolContext(team_id='<team>', user_id='<user>')

r = tool.run({
    'note_type': 'personal',
    'title': 'Phase 11 test',
    'content_text': 'created via agent tool',
}, ctx)
print(r['__summary__'])
"
```

### HTTP-level approval round-trip

```bash
JWT=<jwt>
TEAM=<team>

curl -sN -X POST http://localhost:8890/api/v2/agent/ask/ \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"Mark task 9 as Pending and add a comment 'ping when done'\",\"team_id\":\"$TEAM\"}" \
  > /tmp/ask.ndjson

# The stream should contain a tool_call_pending_approval for either
# update_task or add_comment (model picks one first, second comes
# after the first is approved). Approve via /decide/, then watch the
# resumed stream finish the work.
```

### Behavior regression check

```bash
docker exec -w /home/django python python manage.py agent_eval --no-color
```

Expected: 18/18. The behavior suite tests reads + `create_task`; the new tools aren't exercised, but the registry shape change must not break the `_build_tool_declarations` step.

---

## 8. Eval results

| Suite | Before Phase 11 | After Phase 11 |
|---|---|---|
| Behavior (18 cases, Gemini) | 18/18 | **18/18** — no regression |
| Retrieval (13 cases) | 12/13 | 12/13 — unrelated to Phase 11 |

No new eval cases were added in Phase 11. Adding write-action regression tests requires seeding mutable state + cleanup hooks; deferred until we see a real regression or the surface grows large enough to justify the lift.

---

## 9. Known limitations / non-goals

| Item | Status | Notes |
|---|---|---|
| Chat-attached notes via `create_note` | Out of scope | Need `chat_type` + `chat_id` (+ `thread_id` for threads). Easy to add as a third case under `note_type`; defer until a user actually asks. |
| Mentions / formatting in `add_comment` | Out of scope | Plain text only. The model can name people in the body but it can't @-mention them with the right user_id. UI users add those by hand. |
| Bulk operations | Out of scope | One tool call = one row. "Close all stale tasks" would need the model to fetch matching ids and propose N separate `update_task` approvals, or a future `bulk_update_tasks` tool with stricter argument validation. |
| `delete_task` / `delete_note` / `delete_comment` | Deferred | The schemas have `is_deleted` flags; adding the tools is mechanically trivial. Skipped intentionally — the surface area for accidental destructive action is much larger than the benefit. If we add these, they need per-tool approval policies (Phase 7 limitation) so the approval card can warn explicitly. |
| Per-tool approval policies | Open (Phase 7 limitation) | All four write tools currently share one gate: binary `requires_approval=True`. With four tools the binary feel is starting to bite — e.g. someone may want `add_comment` to auto-approve in dev mode but `update_task` to always require approval. Add when one of those preferences shows up. |
| Cross-tool transactions | Out of scope | If the user asks for "update task 9 and add a comment", the agent proposes them as two separate approvals. There's no compound-action API. Good — keeps approval semantics simple. |
| Write-tool eval cases | Open | The 18-case behavior suite doesn't seed mutable fixtures, so write-tool regressions go uncaught. The right shape is probably "given a seeded snapshot, run the tool, assert the DB diff". Worth doing once the write surface stabilizes. |
| Provider-specific argument quirks | None observed | All four tools have small, typed schemas. Both Gemini and Claude handle them via the Phase 5 `ModelClient` abstraction with no provider-specific glue. |
| Indexing latency after write | Acceptable | The chunker re-emits on `ts_updated_at`. So after an `update_task` or `add_comment`, the next `opensearch_reindex` run picks up the change and the chunk is re-embedded. The agent won't see the change in its own retrieval until reindex; for the immediate response we already have the in-memory `task` object. |
