# Email Verification on Signup — Implementation Plan

Forward-looking plan. The deferred sibling of the password-reset work shipped at [`14_agent_phase13_14_implementation.md`'s aftermath via `.claude/plans/another-question-i-want-vivid-gray.md`](../.claude/plans/another-question-i-want-vivid-gray.md). Reuses the email scaffolding (Gmail SMTP backend, `send_templated_email`, the templates directory) so the bulk of new work is one column + one endpoint pair + a small UX delta on signup and sign-in.

Estimated effort: ~1 day end-to-end.

---

## 1. Problem and goal

`/api/v2/user/signup/` currently creates a user with `is_active=True` and returns JWTs immediately. Anyone can register `not-really-your-email@example.com` and the account works. We want:

- Email-password signups must verify ownership of the email before they can sign in.
- OAuth (Google / GitHub) signups skip verification — the provider already proved the user owns that email.
- The signup UX shouldn't feel like an obstacle: instant "we sent you a link" feedback, one-click confirm, redirect to sign-in.
- A user who lost the verification link can request a resend without contacting support.

## 2. Architecture decisions

- **`is_email_verified` on `CustomUser`** rather than mutating `is_active`. `is_active=False` means "the account is banned/disabled" elsewhere in Django's contrib auth stack and we don't want verification-pending users hidden from admin queries that exclude `is_active=False`.
- **Verification token storage**: same SHA-256 hash + expiry shape as the password-reset columns at [`origin/models/common/user_models.py`](../backend_django/origin/models/common/user_models.py). Side-by-side columns rather than a new model — single-row reads, simpler migrations, parallel to the password-reset pattern.
- **Verification endpoint is a `GET` that consumes the token** (not POST). The user clicks a link in their inbox; a GET that mutates is a small REST violation we accept because the alternative (link → form → submit) doubles the click count. The token is one-use and short-lived, so the "GET is idempotent" concern is mitigated.
- **OAuth signups are pre-verified.** In the OAuth callback's `_handle_login` path at [`oauth_views.py`](../backend_django/origin/views/common/oauth_views.py), set `is_email_verified=True` when creating the user. Google and GitHub both validate emails before returning them; we trust their verification.
- **Sign-in gate** at `CustomTokenObtainPairView` (the email/password sign-in path) returns 403 with a structured `{detail: "email_not_verified"}` if `primary_auth_provider == "email"` and `is_email_verified is False`. Frontend reads the discriminator to render the "verify your email" screen with a resend button.
- **No grace period.** The user signed up just now; they have an inbox open; we make them click the link. Adding a "you have 7 days to verify" softens the gate but doubles the state-machine complexity (now we need a cron to nag, a deadline column, a banner). MVP can revisit if the friction proves too high.

## 3. Backend changes

### 3.1 New columns — [`origin/models/common/user_models.py`](../backend_django/origin/models/common/user_models.py)

```python
is_email_verified = models.BooleanField(default=False)
email_verification_token_hash = models.CharField(
    max_length=64, null=True, blank=True, db_index=True
)
email_verification_token_expires_at = models.DateTimeField(null=True, blank=True)
```

Migration `0100_email_verification.py`, same shape as `0098_password_reset_token.py`.

### 3.2 Helper — verification flow lives in [`origin/views/common/auth_views.py`](../backend_django/origin/views/common/auth_views.py)

Reuse the existing `send_templated_email` helper at [`origin/services/email.py`](../backend_django/origin/services/email.py) with a new template directory entry: `templates/emails/email_verification.{txt,html}`. Token expiry: 24 hours (longer than the 60-minute password-reset window since the user just opened their inbox to look for this).

New settings.py entry:

```python
EMAIL_VERIFICATION_TOKEN_EXPIRY_MINUTES = int(
    os.environ.get("EMAIL_VERIFICATION_TOKEN_EXPIRY_MINUTES", "1440")
)
```

### 3.3 Signup view — modify `UserViewSet.create` at [`auth_views.py`](../backend_django/origin/views/common/auth_views.py)

Current behavior: creates user, mints JWT, returns access + refresh + user payload.

New behavior:
- Creates user with `is_email_verified=False`.
- Generates token, stores hash + expiry, sends email.
- Returns `201` with `{message: "verification_email_sent", email: <masked>}` — **no JWT**. The user must verify before they can sign in.
- Frontend signup form replaces the auto-login + redirect with a "check your inbox" screen.

```python
# inside create() after serializer.save()
if user.primary_auth_provider == "email":
    user.is_email_verified = False
    token = secrets.token_urlsafe(32)
    user.email_verification_token_hash = hashlib.sha256(token.encode()).hexdigest()
    user.email_verification_token_expires_at = timezone.now() + timedelta(
        minutes=settings.EMAIL_VERIFICATION_TOKEN_EXPIRY_MINUTES
    )
    user.save(update_fields=[...])
    verify_url = f"{settings.FRONTEND_BASE_URL}/verify-email?token={token}"
    send_templated_email(
        to=user.email,
        subject="Verify your Genos email",
        template_base="email_verification",
        context={"verify_url": verify_url, "expiry_hours": 24, "user_name": user.username},
    )
    return Response(
        {"message": "verification_email_sent", "email": user.email},
        status=status.HTTP_201_CREATED,
    )
```

### 3.4 Verification endpoint — new `VerifyEmailView` in `auth_views.py`

```
GET /api/v2/user/verify-email/?token=...
```

- Looks up user by `email_verification_token_hash` + expiry-not-past + `is_email_verified=False`.
- Sets `is_email_verified=True`, clears the token columns.
- Returns `200 {message: "verified"}` (frontend handles UI).

Route registration in [`urls/common/urls.py`](../backend_django/origin/urls/common/urls.py) follows the pattern of the password-reset endpoints we just added.

### 3.5 Resend endpoint — `ResendVerificationView`

```
POST /api/v2/user/verify-email/resend/
body: {email}
```

Mirrors the password-reset-request shape: always returns 200 to avoid email enumeration, generates a fresh token (invalidating the previous one), sends a new email. Rate-limit later if needed.

### 3.6 Sign-in gate — modify `CustomTokenObtainPairSerializer.validate` at [`user_serializers.py`](../backend_django/origin/serializers/common/user_serializers.py)

After `super().validate(attrs)` returns the token data, check the user:

```python
if user.primary_auth_provider == "email" and not user.is_email_verified:
    raise serializers.ValidationError(
        {"detail": "email_not_verified", "email": user.email},
        code="email_not_verified",
    )
```

The `detail` value `"email_not_verified"` is a discriminator the frontend keys off — not a user-facing string.

### 3.7 OAuth signup — modify `_handle_login` at [`oauth_views.py`](../backend_django/origin/views/common/oauth_views.py)

When creating a new user in the OAuth-login path, set `is_email_verified=True`. Google and GitHub both already verified the email — we don't need to ping the user again.

```python
user = User(
    email=email,
    username=display_name,
    primary_auth_provider=provider_name,
    is_email_verified=True,  # provider already verified
)
```

## 4. Frontend changes

### 4.1 Signup form — [`SignUpForm.tsx`](../frontend/weikiy/src/features/admin/components/SignUpForm.tsx)

The existing `_signup` function calls `signUp(...)` then `navigate("/")`. The new shape:

- Submit signup → backend returns `{message: "verification_email_sent", email}` (no JWT, no auth state set).
- Show a success screen inline: "We sent a verification link to `e***@***.com`. Click it to finish signing up." with a "Resend email" button and a "Back to sign-in" link.
- Do NOT call `setAccessToken` — the user isn't signed in yet.

### 4.2 New page — `/verify-email`

New file `frontend/weikiy/src/features/admin/components/VerifyEmailHandler.tsx`. On mount:

- Read `?token=...` from URL.
- Call `GET /api/v2/user/verify-email/?token=<token>`.
- On 200: render "Your email is verified. Sign in to continue" → "Sign in" button → `/signin`.
- On 400 (`invalid_or_expired`): render "This link is invalid or has expired" → "Resend verification email" (re-prompts for email) → "Back to sign-in".

Route in [`main.tsx`](../frontend/weikiy/src/main.tsx), outside both guards (same level as `/oauth/success`), since the user isn't signed in.

### 4.3 Sign-in form — handle `email_not_verified` error

When `signIn(...)` at [`SignInForm.tsx`](../frontend/weikiy/src/features/admin/components/SignInForm.tsx) returns a 400 with `detail === "email_not_verified"`:

- Render the existing error Alert with a friendlier message: "Your email isn't verified yet. Check your inbox for the link, or **resend** the email."
- "Resend" is a button that calls `POST /api/v2/user/verify-email/resend/` with the email the user just tried to sign in with. On success: "Sent! Check your inbox."

### 4.4 New service — `frontend/weikiy/src/features/admin/services/emailVerification.ts`

Mirrors the password-reset service shape:

```ts
export const verifyEmail = async (token: string, setErrorMessage?: (m: string) => void): Promise<boolean>;
export const resendVerificationEmail = async (email: string, setErrorMessage?: (m: string) => void): Promise<boolean>;
```

### 4.5 i18n — [`en/admin.ts`](../frontend/weikiy/src/i18n/locales/en/admin.ts)

Add `t.admin.auth.emailVerification.{title, subtitle, resend, resendSent, signInPrompt, invalidToken, missingToken, backToSignIn, ...}`. Add `t.admin.auth.signIn.emailNotVerified.{message, resendButton}` and `t.admin.auth.signUp.afterSubmit.{title, body, resend}`.

Email templates: `templates/emails/email_verification.{txt,html}` — same inline-style HTML pattern as `password_reset.html`.

## 5. Out of scope (deferred)

- **Grace period** (sign in for N days while we nag you to verify). Adds state-machine complexity; revisit if MVP user friction is high.
- **Verification-on-email-change.** If a user updates their email in profile settings, we should re-verify. Skip until profile email-edit is a real feature.
- **Bulk admin re-verification** for backfilled accounts. Not needed since we have no existing email-password users yet.
- **Translations for the 6 non-English locales** — will fall back to English at runtime per [`getMessages.ts`](../frontend/weikiy/src/i18n/getMessages.ts). Add as a parity follow-up after merge.

## 6. Verification

1. `python manage.py makemigrations && python manage.py migrate` — applies 0100.
2. Sign up a new email-password user → land on the "check your inbox" screen, no JWT set, no auto-login.
3. Watch the Django container logs (console email backend) for the email body containing `http://localhost:3000/verify-email?token=<long-string>`.
4. Click the link → "Your email is verified" → click "Sign in" → sign in with the password → workspace loads normally.
5. Sign in BEFORE verifying → see the "email not verified" message with resend button.
6. Click resend → see a new email in the container logs.
7. Wait > 24h (or fast-forward `email_verification_token_expires_at` in the DB) → old token returns 400 "invalid or expired".
8. Sign up a new user via Google → no verification step, `is_email_verified=True` set directly, JWT issued.
9. Same for GitHub.

## 7. Notes for the implementer

- The signup endpoint's contract changes (no longer returns JWT for email-password signups). Any existing API consumers that assume "signup returns access token" will break — none in the current frontend after this change, but worth searching `signup.ts` callers if the API gains more clients later.
- Demo sign-in at [`DemoSignInView`](../backend_django/origin/views/common/auth_views.py) creates users with `is_email_verified=True` implicitly because they bypass the email path. Add an explicit `is_email_verified=True` when constructing the demo user so the assumption stays visible.
- When the OAuth `_handle_login` finds an existing connected account, no verification check needed — the user already verified via the provider on first signup. Logic stays as-is.
