# Generated secrets + Secret Manager. Cloud Run mounts these as secret env
# (references `latest`). NOTE: generated values land in Terraform state, so
# state is sensitive — keep it local + gitignored (see .gitignore) or use the
# GCS backend with a locked-down bucket.

resource "random_password" "db" {
  length  = 28
  special = false # keep DATABASE_URL free of chars needing URL-encoding
}

resource "random_password" "jwt" {
  length  = 48
  special = false
}

resource "random_password" "django" {
  length  = 50
  special = true
}

resource "random_password" "flask" {
  length  = 48
  special = false
}

locals {
  # Composed at plan time from the private IPs of the managed services.
  database_url = "postgres://${var.db_user}:${random_password.db.result}@${google_sql_database_instance.pg.private_ip_address}:5432/${var.db_name}"
  redis_url    = "redis://${google_redis_instance.cache.host}:6379/1"

  # Generated secrets we create versions for.
  managed_secrets = {
    "genos-database-url"  = local.database_url
    "genos-redis-url"     = local.redis_url
    "genos-db-password"   = random_password.db.result # collab uses discrete PG_* vars
    "genos-jwt-secret"    = random_password.jwt.result
    "genos-django-secret" = random_password.django.result
    "genos-flask-secret"  = random_password.flask.result
  }

  # Secret containers we create but DON'T version here (add values manually,
  # see README). Optional AI/OAuth keys — the stack boots without them; only
  # the matching feature degrades.
  manual_secrets = [
    # REQUIRED, unlike the optional keys below: genos-api refuses to boot with
    # DJANGO_DEBUG=false when either is missing or malformed, so the stack does
    # NOT come up without them. The VALUES must be the production keyrings
    # (Railway's), or ciphertext already written cannot be read. Seed both
    # before the first full apply — see README "Required keyrings".
    "genos-field-encryption-keys",     # FIELD_ENCRYPTION_KEYS: Fernet keyring (OAuth tokens, webhook secrets, push keys at rest)
    "genos-blind-index-keys",          # BLIND_INDEX_KEYS: HMAC keyring behind email lookups (MIP-619)
    "genos-oauth-token-key",           # Fernet key for encrypted OAuth tokens (Calendar/GitHub tools)
    "genos-google-oauth-secret",       # Google OAuth client secret
    "genos-github-oauth-secret",       # GitHub OAuth client secret
    "genos-tavily-api-key",            # Tavily (agent web_search tool)
    "genos-giphy-api-key",             # GIPHY (chat GIF picker search proxy)
    "genos-resend-api-key",            # Resend API key (transactional email: verification / invites / password reset)
    "genos-claude-api-key",            # Anthropic Claude API key (user-selectable "claude" model)
    "genos-openai-api-key",            # OpenAI API key (user-selectable GPT models — direct, NOT via Vertex)
    "genos-webpush-vapid-private-key", # Web Push VAPID private key (browser push)
    "genos-stripe-secret-key",         # Stripe API secret key (sk_live_… / sk_test_…) — subscription billing
    "genos-stripe-webhook-secret",     # Stripe webhook signing secret (whsec_…)
  ]
}

locals {
  # secret_id by name across BOTH groups. The jobs take their secret env as a
  # name -> secret map (`job_secret_env`), and the encryption keyrings are
  # `manual` secrets while the rest are `managed`; indexing only one group
  # fails at plan time for a name that lives in the other.
  secret_ids = merge(
    { for name, s in google_secret_manager_secret.managed : name => s.secret_id },
    { for name, s in google_secret_manager_secret.manual : name => s.secret_id },
  )
}

resource "google_secret_manager_secret" "managed" {
  for_each  = local.managed_secrets
  secret_id = each.key
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_version" "managed" {
  for_each    = local.managed_secrets
  secret      = google_secret_manager_secret.managed[each.key].id
  secret_data = each.value
}

resource "google_secret_manager_secret" "manual" {
  for_each  = toset(local.manual_secrets)
  secret_id = each.value
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled]
}
