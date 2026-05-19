# Task ↔ GitHub PR Linkage — Implementation Plan

Forward-looking plan. Builds on the GitHub PR read-only integration shipped via [`.claude/plans/another-question-i-want-vivid-gray.md`](../.claude/plans/another-question-i-want-vivid-gray.md). Pulls the standalone `/workspace/integrations` GitHub tab from "isolated widget" to "feature people use" by surfacing PR status inline on the task that triggered the PR.

Estimated effort: ~3-5 days.

---

## 1. Problem and goal

Today, the GitHub integration is a list-page-with-cards: useful, but disconnected from the user's actual workflow. The natural product question every engineer asks about their team's tasks is *"is the PR for this task merged yet?"* — and the answer lives on GitHub, not in our task model. We want:

- A task can carry a single linked PR URL.
- The task detail view shows: PR title, repo, draft/open/merged state, combined CI-status badge (green/yellow/red), opened-ago, last-updated.
- The status fetches on task open and caches briefly to avoid hammering GitHub on rapid task-toggle.
- Tasks without a linked PR work exactly as today.
- Users who haven't connected GitHub see a soft "connect GitHub to see status" prompt instead of a broken row.

Non-goals (deferred):

- Two-way sync (creating a PR from our UI). Out of scope.
- Multiple linked PRs per task. One is enough for now; lists complicate the UI noticeably and the use case is "the PR that closes this ticket" — singular.
- Auto-link based on commit message scanning. Manual paste is enough to validate the feature.

## 2. Architecture decisions

- **Single column on `TaskMaster`** — `linked_pr_url` (CharField, nullable, validated as `https://github.com/<owner>/<repo>/pull/<number>` on save). No new model.
- **Frontend-driven fetch.** When TaskPreview mounts and `linked_pr_url` is set, the frontend calls our existing `GET /api/v2/github/pulls/<owner>/<repo>/<number>/` endpoint. Backend doesn't proxy or pre-resolve the PR; the task row only stores the URL.
- **Per-task client-side cache** — `Map<pr_url, {fetchedAt, payload}>` in a React context, TTL 60 seconds. Avoids re-hitting GitHub every time a user toggles between tasks. Cleared on tab change.
- **Graceful degradation when GitHub not connected** — backend already returns `400 {detail: "github_not_connected"}` from the PR endpoint; render a small "Connect GitHub" affordance in the metadata row instead of an error.
- **No write to GitHub.** This stays a read-only integration. The `repo` scope grants write capability but our code never exercises it.

## 3. Backend changes

### 3.1 New column — [`origin/models/task/task_models.py`](../backend_django/origin/models/task/task_models.py)

On `TaskMaster`:

```python
linked_pr_url = models.CharField(max_length=512, null=True, blank=True)
```

Migration `0101_task_linked_pr_url.py`.

### 3.2 Serializer + validator

In the existing task serializer ([`origin/serializers/task/task_serializers.py`](../backend_django/origin/serializers/task/task_serializers.py)) add the field to `Meta.fields` and write a regex validator:

```python
_PR_URL_RE = re.compile(
    r"^https://github\.com/[^/]+/[^/]+/pull/\d+/?$"
)

def validate_linked_pr_url(self, value):
    if value in (None, ""):
        return value
    if not _PR_URL_RE.match(value):
        raise serializers.ValidationError(
            "Must be a https://github.com/<owner>/<repo>/pull/<number> URL."
        )
    return value
```

We could also derive `linked_pr_owner` / `linked_pr_repo` / `linked_pr_number` columns from the URL at save time for indexed querying, but YAGNI for now — the frontend has the URL and can parse on read.

### 3.3 No new endpoints

The existing PR-detail endpoint at [`origin/views/common/github_views.py`](../backend_django/origin/views/common/github_views.py):

```
GET /api/v2/github/pulls/<owner>/<repo>/<number>/
```

is already the right shape. It returns `{pull, combined_status, check_runs}` and handles `github_not_connected`. No backend work beyond the column + serializer.

## 4. Frontend changes

### 4.1 Parser helper — new `frontend/weikiy/src/features/integrations/utils/parsePrUrl.ts`

```ts
const PR_URL_RE = /^https:\/\/github\.com\/([^/]+)\/([^/]+)\/pull\/(\d+)\/?$/;

export interface PrRef {
    owner: string;
    repo: string;
    number: number;
}

export const parsePrUrl = (url: string | null | undefined): PrRef | null => {
    if (!url) return null;
    const m = url.match(PR_URL_RE);
    if (!m) return null;
    return { owner: m[1], repo: m[2], number: Number(m[3]) };
};
```

Pure function — testable, reused on both task-edit (validate as user types) and task-view (resolve to API path).

### 4.2 PR-status cache — new `frontend/weikiy/src/features/integrations/services/prStatusCache.ts`

A tiny module-scope `Map` keyed by canonical URL with a 60-second TTL. Single getter:

```ts
export const getCachedOrFetchPrStatus = async (
    accessToken: string,
    url: string,
    setErrorMessage?: (m: string) => void
): Promise<PrStatusPayload | "github_not_connected" | null>;
```

Backed by `getPullDetail` from [`features/integrations/services/github.ts`](../frontend/weikiy/src/features/integrations/services/github.ts). Returns `null` on transient failures so the UI can show a "retry" affordance.

### 4.3 New component — `LinkedPrCard.tsx`

Renders a single row showing:

- GitHub logo + repo path (`owner/repo`)
- PR title (truncated, clicks open `html_url` in new tab)
- State chip: Draft / Open / Merged / Closed
- CI badge: green check / yellow dot / red x / "no checks" — derived from `combined_status` + `check_runs`. Logic:
  - All checks `success` → green
  - Any check `failure`/`error` → red
  - Any `pending`/`in_progress` → yellow
  - No checks at all → muted "no CI"
- "Last updated X ago" tooltip.

Empty / error states:

- `github_not_connected` → "Connect GitHub" button → `redirectToOAuthConnect("github", accessToken, "/workspace/...")`
- 404 from upstream → "This PR is private to a repo you don't have access to, or it was deleted." with the URL still shown.

### 4.4 Wire into the task detail view

In [`TaskPreview.tsx`](../frontend/weikiy/src/features/tasks/components/contents/TaskPreview.tsx) — there's already a section pattern (`SectionHeader` + `SectionDivider`). Add a "Linked PR" section between the existing task-metadata blocks. Mount only if `task.linked_pr_url` is set; otherwise the section is invisible.

In the task-edit UI (wherever the task form is, e.g. `TaskTitleBlock` or `TaskMainBlock`) add an input row labeled "Linked PR (GitHub)" with a paste-friendly text field. Live-validate via `parsePrUrl`; show inline error if the URL is malformed; clear the field to unlink.

### 4.5 i18n

Add `t.tasks.linkedPr.{header, paste, invalid, connectPrompt, stateOpen, stateDraft, stateMerged, stateClosed, ciPassing, ciFailing, ciPending, ciNone, openOnGithub, lastUpdated}` to [`en/tasks.ts`](../frontend/weikiy/src/i18n/locales/en/tasks.ts).

## 5. UX details

- **Where exactly does the linked-PR row appear?** Suggested: just below the existing "Project" / "Status" / "Assignee" metadata rows in `TaskPreview`. Same `SectionDivider` separator pattern.
- **What if I paste a URL for a private repo I don't have GitHub access to?** Save succeeds (we don't validate access on save — too slow). Fetch on view returns 404. Show the "private repo" empty state.
- **What if I paste a URL but I haven't connected GitHub at all?** Save succeeds. Fetch returns `github_not_connected`. Show the "Connect GitHub" prompt; once they connect, the next mount fetches successfully.
- **Refresh button?** Skip for v1. The 60-second TTL is short enough that closing-and-reopening the task refreshes; if users complain we add a manual refresh button.

## 6. Out of scope (deferred)

- **GitHub webhooks** to push live PR-state updates into our app. Polling on task open is fine for MVP. Add webhooks when users complain about staleness.
- **Multiple linked PRs per task** — keep it singular until the use case appears.
- **Linking from the GitHub side** (commit message `Closes TASK-123` parsing). Backend work; deferred.
- **Caching at the backend layer.** Frontend's 60s TTL is good enough; backend cache adds complexity without obvious benefit.
- **Showing the PR diff inline.** Render the URL; let GitHub render the PR. Don't reinvent the diff viewer.

## 7. Verification

1. Apply migration `0101`.
2. Connect GitHub from `/workspace/integrations` if not already.
3. Open a task, paste `https://github.com/<owner>/<repo>/pull/<number>` into "Linked PR".
4. Save → reopen the task → the "Linked PR" section appears with title, state chip, CI badge, "last updated" timestamp.
5. Click the title → opens the PR on GitHub in a new tab.
6. Edit the PR on GitHub (rename it, change CI status by rerunning a workflow), wait ~60 seconds, refresh the task → values update.
7. Paste a malformed URL like `https://github.com/foo/bar` → inline error appears, save is blocked.
8. Paste a URL for a private repo your GitHub user can't access → save succeeds, view shows "private or deleted" empty state.
9. Disconnect GitHub from `/workspace/integrations`, reopen the task → see "Connect GitHub" prompt instead of broken state.
10. Reconnect GitHub → reopen the task → status loads.

## 8. Notes for the implementer

- The cache module is intentionally module-scope (singleton). React-context wrapping is overkill for a 60-second client-side memo. If the cache ever grows beyond ~50 entries during a session, add a simple LRU eviction.
- Don't add a backend cache layer just because it feels right. The frontend cache covers the read pattern, and a backend cache would need invalidation logic for the "user reconnected GitHub" case.
- When this lands, the GitHub tab on `/workspace/integrations` should also link from each PR row to the task(s) that reference it. That's a small reverse lookup (`Task.objects.filter(linked_pr_url=...)`) — add a follow-up endpoint and a "Used in N tasks" chip on the integrations-page card.
