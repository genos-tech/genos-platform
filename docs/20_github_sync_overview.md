# GitHub Sync — Current State

Reference for the GitHub integration as it stands. Written to capture the architecture, behavior, caching layers, webhook flows, and known limitations after the run of work covering display IDs (Phase 1), the PR column (Phase 2), PR-comment activity (Phase 3), branch auto-linking, persistence after branch deletion, auto-close-on-merge, and cache invalidation.

If you change behavior on either side of this contract, update this doc.

---

## 1. What the system does

The integration is **one-way, read-mostly, branch-naming-driven**. We never write to GitHub except to register webhooks on the user's behalf. Everything else is "GitHub tells us things happen → we update the task view."

The **single source of truth** for "what PR/branch belongs to what task" is the branch naming convention: a branch whose name contains the task's project-scoped display ID (`feature/GEN-42-foo` ↔ task `GEN-42`) is considered linked to that task. Manually-pasted PR URLs in `task.links` are visible in the Links section but do **not** drive the PR column, auto-close, or activity feed.

Features driven by this convention:

| Feature | Trigger | UI surface |
|---|---|---|
| Branch chips | Live branches whose name contains `display_id` | TaskMainBlock "Branches" section |
| PR badges in task table | PRs whose head branch matched `display_id` (live + persisted) | DraggableTaskRow `pr` cell |
| Auto-append PR URLs to `task.links` | Same PRs as above, marked `isAutoLinked: true` | DynamicURLManager "Links" section |
| Auto-close on PR merge (opt-in) | `pull_request.closed.merged` event whose head ref contains `display_id` of an assignee-opted-in task | Task status flips to "Closed" |
| PR-comment activity | `issue_comment` / `pull_request_review_comment` events on a PR whose head matches `display_id` | TaskActivityFeed `pr_comment_added` row |

---

## 2. Architecture overview

```
              ┌─────────────────────────────────────────┐
              │             GitHub (external)            │
              │   Repos · PRs · Branches · Webhooks      │
              └────────────┬───────────────┬─────────────┘
                           │               │
            (1) repo-side  │   (2) webhook │ delivery
            OAuth + REST   │   (signed)    │
                           │               │
┌──────────────────────────▼──────┐    ┌───▼──────────────────────────┐
│  Backend OUTBOUND fetches       │    │  Backend INBOUND webhook     │
│  (per-user OAuth tokens)        │    │  receiver (HMAC-signed)      │
│                                 │    │                              │
│  GET /repos/{o}/{r}/branches    │    │  pull_request                │
│  GET /repos/{o}/{r}/pulls/{n}   │    │  issue_comment               │
│  GET /repos/{o}/{r}/pulls?head= │    │  pull_request_review_comment │
│                                 │    │  ping                        │
│  + Redis cache layer (60s)      │    │                              │
└────────────┬──────────┬─────────┘    └────────────┬─────────────────┘
             │          │                            │
             │          │  webhook events            │
             │          │  invalidate Redis ◀────────┘
             ▼          ▼  PR cache keys
   ┌────────────────────────────────────────┐
   │       Django views / endpoints          │
   │                                         │
   │  GET /github/branches/for-task/         │
   │  GET /github/pulls/for-task/            │
   │  GET /github/pulls/{o}/{r}/{n}/         │
   │  POST /github/webhook/                  │
   └────────────────────┬────────────────────┘
                        │
                        │ HTTP/JSON
                        ▼
   ┌─────────────────────────────────────────┐
   │   Frontend (React + module-scoped 60s)  │
   │                                         │
   │  TaskMainBlock — branch chips           │
   │  DraggableTaskRow / PrStatusCell — PR   │
   │  TaskActivityFeed — pr_comment_added    │
   │  DynamicURLManager — Links              │
   └─────────────────────────────────────────┘
```

---

## 3. Key concepts

### 3.1 Display ID (`GEN-42`)

- Stored as `project.code` + `task.project_task_number`. Backend exposes a computed `display_id` property; views emit it as `displayId` in JSON responses.
- Auto-derived from project name on create, user-editable from project settings.
- Fallback `#<task_id>` for orphan tasks / pre-migration rows — this fallback **disqualifies** a task from all auto-link features (because `#127` would alias every task in the team).

### 3.2 Branch-name match (`_branch_match_re`)

```python
re.compile(rf"(^|[^A-Za-z0-9]){re.escape(display_id)}([^A-Za-z0-9]|$)", re.IGNORECASE)
```

Case-insensitive, word-boundary. `GEN-42-foo`, `feature/GEN-42_fix`, `gen-42` all match `GEN-42`. `GEN-420` and `XGEN-42` do **not**. This same regex is used by every auto-link feature so the behavior is consistent.

### 3.3 Registered repos (`GithubWebhookRegistration`)

A `(owner, repo)` row gets created the **first time** a user pastes a PR URL from that repo into any task's Links field. Auto-registration calls `POST /repos/{o}/{r}/hooks` using the saving user's OAuth token. Once registered, that repo is in scope for:

- Branch / PR scanning (the `branches-for-task` and `pulls-for-task` endpoints only walk these repos)
- Webhook event delivery (GitHub pushes events to our endpoint)

If no user in the team has ever pasted a PR from a repo, that repo is invisible to the integration.

### 3.4 Webhook events we subscribe to

Defined as `_HOOK_EVENTS` in [`services/github_webhooks.py`](../backend_django/origin/services/github_webhooks.py):

```python
["pull_request", "issue_comment", "pull_request_review_comment"]
```

`_HOOK_EVENTS_VERSION` is a hand-bumped integer. When the events list changes, bumping the version causes `_sync_existing_hook_events_if_needed` to PATCH existing repos' webhooks on the next task save. No manual GitHub-UI fixup needed for end users.

---

## 4. Webhook receiver — what happens on each event

Endpoint: `POST /api/v2/github/webhook/` ([`GithubWebhookView`](../backend_django/origin/views/common/github_views.py)).

All payloads pass through HMAC-SHA256 signature verification first (`X-Hub-Signature-256` header against `GITHUB_WEBHOOK_SECRET` env var). Missing or wrong signature → 401, fail-closed.

| Event | Filter | Action |
|---|---|---|
| `ping` | always | 200 ok, no body action |
| `pull_request` | all actions | (a) Invalidate Redis caches for this PR's branch + number + head_ref (b) if `action == "closed" && merged && head_ref`, run `_close_tasks_for_merged_pr(head_ref)` |
| `issue_comment` | `issue.pull_request` set AND `action == "created"` | Fetch PR head ref via cached `_fetch_pr_head_ref(owner, repo, number)`. Record `TaskActivity` rows for matching tasks. |
| `pull_request_review_comment` | `action == "created"` | Use `pull_request.head.ref` from payload directly. Record `TaskActivity` rows. |
| anything else | — | 200 "ignored" |

`edited`/`deleted` actions on comment events are explicit no-ops (out of scope for v1).

### 4.1 Auto-close on PR merge — opt-in

A task only auto-closes if **its assignee** has `auto_close_on_pr_merge=True` (toggle in Settings → Tasks). Default off. The reporter's preference is ignored — the assignee owns the "done" decision.

A PR's branch can contain multiple display IDs (`feature/GEN-42-and-GEN-99`) — each matched task is evaluated independently against its own assignee's setting. Tasks already in `DONE_STATUSES` are skipped (no clobber on webhook replays or post-merge hotfix re-merges).

### 4.2 PR-comment activity — actor attribution

GitHub commenters aren't Genos users. `TaskActivity.actor = None`; the GitHub identity goes into `metadata`:

```python
{
    "pr_url": ...,
    "comment_id": ...,
    "comment_url": ...,
    "comment_excerpt": body[:280],    # capped
    "github_username": ...,
    "github_avatar_url": ...,
    "comment_kind": "issue" | "review",
    "file_path": ...,   # review comments only
    "line": ...,        # review comments only
}
```

Idempotency: `(task, action_type, metadata.comment_id)` is the unique key in code — webhook redeliveries produce no duplicates.

---

## 5. Cache layers

### 5.1 Server-side (Redis, `IGNORE_EXCEPTIONS=True`)

| Key | TTL | Used by |
|---|---|---|
| `gh:branches:{owner}:{repo}` | 60s | `_list_repo_branches` (branch-list for a repo) |
| `gh:head_pull:{owner}:{repo}:{branch}` | 60s | `_find_pr_for_branch` (branch → PR slim dict) |
| `gh:pr_by_number:{owner}:{repo}:{n}` | 60s | `_fetch_pr_by_number` (URL → PR slim dict) |
| `gh:pr_head_ref:{owner}:{repo}:{n}` | 60s | `_fetch_pr_head_ref` (used by `issue_comment` events to resolve head ref) |
| `gh:hook_events_synced:{owner}:{repo}:v{N}` | 30 days | `_sync_existing_hook_events_if_needed` (avoid re-PATCH on every save) |

### 5.2 Server-side invalidation (webhook-driven)

On every `pull_request` event, `_invalidate_pr_caches` deletes the four PR-relevant keys above for that `(owner, repo, branch, number)`. Comment events don't trigger invalidation — they don't mutate any cached field.

This means the server-side staleness ceiling is **~0 seconds** after a GitHub state change (limited only by webhook delivery latency).

### 5.3 Frontend

Two layers:

- **`prStatusCache`** — module-scoped 60s TTL keyed by PR URL ([`frontend/weikiy/src/features/integrations/services/prStatusCache.ts`](../frontend/weikiy/src/features/integrations/services/prStatusCache.ts)). Used by both the PR column badge and the LinkedPrCard.
- **TaskMainBlock window-focus listeners** — added for the Branches and Links sections so a user who alt-tabs from GitHub back to the app gets a refetch without changing tasks. Listeners are server-cache-respecting (60s); the `?fresh=1` bypass only fires from the manual refresh icons.

There's no push channel from backend → frontend for invalidation. End-to-end staleness for the PR badge is **0–60 seconds** after the webhook fires (server cache: 0s, frontend cache: up to 60s). The TaskMainBlock surfaces narrow that further via focus refetch + manual refresh.

### 5.4 Refresh behaviors (no real-time push)

| Surface | When it re-fetches |
|---|---|
| Branch chips (TaskMainBlock) | Task open · window focus · "Refresh branches" icon (server-cache bypass) |
| Links / auto-linked PR cards (TaskMainBlock) | Task open · window focus · "Refresh linked PRs" icon (server-cache bypass) |
| PR badge (task table column) | Table mount / cell first paint (then 60s frontend cache) |
| PR-card hover details | Card mount (then 60s frontend cache) |
| Activity feed (incl. PR comments) | Task open / Activity tab open |
| Auto-closed task status | Next task list fetch / task open |

Webhook events do not trigger a UI re-render — the UI relies on natural re-fetch cadence, focus events, and the manual refresh icons.

### 5.5 Manual refresh icons & cache bypass

Both refresh icons in TaskMainBlock send `?fresh=1` on their respective endpoint (`/github/branches/for-task/`, `/github/pulls/for-task/`). Server-side:

- `_list_repo_branches(..., bypass_cache=True)`
- `_find_pr_for_branch(..., bypass_cache=True)`
- `_fetch_pr_by_number(..., bypass_cache=True)`

`bypass_cache` skips the Redis read but still writes the fresh result, so subsequent natural fetches within the TTL benefit. A spinning icon indicates an in-flight refresh; a fetch-token ref guards against stale results from overlapping requests (fast task switches, focus + click overlap).

---

## 6. Persistence: PR badges after branch deletion

Most teams delete merged branches. Without persistence, the PR badge would disappear the moment the branch is removed, because both branch-list and head-PR lookups stop returning anything.

The flow that solves this:

1. **First-time discovery**: while the branch is alive, opening the task triggers `loadLinkedPulls` → `pulls-for-task` → branch-walk finds the PR.
2. **Auto-append**: TaskMainBlock's `loadLinkedPulls` useEffect appends the PR URL to `task.links` with `isAutoLinked: true`.
3. **Post-deletion**: the next `pulls-for-task` call still returns the PR because the endpoint reads `task.links` as a secondary source — for each entry marked `isAutoLinked: true`, it looks up the PR via `_fetch_pr_by_number(owner, repo, number)`. The PR record on GitHub persists even after the branch is gone.

Both sources are deduped by `html_url`.

### Limitations

- **Pre-fix tasks**: tasks whose PRs were auto-appended **before** the `isAutoLinked` flag was added don't have the flag in their stored link objects. If the branch is already deleted, those PRs won't surface. Going forward, all new auto-appends are flagged correctly.
- **Brand-new tasks where the PR existed but no user opened the task**: if the PR/branch was created and deleted before any user opened the task, there's no auto-append moment to capture the URL. The PR is lost from the UI's perspective. (Solution would be GitHub's PR Search API by historical head ref — not implemented.)
- **Manual PR URLs are not surfaced in the PR column**: they're shown in the Links section, but the column intentionally excludes them so it doesn't drift back into "show every linked URL" mode.

---

## 7. Endpoint reference

### 7.1 Outbound (proxy / read-only) — under `/api/v2/github/`

| Path | Method | Purpose |
|---|---|---|
| `/pulls/` | GET | List PRs authored by the signed-in user (used by GitHub integration page) |
| `/pulls/{owner}/{repo}/{number}/` | GET | Single PR detail + combined CI status + check-runs (drives `LinkedPrCard` + the PR column's CI dot) |
| `/branches/for-task/?task_id=X` | GET | Branches across registered repos whose name matches the task's display_id |
| `/pulls/for-task/?task_id=X` | GET | PRs auto-linked to this task — union of live-branch matches + persisted-in-`task.links` URLs |

### 7.2 Webhook receiver

| Path | Method | Purpose |
|---|---|---|
| `/webhook/` | POST | Receives signed `pull_request` / `issue_comment` / `pull_request_review_comment` / `ping` events |

### 7.3 User preference

| Path | Method | Purpose |
|---|---|---|
| `/user/preferences/auto-close-on-pr-merge/` | GET, PATCH | Read or toggle the assignee opt-in for auto-close-on-PR-merge |

---

## 8. File map

### Backend (`backend_django/origin/`)

| File | Role |
|---|---|
| [`views/common/github_views.py`](../backend_django/origin/views/common/github_views.py) | All endpoints + webhook receiver. `_branch_match_re`, `_close_tasks_for_merged_pr`, `_record_pr_comment_activity`, `_fetch_pr_head_ref`, `_fetch_pr_by_number`, `_invalidate_pr_caches`, plus the cache key helpers. |
| [`services/github_webhooks.py`](../backend_django/origin/services/github_webhooks.py) | `ensure_repo_webhook` (auto-registration), `_sync_existing_hook_events_if_needed`, `_HOOK_EVENTS` constant, `parse_pr_url[_full]`. |
| [`services/oauth/tokens.py`](../backend_django/origin/services/oauth/tokens.py) | Fernet-encrypted token decryption (`get_valid_access_token`) |
| [`models/common/user_models.py`](../backend_django/origin/models/common/user_models.py) | `ConnectedAccount`, `GithubWebhookRegistration`, `CustomUser.auto_close_on_pr_merge` field |
| [`models/task/task_activity_models.py`](../backend_django/origin/models/task/task_activity_models.py) | `TaskActivityActionType.PR_COMMENT_ADDED` enum value |
| [`urls/common/urls.py`](../backend_django/origin/urls/common/urls.py) | Routes for the four GitHub endpoints + preference endpoint |
| [`tests/test_github_*.py`](../backend_django/origin/tests/) | Comprehensive test coverage — see `test_github_webhook.py`, `test_github_webhook_registration.py`, `test_github_pulls_for_task.py`, `test_github_branches_for_task.py`, `test_github_pr_comment_webhook.py`, `test_auto_close_preference.py` |

### Frontend (`frontend/weikiy/src/`)

| File | Role |
|---|---|
| [`features/integrations/services/github.ts`](../frontend/weikiy/src/features/integrations/services/github.ts) | `loadLinkedBranches`, `loadLinkedPulls`, list/detail PR services |
| [`features/integrations/services/prStatusCache.ts`](../frontend/weikiy/src/features/integrations/services/prStatusCache.ts) | Module-scoped 60s TTL cache |
| [`features/integrations/components/LinkedPrCard.tsx`](../frontend/weikiy/src/features/integrations/components/LinkedPrCard.tsx) | Full PR card with hover details |
| [`features/integrations/components/PrStatusCell.tsx`](../frontend/weikiy/src/features/integrations/components/PrStatusCell.tsx) | Compact PR badge for the task table column |
| [`features/integrations/utils/prState.ts`](../frontend/weikiy/src/features/integrations/utils/prState.ts) | `derivePrState`, `deriveCiState`, color helpers — shared by card + cell |
| [`features/tasks/components/contents/base/TaskMainBlock.tsx`](../frontend/weikiy/src/features/tasks/components/contents/base/TaskMainBlock.tsx) | Branch chips + auto-append-to-`task.links` useEffects |
| [`features/tasks/components/contents/base/sub/TaskActivityFeed.tsx`](../frontend/weikiy/src/features/tasks/components/contents/base/sub/TaskActivityFeed.tsx) | `PrCommentActivityRow` render branch |
| [`hooks/common/useAutoCloseOnPrMergePreference.tsx`](../frontend/weikiy/src/hooks/common/useAutoCloseOnPrMergePreference.tsx) | Preference hook |
| [`components/layout/SettingsModal.tsx`](../frontend/weikiy/src/components/layout/SettingsModal.tsx) | `AutoCloseOnPrMergeSection` in the Tasks tab |

---

## 9. Known limitations & rough edges

### Auto-close

- **First merge wins**: when multiple matching PRs exist (hotfix, v2, etc.), only the first PR's merge auto-closes the task. Subsequent merges are no-ops because the task is already in `DONE_STATUSES`. Manually reopen if needed — not auto-reopened.
- **Reporter preference ignored**: only the assignee's opt-in matters. Tasks with multiple stakeholders only honor the assignee.
- **No "reverse close"**: closing the PR without merging does not close the task. (Different from the merge path on purpose.)

### Branch / PR discovery

- **Registered repos only**: a repo only becomes visible to the integration after the first PR URL from it is pasted into a task. Brand-new repos require a one-time priming.
- **Branch must exist when first discovered**: see §6. PRs whose branches were deleted before any user opened the task are lost from the UI.

### Cache

- **No real-time push**: see §5.4. Frontend has up to 60s staleness even after server cache is invalidated. The TaskMainBlock window-focus listener and the two refresh icons narrow this for branches and auto-linked PRs, but the task-table PR column and the LinkedPrCard hover details still rely on natural re-fetch cadence. A websocket push channel would close the remaining gap.
- **Per-repo branch list is shared**: invalidating one PR's caches also drops the per-repo branch list (it's not partitioned per-PR inside that list). Minor extra cost on next fetch.

### Webhook

- **Single global secret**: `GITHUB_WEBHOOK_SECRET` is one env-var value reused across every repo we register on. A repo admin who somehow extracts the secret could forge events for any other team's tasks. Mitigated by GitHub masking the secret in its UI, but worth knowing.
- **Localhost can't receive events**: GitHub rejects `localhost` / private-network URLs in the webhook URL field. Test webhook flows on prod or via a tunnel (ngrok, Cloudflare Tunnel).
- **Branch deletion isn't tracked**: GitHub fires a `delete` event for branch deletion, which we don't subscribe to. We rely on the `task.links` persistence path (§6) instead.

### Comment activity

- **No edit/delete tracking**: `edited` and `deleted` actions on comment events are explicit no-ops. The "Added" rows stay in the feed even if the comment was later edited or removed on GitHub.
- **No actor matching to Genos users**: the activity row shows `@github_login`, not the corresponding Genos user (if any). Identity systems stay separate.
- **`pull_request_review` events** (approve / request changes) are not handled. Only individual review comments are.

---

## 10. Operator setup checklist (one-time)

1. **Set `GITHUB_WEBHOOK_SECRET`** on Railway / wherever the backend runs. Any high-entropy random string. Without this, the receiver rejects all events fail-closed.
2. **Set `BACKEND_BASE_URL`** to your public backend URL (e.g. `https://api.genosai.dev`). Auto-registration uses it to build the payload URL it gives GitHub.
3. **Set the GitHub OAuth App** redirect URLs in your GitHub OAuth App settings to match the OAuth callback you've configured. End users do nothing on the GitHub side — they click "Connect GitHub" in our Integrations page, complete OAuth, and webhooks register automatically the first time they paste a PR link.

End users never see or touch `GITHUB_WEBHOOK_SECRET`. It travels server → GitHub via HTTPS API and is stored against each webhook config on GitHub's side, masked in their UI.

---

## 11. Quick verification recipes

### "Is auto-registration working?"

After a user pastes a PR link, look in Railway logs for one of:
- `ensure_repo_webhook: posting hook to owner/repo (user=N)` → followed by `GitHub hook create 201` or `422`-adopt
- `ensure_repo_webhook: GITHUB_WEBHOOK_SECRET is unset` → fix env var
- `ensure_repo_webhook: ... lacks admin` → user lacks repo admin; another user with admin must paste first
- `ensure_repo_webhook: owner/repo already cached (hook_id=...)` → already registered

### "Is the PR column up to date after merge?"

Watch logs for `ensure_repo_webhook: invalidated 4 PR cache key(s) for owner/repo#N` immediately after the merge. Within 60s of refreshing the table, the badge should flip to merged.

### "Are PR comments landing in the activity feed?"

Watch logs for `GitHub webhook: review comment ... → recorded N activity row(s)` (or `issue comment`). Then open the task's Activity tab — newest at top.

### "Why isn't my comment showing up?"

In order of likelihood:
1. Branch name doesn't contain the task's display_id (regex doesn't match).
2. Webhook isn't subscribed to the comment events — check repo Settings → Webhooks → Edit → "Which events". Should include "Issue comments" and "Pull request review comments". `_sync_existing_hook_events_if_needed` auto-fixes this on next task save; manual fix is one click.
3. Task has no project-scoped display ID (orphan task, or project has no `code`). The handler explicitly bails on `display_id` fallback to avoid aliasing.
4. The comment was edited/deleted (out of scope — only `created` is recorded).

### "I just created a branch / opened a PR — why don't I see it in TaskMainBlock?"

The Branches and Links sections auto-refresh on (a) task open, (b) window focus, and (c) the per-section refresh icon. So normal flows are:

- **Alt-tab back from GitHub** → focus listener fires a server-cache-respecting refetch. If the server cache is fresh (within 60s), you'll see the prior list. Click the refresh icon for an immediate `?fresh=1` bypass.
- **`pull_request` webhook delivered** → server cache for that branch / PR / head_ref is invalidated immediately via `_invalidate_pr_caches`, so the next natural refetch (focus event or task re-open) returns fresh data without needing the icon.

If nothing appears after a focus refetch + an icon click, double-check the branch name actually contains the task's display ID (case-insensitive, word-boundary; see §3.2).
