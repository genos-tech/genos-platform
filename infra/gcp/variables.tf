variable "project_id" {
  type        = string
  description = "GCP project ID."
  default     = "amplified-album-496413-t2"
}

variable "region" {
  type    = string
  default = "asia-northeast1" # Tokyo
}

variable "zone" {
  type    = string
  default = "asia-northeast1-a"
}

# --- Vertex AI (Gemini) --------------------------------------------------- #
# The agent + embeddings route through Vertex (GEMINI_USE_VERTEX=true). The
# Cloud Run runtime service account authenticates via ADC — no key file.
variable "vertex_location" {
  type        = string
  default     = "asia-northeast1"
  description = "Vertex AI location for Gemini + embeddings. Switch to us-central1 if a required model isn't served in Tokyo."
}

# LLM-only region override (maps to GEMINI_LLM_LOCATION on the api service).
# Empty → the api falls back to vertex_location. Use this to point the agent
# LLM at a region/endpoint that serves a model vertex_location doesn't (e.g.
# "global" for a *-preview Gemini model) while embeddings + the reindex job
# stay on vertex_location — the region their OpenSearch index was built in.
# Changing vertex_location instead would re-region embeddings and can silently
# break retrieval (dim/region mismatch); this variable avoids that coupling.
variable "vertex_llm_location" {
  type        = string
  default     = ""
  description = "LLM-only Vertex region override (GEMINI_LLM_LOCATION). Empty falls back to vertex_location. Set to e.g. 'global' or 'us-central1' to reach a Gemini model not served in vertex_location without moving embeddings."
}

variable "embedding_provider" {
  type    = string
  default = "vertex"
}

# --- Cloud SQL (Postgres) ------------------------------------------------- #
variable "db_tier" {
  type = string
  # Shared-core, ~1.7GB — right-sized for the parallel demo env (10-20 light
  # users, low activity). Cloud SQL ENTERPRISE edition (not Plus) supports
  # shared-core tiers. Was db-custom-1-3840 (dedicated 1 vCPU / 3.75GB);
  # downsized 2026-07-07 for cost — bump back if this env takes real sustained
  # load.
  default = "db-g1-small"
}

variable "db_version" {
  type = string
  # Prod GCP Cloud SQL was upgraded 15 -> 18 (2026-07-05) to match the Railway
  # source DB for a data sync: Railway runs PG 18 and pg_dump/restore does not
  # support the 18 -> 15 downgrade direction. Local docker-compose stays on
  # postgres:15, so prod is intentionally ahead of local dev here.
  default = "POSTGRES_18"
}

variable "db_name" {
  type    = string
  default = "origin"
}

variable "db_user" {
  type    = string
  default = "genos"
}

# --- Memorystore (Redis) -------------------------------------------------- #
variable "redis_memory_gb" {
  type    = number
  default = 1
}

# --- OpenSearch (single-node on a GCE COS VM) ----------------------------- #
variable "opensearch_machine_type" {
  type = string
  # 2 vCPU / 4GB — the OpenSearch JVM heap is only 1g, so 4GB comfortably fits
  # heap + off-heap + COS. Was e2-standard-2 (8GB); downsized 2026-07-07 for
  # cost (the parallel demo env sees light traffic). Bump back to e2-standard-2
  # if indexing/query load grows.
  default = "e2-medium"
}

variable "opensearch_data_disk_gb" {
  type    = number
  default = 30
}

variable "opensearch_image" {
  type        = string
  description = "Full Artifact Registry path to the custom opensearch-multilingual image. Built + pushed in the bootstrap step."
  # e.g. asia-northeast1-docker.pkg.dev/<project>/genos/opensearch-multilingual:3.10.1
  default = ""
}

# --- Container images for the 4 Cloud Run services ------------------------ #
# Placeholder default lets `terraform apply` create the services before the
# real images exist; CI (or the bootstrap build) then deploys real revisions.
# Cloud Run `image` is under lifecycle.ignore_changes so CI deploys never drift.
variable "images" {
  type = object({
    api      = string
    sockets  = string
    collab   = string
    frontend = string
  })
  default = {
    api      = "us-docker.pkg.dev/cloudrun/container/hello"
    sockets  = "us-docker.pkg.dev/cloudrun/container/hello"
    collab   = "us-docker.pkg.dev/cloudrun/container/hello"
    frontend = "us-docker.pkg.dev/cloudrun/container/hello"
  }
}

# --- Public hostnames ----------------------------------------------------- #
# The frontend bakes VITE_* at BUILD time, so it needs stable backend URLs.
# Prefer custom domains on genosai.dev (set these + create Cloud Run domain
# mappings). If left empty, use the two-phase build in README (deploy backends,
# read their run.app URLs, then build+deploy the frontend with those).
variable "domains" {
  type = object({
    frontend = string
    api      = string
    sockets  = string
    collab   = string
  })
  default = {
    frontend = "" # e.g. genosai.dev
    api      = "" # e.g. api.genosai.dev
    sockets  = "" # e.g. ws.genosai.dev
    collab   = "" # e.g. collab.genosai.dev
  }
}

# Server-side OAuth login providers (handled by genos-api). Leave a client ID
# empty to keep that provider OFF in this env: with no env wired, the initiate
# endpoint returns 503 "…not configured on this server." and the frontend
# button no-ops. Set a client ID to wire that provider's ID (plain env) + its
# client secret (from Secret Manager) into the api Cloud Run service.
#
# ⚠️ Enabling a provider requires seeding secret VERSIONS *before* apply:
#     - genos-<provider>-oauth-secret   (that provider's client secret)
#     - genos-oauth-token-key           (shared Fernet key — the login callback
#                                        encrypts provider tokens on EVERY OAuth
#                                        sign-in, so it's required, not just for
#                                        the connect flow)
#   Cloud Run will NOT start a revision that references an unversioned secret,
#   so seed first. See README "Optional feature secrets".
variable "oauth" {
  type = object({
    google_client_id = string
    github_client_id = string
  })
  default = {
    google_client_id = "" # from Google Cloud Console → OAuth 2.0 Client ID
    github_client_id = "" # from GitHub → Developer settings → OAuth Apps
  }
}

# Enable the agent's live web search (Tavily) on the api service. When true,
# wires TAVILY_API_KEY from the genos-tavily-api-key secret. Seed that secret
# version BEFORE apply (Cloud Run won't start a revision referencing an
# unversioned secret). Default false ⇒ the search_web tool no-ops with a
# "not configured" message. Tavily free tier is 1000 searches/mo; per-use, no
# idle cost.
variable "tavily_enabled" {
  type    = bool
  default = false
}

# Enable the chat GIF picker's search proxy (GIPHY) on the api service. When
# true, wires GIPHY_API_KEY from the genos-giphy-api-key secret. Seed that
# secret version BEFORE apply. Default false ⇒ /api/v2/gif/search/ answers a
# clean 503 and the frontend picker shows "not configured". Key is free at
# developers.giphy.com; per-use, no idle cost.
variable "giphy_enabled" {
  type    = bool
  default = false
}

# Feature-parity toggles for optional secrets Railway has but GCP lacked. Each
# wires env onto the api ONLY when enabled; seed the matching secret version(s)
# BEFORE apply. Mirror Railway's values: `railway variables -s backend-django`.

# Transactional email via Resend (verification, team invites, password reset).
# When false the api falls back to Django's console backend → emails aren't sent.
variable "email_enabled" {
  type    = bool
  default = false
}
variable "email_from" {
  type        = string
  default     = ""
  description = "DEFAULT_FROM_EMAIL, e.g. 'Genos <noreply@genosai.dev>' (a Resend-verified domain)."
}

# Anthropic Claude — needed because the model is user-selectable per request
# (LLM_PROVIDER stays gemini). Without CLAUDE_API_KEY, picking 'claude' errors.
variable "claude_enabled" {
  type    = bool
  default = false
}

# OpenAI GPT — same shape as claude_enabled: the model is user-selectable per
# request, so without OPENAI_API_KEY picking a GPT model errors. NOTE this is
# the ONLY provider that does not route through Vertex (there is no GPT path on
# Model Garden), so enabling it starts a billing line OUTSIDE this GCP project.
variable "openai_enabled" {
  type    = bool
  default = false
}

# Web Push (browser notifications). public_key here MUST match the frontend's
# VITE_VAPID_PUBLIC_KEY, and the private key (genos-webpush-vapid-private-key
# secret) must be its pair — use the SAME keypair as Railway.
variable "webpush_enabled" {
  type    = bool
  default = false
}
variable "webpush_vapid_public_key" {
  type    = string
  default = ""
}
variable "webpush_vapid_admin_email" {
  type    = string
  default = ""
}

# Stripe subscription billing (self-serve tiers). When true, wires six STRIPE_*
# env onto the api: the two SECRETS (STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET)
# from Secret Manager — seed genos-stripe-secret-key + genos-stripe-webhook-secret
# versions BEFORE apply (Cloud Run won't start a revision referencing an
# unversioned secret) — plus the four non-secret config values below. Off ⇒ the
# billing API reports enabled:false and checkout/portal 503. Use TEST-mode
# values (sk_test_… + test price ids) unless you intend to charge real cards.
# Mirror Railway: `railway variables -s backend-django`. See genos-docs
# operations/SUBSCRIPTION_TIERS.md §8.
variable "stripe_enabled" {
  type    = bool
  default = false
}
variable "stripe_price_core" {
  type        = string
  default     = ""
  description = "STRIPE_PRICE_CORE — Stripe Price id (price_…) for the Core tier."
}
variable "stripe_price_pro" {
  type        = string
  default     = ""
  description = "STRIPE_PRICE_PRO — Stripe Price id (price_…) for the Pro tier."
}
variable "stripe_price_pro_legacy" {
  type        = string
  default     = ""
  description = "STRIPE_PRICE_PRO_LEGACY — comma-separated pre-repricing Price ids still granting Pro. Stripe never moves an existing subscription to a new price, so omitting these makes grandfathered subscribers decay to free on renewal."
}
variable "stripe_price_max_legacy" {
  type        = string
  default     = ""
  description = "STRIPE_PRICE_MAX_LEGACY — comma-separated pre-repricing Price ids still granting Max."
}
variable "stripe_price_max" {
  type        = string
  default     = ""
  description = "STRIPE_PRICE_MAX — Stripe Price id (price_…) for the Max tier."
}
variable "stripe_automatic_tax" {
  type        = string
  default     = ""
  description = "STRIPE_AUTOMATIC_TAX — 'true' to enable Stripe Tax at checkout (needs a Stripe Tax registration)."
}
variable "stripe_tos_consent" {
  type        = string
  default     = ""
  description = "STRIPE_TOS_CONSENT — 'true' to collect ToS consent at checkout (needs a ToS URL set in the Stripe dashboard)."
}

# GitHub "owner/repo" allowed to deploy via Workload Identity Federation.
# Used by iam.tf to let CI mint tokens for the deploy SA (no JSON key).
variable "github_repos" {
  type    = list(string)
  default = ["genos-tech/genos-api", "genos-tech/genos-sockets", "genos-tech/genos-collab", "genos-tech/genos-frontend"]
}

variable "ai_cost_purge_before" {
  description = "RFC 3339 date (YYYY-MM-DD). The ai-cost-reports bucket deletes every object created before this day (MIP-1791: one-time purge of pages written when they still carried per-user spend). Set it to the day after the api change dropping --by-user from the archive was deployed."
  type        = string
  default     = "2026-11-24"
}
