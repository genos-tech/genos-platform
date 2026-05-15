# Agentic AI — Phase 13 & 14: Internal Tool Expansion + Web Search + Feature Gating

Companion to [`13_agent_phase11_implementation.md`](./13_agent_phase11_implementation.md). That doc covers Phase 11 (write-tool surface expansion). This doc covers Phase 13 (7 new internal tools) and Phase 14 (live web search via Tavily, per-user feature gating, and daily usage limits).

---

## 1. What was built

### Phase 13 — Internal Tool Expansion

Seven new tools added to the agent registry. The existing 8 tools (`search_knowledge_base`, `fetch_*`, `create_task`, `update_task`, `add_comment`, `create_note`) covered semantic search and basic writes, but a growing class of user queries required primitives that didn't exist:

| Gap | Tool added |
|---|---|
| "What projects do we have?" — semantic search returned chunks, not a clean list | `list_projects` |
| "What are my overdue tasks?" — semantic search can't filter by date/status structurally | `list_tasks` |
| "Assign task 9 to John" — agent sees UUID strings, can't resolve names | `get_team_members` |
| "Assign this to me" — agent doesn't know who the caller is | `get_current_user` |
| "How is project X going?" — no aggregate/count primitive | `get_project_summary` |
| "Assign task 9 to me" — `update_task` had no `assignee_id` parameter | `assign_task` (write) |
| "Update my sprint note to add the deadline" — `create_note` existed, no `update_note` | `update_note` (write) |

Registry now contains **15 tools** (5 read Phase 1–11, 5 read Phase 13, 4 write Phase 11, 2 write Phase 13).

#### New read tools

**`list_projects(name_filter?)`**
Returns every project the requesting user belongs to. ACL: `ProjectMembers(attendee_id=ctx.user_id, team_id=ctx.team_id)`. Intended as a name→id resolver before `create_task` or `get_project_summary`.

**`list_tasks(project_id?, status?, assignee_id?, overdue_only?, limit?)`**
Structured ORM query — the complement to `search_knowledge_base`'s semantic path. ACL row-filter: `Q(project_id__in=member_projects) | Q(assignee_id=ctx.user_id) | Q(reporter_id=ctx.user_id)`. When `project_id` is supplied, a second explicit membership check prevents a user who is only an assignee from enumerating all tasks in a project they aren't a member of.

**`get_team_members()`**
Returns `{user_id, username, email, role}` for every active non-system `TeamMember` of `ctx.team_id`. No cross-team data; system accounts (`is_system_user=True`) excluded.

**`get_current_user()`**
Returns only `ctx.user_id`'s own record. The LLM has no parameter to supply — this tool is purely a "who am I?" call. Required before `assign_task` when the user says "assign to me".

**`get_project_summary(project_id)`**
Runs aggregate counts on `TaskMaster` for one project: total, status breakdown (Open / WIP / Pending / Closed), overdue count. Tenant + membership guard before any count query.

#### New write tools (requires_approval)

**`assign_task(task_id, assignee_id?)`**
Three ACL layers: (1) tenant guard, (2) `task_acl_user_ids` editor check (same as `update_task`), (3) new-assignee must be an active `TeamMember` of `ctx.team_id` — prevents the LLM from assigning a task to an arbitrary UUID from a different tenant. Pass no `assignee_id` to unassign.

**`update_note(note_id, note_type, title?, content_text?)`**
Edits `PersonalNoteMaster` or `TaskNoteMaster`. **Write ACL is stricter than read**: owner OR explicit `NotePermissionMaster(role_id <= 2)`. Being a project member grants read access to task notes but NOT write access — an explicit editor grant is required.

---

### Phase 14 — Web Search (Tavily) + Feature Gating

#### A. `search_web` tool

Live web search via [Tavily](https://tavily.com). Returns titles, URLs, and clean content snippets (no raw HTML). Uses `search_depth="advanced"` (2 Tavily credits per call). Content trimmed to 600 chars per result to keep token budget bounded.

The tool is **read-only** (`requires_approval=False`) — web queries leak no private data and write nothing, so they run inline.

Graceful degradation: if `TAVILY_API_KEY` is missing or `tavily-python` is not installed, the tool raises `ToolError` (surfaces in the UI as a `✗` row in the tool list) rather than crashing the agent loop.

Registry is now **16 tools**.

#### B. `UserFeatureAccess` model

New `origin.models.common.feature_models.UserFeatureAccess` table for per-user feature gating. Designed as the long-term hook for subscription billing:

```
UserFeatureAccess
  user_id     FK → CustomUser
  feature     VARCHAR(100)   — "web_search" | "unlimited_agent"
  is_active   BOOL           — False = revoked without deleting the record
  granted_at  DATETIME       — auto_now_add
  revoked_at  DATETIME       — set by .revoke() helper
  note        TEXT           — "paid plan", "trial", "admin grant", etc.
  UNIQUE(user, feature)
```

Current features:
- `web_search` — required to call the `search_web` tool
- `unlimited_agent` — bypasses the daily AI-ask cap

#### C. Daily AI ask limit

Free users are capped at `AGENT_FREE_DAILY_LIMIT` (default 5) agent asks per UTC day. The count is derived from `AgentRun.started_at >= today_start` for the requesting user, and checked in `AgentAskView.post()` before the run is created. Users with an `unlimited_agent` feature grant bypass the check entirely.

When the limit is hit, the `/ask/` endpoint returns HTTP 429:
```json
{
  "error": "You've used all 5 AI asks for today. Upgrade your plan to keep going.",
  "limit_reached": true,
  "used": 5,
  "limit": 5
}
```

The existing `onError` handler in `useSpotlight.ts` surfaces this as a normal error turn in the conversation history.

#### D. `GET /api/v2/agent/usage/`

Lightweight endpoint that returns the current user's daily usage so the frontend can display a proactive counter without waiting for the next `/ask/` to fail:

```json
{ "used": 3, "limit": 5, "is_unlimited": false }
```

`limit: null` for unlimited users. Called once each time the Spotlight overlay opens.

#### E. Frontend usage indicator

`useSpotlight` fetches `/usage/` on overlay open and exposes `dailyUsage: AgentUsage | null`. The overlay renders a small `"3 / 5 asks today"` pill in the input row (muted when under limit, orange/warning when at cap). Hidden entirely for unlimited users. Optimistically incremented on each `onAsk` so the count updates without waiting for the next `/usage/` fetch.

---

## 2. Code layout

### New files

```
backend_django/origin/
├── models/common/
│   └── feature_models.py                     # NEW — UserFeatureAccess model
├── migrations/
│   └── 0093_userfeatureaccess.py             # NEW
├── admin.py                                   # NEW — Django admin (was empty stub)
└── search_engine/
    ├── agent/tools/
    │   ├── list_projects.py                   # NEW
    │   ├── list_tasks.py                      # NEW
    │   ├── get_team_members.py                # NEW
    │   ├── get_current_user.py                # NEW
    │   ├── get_project_summary.py             # NEW
    │   ├── assign_task.py                     # NEW
    │   ├── update_note.py                     # NEW
    │   └── web_search.py                      # NEW
    └── management/commands/
        └── feature_access.py                  # NEW — CLI grant/revoke tool
```

### Modified files

| File | Change |
|---|---|
| `origin/models/__init__.py` | `from .common.feature_models import *` |
| `origin/search_engine/agent/tools/__init__.py` | Imports + registers all 8 new tools. Registry: 16 tools total. |
| `origin/search_engine/agent/prompts.py` | Full rewrite — all 16 tools documented, guidance on `search_web` vs `search_knowledge_base`. |
| `origin/search_engine/agent_views.py` | Daily limit check in `AgentAskView.post()`. Import `UserFeatureAccess`. New `AgentUsageView` class. |
| `origin/search_engine/urls.py` | New route `GET /api/v2/agent/usage/`. |
| `apis/settings.py` | `AGENT_FREE_DAILY_LIMIT` and `TAVILY_API_KEY` added to `SEARCH_ENGINE` block. |
| `docker/python/Dockerfile` | `RUN pip install tavily-python` |
| `backend_django/Dockerfile` | `RUN pip install tavily-python` (after `pipenv sync`) |
| `Pipfile` | `tavily-python = "*"` |
| `frontend/.../services/agentApi.ts` | `AgentUsage` interface; `fetchAgentUsage()` function. |
| `frontend/.../features/spotlight/useSpotlight.ts` | `dailyUsage` state, fetch-on-open effect, optimistic increment in `onAsk`, `UseSpotlightReturn` extended. |
| `frontend/.../features/spotlight/SpotlightOverlay.tsx` | `dailyUsage` prop; usage pill in input row. |
| `frontend/.../App.tsx` | `dailyUsage={spotlight.dailyUsage}` threaded to `SpotlightOverlay`. |

---

## 3. ACL architecture

Every tool enforces ACL from `ctx.team_id` and `ctx.user_id` — both come from the JWT at the view layer, never from LLM-supplied arguments. The layers, from tightest to most permissive:

| Tool | Tenant guard | Within-team ACL |
|---|---|---|
| `list_projects` | `team_id` join on `ProjectMembers` | `attendee_id = ctx.user_id` |
| `list_tasks` | `team_id` on `TaskMaster` | `Q(project_id__in=member_projects) \| Q(assignee) \| Q(reporter)` |
| `get_team_members` | `team_id` on `TeamMembers` | Any team member may see the list |
| `get_current_user` | n/a — returns only `ctx.user_id`'s record | — |
| `get_project_summary` | `project.team_id == ctx.team_id` | `ProjectMembers(attendee_id=ctx.user_id)` |
| `assign_task` | `task.team_id == ctx.team_id` | `task_acl_user_ids` **+** `TeamMembers` check on new assignee |
| `update_note` | `note.team_id == ctx.team_id` | Owner **or** `NotePermissionMaster(role_id ≤ 2)` |
| `search_web` | n/a — public internet | `UserFeatureAccess(feature="web_search", is_active=True)` |

---

## 4. Configuration

### Environment variables

| Variable | Default | Effect |
|---|---|---|
| `TAVILY_API_KEY` | `""` | Required for `search_web`. Get a free key at tavily.com (1 000 req/month). Empty = clean `ToolError` in the UI. |
| `AGENT_FREE_DAILY_LIMIT` | `5` | Max agent asks per user per UTC day. `0` = no limit for everyone. |

### Feature grants

Two feature names currently in use:

| Feature | Effect |
|---|---|
| `web_search` | Allows calling the `search_web` tool. Raise a `ToolError` for users without this grant. |
| `unlimited_agent` | Bypasses the `AGENT_FREE_DAILY_LIMIT` daily cap entirely. |

---

## 5. Managing subscribers

### Local / development

```bash
docker exec -w /home/django python python manage.py feature_access grant \
  --email user@example.com --feature unlimited_agent --note "paid plan"

docker exec -w /home/django python python manage.py feature_access revoke \
  --email user@example.com --feature web_search

docker exec -w /home/django python python manage.py feature_access list \
  --feature unlimited_agent
```

### Railway production — 3 options

#### Option 1: Railway CLI one-off (recommended for ops)

```bash
# Link to the backend-django service first (one time)
railway link   # choose: project=chat-app-prototype, env=production, service=backend-django

# Grant unlimited access to a subscriber
railway run python backend_django/manage.py feature_access grant \
  --email subscriber@example.com --feature unlimited_agent --note "paid plan"

# Grant web search to a specific user
railway run python backend_django/manage.py feature_access grant \
  --email user@example.com --feature web_search

# List all unlimited_agent grants
railway run python backend_django/manage.py feature_access list \
  --feature unlimited_agent --all

# Revoke on cancellation
railway run python backend_django/manage.py feature_access revoke \
  --email user@example.com --feature unlimited_agent
```

`railway run` opens a one-off process in the production container against the live DB, then exits. No shell access required.

#### Option 2: Django Admin UI

The `/admin/` endpoint is already live on the backend-django Railway service. Log in with a superuser account and navigate to **User Feature Access** to add, edit, or bulk-revoke grants.

If you don't have a superuser yet:
```bash
railway run python backend_django/manage.py createsuperuser
```

The admin table shows:

| Column | Notes |
|---|---|
| user | Searchable by email / username |
| feature | `web_search` or `unlimited_agent` |
| is_active | Uncheck to revoke without deleting |
| granted_at | Auto-set on creation |
| revoked_at | Auto-set when is_active is unchecked via bulk action |
| note | Free text — "paid plan", "trial", etc. |

Bulk actions available: **Revoke selected** / **Restore selected**.

#### Option 3: Future — Stripe webhook (long-term)

When Stripe fires `customer.subscription.created` or `customer.subscription.deleted`, your webhook handler calls:

```python
from origin.models.common.feature_models import UserFeatureAccess
from origin.models.common.user_models import CustomUser

user = CustomUser.objects.get(email=stripe_customer_email)

# On subscribe:
UserFeatureAccess.objects.update_or_create(
    user=user,
    feature=UserFeatureAccess.FEATURE_UNLIMITED_AGENT,
    defaults={"is_active": True, "note": f"Stripe sub {stripe_subscription_id}"},
)
UserFeatureAccess.objects.update_or_create(
    user=user,
    feature=UserFeatureAccess.FEATURE_WEB_SEARCH,
    defaults={"is_active": True, "note": f"Stripe sub {stripe_subscription_id}"},
)

# On cancel:
UserFeatureAccess.objects.filter(
    user=user,
    feature__in=[
        UserFeatureAccess.FEATURE_UNLIMITED_AGENT,
        UserFeatureAccess.FEATURE_WEB_SEARCH,
    ],
).update(is_active=False, revoked_at=timezone.now())
```

No other changes needed — the gate checks (`user_has(...)`) will immediately reflect the new state on the next request.

---

## 6. Quick verification

### Backend smoke tests

```bash
# Confirm all 16 tools registered
docker exec -w /home/django -e DJANGO_SETTINGS_MODULE=apis.settings python python -c "
import django; django.setup()
from origin.search_engine.agent.tools import REGISTRY
print(sorted(REGISTRY.keys()))
"
# Expected: 16 tool names including list_projects, list_tasks, search_web, etc.

# Confirm daily limit setting
docker exec -w /home/django -e DJANGO_SETTINGS_MODULE=apis.settings python python -c "
import django; django.setup()
from django.conf import settings
print('Daily limit:', settings.SEARCH_ENGINE['AGENT_FREE_DAILY_LIMIT'])
print('Tavily key set:', bool(settings.SEARCH_ENGINE['TAVILY_API_KEY']))
"

# Grant web_search + unlimited_agent to yourself
docker exec -w /home/django python python manage.py feature_access grant \
  --email your@email.com --feature web_search --note "dev"
docker exec -w /home/django python python manage.py feature_access grant \
  --email your@email.com --feature unlimited_agent --note "dev"
```

### Browser smoke tests

1. **Structured query** — Ask "what are my overdue tasks?" → `list_tasks` row appears in tool list, answer is a structured list (not a semantic guess).
2. **Project resolution** — Ask "how is project X going?" → agent calls `list_projects` to find the id, then `get_project_summary`. Answer includes Open/WIP/Pending/Closed counts.
3. **Self-assignment** — Ask "assign task 9 to me" → agent calls `get_current_user`, then shows approval card for `assign_task`. Approve → task assigned.
4. **Name resolution** — Ask "assign task 9 to [colleague name]" → agent calls `get_team_members`, resolves name to UUID, shows approval card.
5. **Web search** — Ask "what's the best way to do a zero-downtime Django migration?" → `search_web` row appears, answer cites real URLs.
6. **Hybrid** — Ask "how can I solve task 9?" → agent calls `search_knowledge_base` for task context AND `search_web` for solution guidance, synthesises both.
7. **Daily limit** — Use all 5 free asks, then ask again. Overlay shows error turn "You've used all 5 AI asks for today…". Usage pill reads "5 / 5 asks today" in orange.
8. **Usage counter** — Open Spotlight. Input row shows "N / 5 asks today". Ask a question. Counter increments immediately (optimistic) then matches backend on next open.
9. **Limit bypass** — Grant `unlimited_agent` to your account. Re-open Spotlight. Usage pill disappears. Further asks succeed regardless of prior count.

---

## 7. Settings reference

| Key | Default | Since |
|---|---|---|
| `AGENT_FREE_DAILY_LIMIT` | `5` | Phase 14 |
| `TAVILY_API_KEY` | `""` | Phase 14 |

All keys from Phases 1–13 carry over unchanged.

---

## 8. Known limitations / future work

| Item | Status | Notes |
|---|---|---|
| `search_web` requires per-user grant | Open | Currently requires explicit `web_search` grant. Consider making it default-on and only gating for rate-control, or bundle it with `unlimited_agent`. |
| Daily limit resets at UTC midnight | Open | Users in non-UTC timezones see the reset at unexpected local times. Consider resetting at user-local midnight or using a rolling 24-hour window. |
| Stripe webhook endpoint | Not built | `UserFeatureAccess.update_or_create(...)` is the only integration point needed — the receiving webhook view is left to the billing phase. |
| Abandoned `awaiting_approval` runs not expired | Open (from Phase 7) | `manage.py expire_approvals` still not implemented. |
| `list_tasks` returns IDs, not names | Open | `assignee_id` is a UUID. LLM correctly calls `get_team_members` first, but a richer response (with `assignee_username`) would reduce tool call count. |
| `get_project_summary` member count | Deferred | The count from `list_projects` queries `ProjectMembers` per row (N+1). Add annotation if list grows large. |
