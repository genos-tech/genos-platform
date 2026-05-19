# Reliability & Consistency Cleanup — Implementation Plan

Forward-looking plan. Three small items that don't fit naturally as feature work but are worth a focused half-day-each before the next big feature ships. All three surfaced from the OAuth/Calendar/GitHub debug session — they're real reliability gaps that happened to not bite users this round but will eventually.

Estimated effort: ~1 day total for all three.

---

## 1. Item A — Harden the team-scoped history endpoints against empty `team_id`

### Why

During OAuth debugging we saw this pattern in the Django logs:

```
django.core.exceptions.ValidationError: ['"" is not a valid UUID.']
django.core.exceptions.ValidationError: ['"null" is not a valid UUID.']
```

…firing on every team-scoped history endpoint (`/dm/history/`, `/gm/history/`, `/pm/history/`, `/mdm/history/`, `/inbox/`, `/team/getTeamMembers/`, `/chat/activity/history/`, `/project/projects/`) when the frontend invoked them with `team_id=` or `team_id=null` before `myself.teamId` was hydrated.

The OAuth flow exposed it loudly because new OAuth users land on `/workspace/*` with no team yet. The email/password flow side-steps it by routing through `/jointeam` first — but the race window still exists for the email flow when a user is in the middle of switching teams. The Project endpoint was already patched at the frontend service layer ([`loadTeamProjects.ts`](../frontend/weikiy/src/features/tasks/services/loadTeamProjects.ts)); the rest still crash.

### What to do

Two-pronged fix:

**Backend** — every team-scoped view validates `team_id` as a real UUID before passing it to a queryset. The current shape is:

```python
team_id = request.GET.get("team_id")  # may be "", "null", missing
UserChatMaster.objects.filter(user=user_id, team=team_id)  # explodes
```

Better:

```python
team_id = request.GET.get("team_id")
if not team_id or team_id.lower() == "null":
    return Response({"items": [], "history": []}, status=200)
try:
    uuid.UUID(team_id)
except (ValueError, TypeError):
    return Response({"detail": "team_id must be a valid UUID"}, status=400)
```

The "empty/null → 200 with empty payload" path is the right call for history endpoints — the client is going to call them again as soon as `teamId` hydrates, and crashing the request just adds noise to the logs. For other endpoints (POST/PATCH/DELETE that modify state), 400 is correct.

A small helper in `origin/views/utils/` would dedupe this:

```python
def parse_team_id_or_empty(request) -> tuple[str | None, Response | None]:
    """Returns (team_id, error_response). One of them is None.
    Empty/'null' team_id returns (None, None) — caller should return
    an empty success payload."""
    raw = request.GET.get("team_id")
    if not raw or raw.lower() == "null":
        return None, None
    try:
        uuid.UUID(raw)
        return raw, None
    except ValueError:
        return None, Response({"detail": "team_id must be a valid UUID"}, status=400)
```

Endpoints to patch (search for `team=team_id` and `team_id=team_id` filters):

- [`origin/views/chat/dm_views.py`](../backend_django/origin/views/chat/dm_views.py) — `DMHistoryView`, `DMCheckExistenceView`
- [`origin/views/chat/gm_views.py`](../backend_django/origin/views/chat/gm_views.py) — `GMHistoryView`
- [`origin/views/chat/pm_views.py`](../backend_django/origin/views/chat/pm_views.py) — `PMHistoryView`
- [`origin/views/chat/mdm_views.py`](../backend_django/origin/views/chat/mdm_views.py) — `MDMHistoryView`
- [`origin/views/chat/activity_views.py`](../backend_django/origin/views/chat/activity_views.py) — `ActivityHistoryView`
- [`origin/views/common/inbox_views.py`](../backend_django/origin/views/common/inbox_views.py) — `InboxItemView`
- [`origin/views/common/team_views.py`](../backend_django/origin/views/common/team_views.py) — `GetTeamMembersView`
- [`origin/views/project/prj_views.py`](../backend_django/origin/views/project/prj_views.py) — `ProjectsView` (already partly handled at the frontend layer, but the backend gate is still missing)

**Frontend** — each service that calls a team-scoped endpoint should early-return when `teamId` is missing, mirroring the pattern shipped in [`loadTeamProjects.ts`](../frontend/weikiy/src/features/tasks/services/loadTeamProjects.ts). Grep for `team_id=${` template literals in `frontend/weikiy/src/`:

```sh
grep -rn 'team_id=\${' frontend/weikiy/src/
```

Each match is a candidate for the same `if (!myself.teamId) return;` guard at the top of the service function.

### Verification

1. Open browser devtools → Network. Sign in fresh (email/password or OAuth) → land in workspace.
2. Filter network for `team_id=` and confirm zero requests with `team_id=` (empty) or `team_id=null` once the user has a team selected.
3. Sign in as a brand-new user → land on `/jointeam` without picking a team → navigate to `/workspace/inbox` via address bar → backend should respond with empty payloads, NOT 500s.
4. `docker logs python` shows no `ValidationError: '"" is not a valid UUID'` lines during normal signup → join-team → workspace flow.

---

## 2. Item B — i18n parity for recent English-only additions

### Why

Several keys were added to [`en/admin.ts`](../frontend/weikiy/src/i18n/locales/en/admin.ts) and [`en/sidebar.ts`](../frontend/weikiy/src/i18n/locales/en/sidebar.ts) in the recent sessions without being translated into the other 6 locales (ja, es, fr, zh, ar, hi). The runtime falls back to English via [`getMessages.ts`](../frontend/weikiy/src/i18n/getMessages.ts)'s `deepMerge`, so nothing's broken — but a Japanese user signing up will see English "Continue with Google", "Verify password requirements", etc., mid-translation. Inconsistent.

### Keys that need translations

Audit `git diff` on the i18n files since the OAuth/password-reset/signup-strength work landed. Specifically:

- `t.admin.auth.signIn.continueWithGoogle` / `continueWithGithub` — added by the OAuth plan.
- `t.admin.auth.forgotPassword.{emailLabel, emailPlaceholder, submit, successTitle, successBody}` — added by the password-reset plan (existing `title`, `body`, `close` were already translated).
- `t.admin.auth.passwordReset.{title, subtitle, submit, successTitle, successBody, missingToken, invalidToken, backToSignIn}` — entire new namespace, only English.
- `t.admin.auth.signUp.{passwordTooWeak, passwordRequirements.*, passwordStrength.*, passwordVisibility.*}` — added by the password-strength plan.
- `t.sidebar.nav.integrations` — added by the integrations plan.
- (After [16_email_verification_implementation.md](./16_email_verification_implementation.md) lands) `t.admin.auth.emailVerification.*` will need the same parity pass.

### What to do

For each of the 6 locale `index.ts` files at [`src/i18n/locales/{ja,es,fr,zh,ar,hi}/index.ts`](../frontend/weikiy/src/i18n/locales/), add the missing keys at the same paths. Existing strings in the surrounding namespaces are good references for tone/register per language.

Pragmatic approach: machine-translate via your tool of choice, then spot-check the auth-flow strings since they're the most user-facing. The 6 locales have ~similar surface area for these new strings — total work is maybe 30-50 string-pairs per language.

### Verification

1. Open `/signin` in each locale via the language picker → confirm the "Continue with Google/GitHub" buttons render in the locale's language, not English.
2. Click "Forgot password?" in each locale → confirm the modal labels render in the locale.
3. Sign up in each locale → confirm the password-strength meter labels, checklist rows, "Too weak" alert all render in the locale.
4. Arabic specifically: visually confirm RTL layout still works on the new strings (the LinearProgress bar should fill right-to-left, the checklist icons should sit on the right side of the labels).

---

## 3. Item C — Rate-limit `/api/v2/user/password-reset/request/`

### Why

The endpoint is unauthenticated and emits an email per request. A scraper that POSTs in a loop costs us SMTP throughput (Gmail caps at ~500/day for a personal account, ~2000/day for Workspace) and risks getting the from-address flagged as spammy. Low risk at MVP scale, but cheap insurance.

### What to do

Use the existing throttle pattern from [`DemoSignInThrottle`](../backend_django/origin/views/common/auth_views.py) — DRF's `AnonRateThrottle` subclass with a custom rate and scope. Two limits:

```python
class PasswordResetRequestThrottlePerIp(AnonRateThrottle):
    """Cap at 1 request per minute per IP. Protects the email queue
    from someone scripting password-reset requests across many
    addresses."""
    rate = "1/minute"
    scope = "password_reset_request_ip"


class PasswordResetRequestThrottlePerEmail(SimpleRateThrottle):
    """Cap at 5 requests per hour per email address. Protects a
    specific user's inbox from getting hammered by either accident
    (rapid double-clicks) or harassment."""
    rate = "5/hour"
    scope = "password_reset_request_email"

    def get_cache_key(self, request, view):
        email = (request.data.get("email") or "").lower().strip()
        if not email:
            return None  # No throttle if no email — let serializer reject it
        return f"throttle_password_reset_email_{email}"
```

Apply to `PasswordResetRequestView`:

```python
class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [
        PasswordResetRequestThrottlePerIp,
        PasswordResetRequestThrottlePerEmail,
    ]
    ...
```

DRF responds with 429 when throttled. The frontend's [`requestPasswordReset`](../frontend/weikiy/src/features/admin/services/passwordReset.ts) currently treats anything outside 2xx as a generic error — that's fine; the user message stays "If that email is registered, you'll receive a reset link" so we don't even need to distinguish "throttled" from "ok" in the UI. The throttle silently caps real abuse and a legitimate user trying twice in a minute just sees the same generic success message.

### Verification

1. POST `/api/v2/user/password-reset/request/` with `{email: "any@thing.com"}` twice within a minute from the same IP → first returns 200, second returns 429.
2. POST from two different IPs (e.g. via curl from host and from inside the container) with the same email 6 times within an hour → 6th returns 429 with the email-scoped throttle.
3. Frontend forgot-password modal: spam the submit button → user sees the same "Check your inbox" message regardless of throttle, because the 429 is treated as a generic non-success.
4. After waiting, the rate resets and submits go through again.

---

## 4. Out of scope

- **Email-deliverability monitoring** (SPF/DKIM, bounce tracking). Worth doing when the from-address moves to a custom-domain Workspace; not needed for the gmail.com personal-account era.
- **JWT refresh-token invalidation on password change.** Currently after a password reset, existing refresh tokens remain valid until natural expiration. Acceptable threat model for the "user forgot password" case but should be revisited if the scope ever includes "account takeover recovery". A blocklist sweep on `password-reset/confirm/` would close the gap — see the password-reset plan's §"Out of scope (backend)".
- **Backend logging / metrics for the throttled requests.** Default DRF behavior is good enough; add structured logs if abuse appears.

## 5. Notes for the implementer

- Pick all three or pick one — they're independent. Item A is the biggest reliability win; Item B is the most visible to non-English users; Item C is the cheapest defense.
- The `parse_team_id_or_empty` helper from Item A is small enough to inline if you don't want to add a new module — but if you do, [`origin/views/utils/`](../backend_django/origin/views/utils/) already exists for one-off helpers and is the natural home.
- The throttle classes in Item C can live in `auth_views.py` next to `DemoSignInThrottle`, or in a small new `origin/throttles.py` if more rate-limiters appear later.
