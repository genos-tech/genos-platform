locals {
  opensearch_host = google_compute_instance.opensearch.network_interface[0].network_ip

  api_url      = var.domains.api != "" ? "https://${var.domains.api}" : ""
  frontend_url = var.domains.frontend != "" ? "https://${var.domains.frontend}" : ""

  # Django ALLOWED_HOSTS: wildcard any *.run.app + the api custom domain.
  allowed_hosts = join(",", compact([".run.app", var.domains.api]))
}

# --------------------------------------------------------------------------- #
# genos-api (Django)                                                          #
# --------------------------------------------------------------------------- #
resource "google_cloud_run_v2_service" "api" {
  name                = "genos-api"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false # hackathon — allow teardown/recreate

  template {
    service_account = google_service_account.run.email

    # GEN2 execution environment — REQUIRED to mount the GCS media volume
    # below (FUSE isn't available on gen1). Full Linux sandbox; startup is
    # unaffected (collectstatic writes STATIC_ROOT, not the media mount).
    execution_environment = "EXECUTION_ENVIRONMENT_GEN2"

    # Direct VPC egress (no connector) — see the collab service for the full
    # rationale. Reaches Cloud SQL / Memorystore (PSA peering) + OpenSearch
    # (subnet) directly; public egress stays default. Migrated 2026-07-07.
    vpc_access {
      network_interfaces {
        subnetwork = google_compute_subnetwork.subnet.id
      }
      egress = "PRIVATE_RANGES_ONLY"
    }

    scaling {
      min_instance_count = 1 # keep one warm — cold starts run migrate/collectstatic
      max_instance_count = 4
    }

    # Persistent shared media (avatars, task attachments, custom + default
    # emoji). Django serves /media/* straight from MEDIA_ROOT (genos-api
    # apis/urls.py serve_media, in prod too), so back MEDIA_ROOT with the media
    # bucket via a GCS FUSE volume. Without it MEDIA_ROOT is Cloud Run's
    # ephemeral per-instance disk — uploads vanish on redeploy and aren't shared
    # across the up-to-4 instances. Mirrors Railway's persistent Volume.
    volumes {
      name = "media"
      gcs {
        bucket    = google_storage_bucket.media.name
        read_only = false
      }
    }

    containers {
      image = var.images.api

      resources {
        # 1 vCPU / 1GB — right-sized for the parallel demo env's light traffic
        # (was 2/2Gi; downsized 2026-07-07 for cost). Kept warm via min=1 below
        # because the serving CMD runs migrate+collectstatic on cold start; the
        # startup CPU boost still gives full CPU for that boot burst.
        limits            = { cpu = "1", memory = "1Gi" }
        startup_cpu_boost = true # full CPU during the migrate/collectstatic boot burst
      }

      # First boot runs `migrate` + `collectstatic` before gunicorn binds $PORT.
      # Give it a wide window (~7.5 min) so the revision-create doesn't time out
      # and roll back the apply. TODO(part-B): move migrate to a Cloud Run Job
      # and drop it from the serving CMD.
      startup_probe {
        tcp_socket {
          port = 8080
        }
        timeout_seconds   = 10
        period_seconds    = 15
        failure_threshold = 30
      }

      # Mount the media bucket at MEDIA_ROOT. mount_path === DJANGO_MEDIA_ROOT
      # (below) === the genos-seed-emoji job's mount — the FileField stores
      # paths RELATIVE to MEDIA_ROOT (e.g. team_emoji/global/…), so a divergent
      # path means the job writes where the service can't read.
      volume_mounts {
        name       = "media"
        mount_path = "/mnt/media"
      }

      # --- plain env ---
      env {
        name  = "DJANGO_MEDIA_ROOT"
        value = "/mnt/media"
      }
      env {
        name  = "DJANGO_DEBUG"
        value = "false"
      }
      env {
        name  = "ALLOWED_HOSTS"
        value = local.allowed_hosts
      }
      env {
        name  = "OPENSEARCH_HOST"
        value = local.opensearch_host
      }
      env {
        name  = "OPENSEARCH_PORT"
        value = "9200"
      }
      env {
        name  = "LLM_PROVIDER"
        value = "gemini"
      }
      # TEMPORARY (flip back to "false" ~2026-07-30): logs per-call
      # usage_metadata (prompt/cached/candidate/thought tokens) for both
      # the Gemini and Claude clients, gated behind this one flag — see
      # LLM_TIER_COST_OPTIMIZATION.md §10. Turned on to replace the
      # estimated per-ask cost figures with a real measured number.
      env {
        name  = "LLM_LOG_USAGE_METADATA"
        value = "true"
      }
      # Internal AI cost meter — writes the AiSpendEvent / AiRequestCost
      # accounting ledger. Pure observation: it never changes which model
      # answers or what a user may do. Ships false so the tables land
      # before anything writes; flip to "true" once this revision is
      # live, since the meter collects nothing while off and its whole
      # purpose is replacing per-ask cost ESTIMATES with measurement.
      env {
        name  = "AI_COST_METER"
        value = "false"
      }
      # Shadow credits (Phase 1). Computes what a customer WOULD be
      # charged and posts it to the immutable credit ledger; the daily
      # ask limits stay authoritative and nothing is shown to anyone.
      # Requires AI_COST_METER — without it there is no rollup to derive
      # a charge from. Ships false so the tables land first; flip it
      # here AND in jobs.tf, same lockstep rule as the meter.
      env {
        name  = "AI_CREDITS_SHADOW"
        value = "false"
      }
      # Graded escalations for the per-account monthly yen ceilings.
      # The CEILING VALUES are not here — they live in
      # genos-api/apis/credit_policy.yaml, versioned with the rest of
      # the commercial numbers. Over the ceiling always logs a warning;
      # these two escalate it and both ship off. PAUSE 429s new asks and
      # is the strongest lever we have: the metering strategy is
      # explicit that blocking a real early user costs more than their
      # spend does, so flip it only after reading ai_cost_report
      # --by-user.
      env {
        name  = "AI_CEILING_ROUTE_CHEAPEST"
        value = "false"
      }
      env {
        name  = "AI_CEILING_PAUSE"
        value = "false"
      }
      # Per-workspace monthly ceiling in yen — alert only, never blocks.
      # 0 = off. Deliberately no blocking lever: pausing N users over one
      # member's spend is a human decision, not a threshold's.
      env {
        name  = "AI_TEAM_MONTHLY_CEILING_JPY"
        value = "0"
      }
      # Monthly AI budget in yen for `ai_cost_report --alert` (the daily
      # cron). 0 = no budget configured and nothing is checked. Left at 0
      # deliberately: a threshold guessed before the meter has produced
      # real numbers would either cry wolf immediately or never fire.
      # Set it from the first week of measured data.
      env {
        name  = "AI_MONTHLY_BUDGET_JPY"
        value = "0"
      }
      env {
        name  = "GEMINI_USE_VERTEX"
        value = "true"
      }
      env {
        name  = "GEMINI_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GEMINI_LOCATION"
        value = var.vertex_location
      }
      # LLM-only region override. Empty by default → the app falls back to
      # GEMINI_LOCATION (above). Set var.vertex_llm_location to reach a Gemini
      # model that var.vertex_location doesn't serve (e.g. a *-preview on the
      # `global` endpoint) WITHOUT moving the Vertex embedder / reindex job off
      # var.vertex_location — the region its OpenSearch index was built in.
      # See infra/gcp/README.md "Vertex model + region".
      env {
        name  = "GEMINI_LLM_LOCATION"
        value = var.vertex_llm_location
      }
      env {
        name  = "EMBEDDING_PROVIDER"
        value = var.embedding_provider
      }
      env {
        name  = "BACKEND_BASE_URL"
        value = local.api_url
      }
      # update_task pushes a rewritten task body to collab so the editor's
      # Yjs doc picks it up (MIP-694). The run.app URI, not the custom
      # domain: it is service-to-service and exists without DNS. Collab's
      # own env reads only vars (local.api_url), so this edge is acyclic.
      env {
        name  = "COLLAB_INTERNAL_URL"
        value = google_cloud_run_v2_service.collab.uri
      }
      env {
        name  = "FRONTEND_BASE_URL"
        value = local.frontend_url
      }
      # Django CORS/CSRF allow-lists (DEBUG=false → only these origins may make
      # credentialed calls). Without the frontend origin, the browser blocks
      # api calls: "No 'Access-Control-Allow-Origin' header".
      env {
        name  = "CORS_ALLOWED_ORIGINS"
        value = local.frontend_url
      }
      env {
        name  = "CSRF_TRUSTED_ORIGINS"
        value = join(",", compact([local.frontend_url, local.api_url]))
      }

      # --- secret env ---
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-database-url"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "REDIS_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-redis-url"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "JWT_SECRET_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-jwt-secret"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "DJANGO_SECRET_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-django-secret"].secret_id
            version = "latest"
          }
        }
      }
      # Encryption keyrings (MIP-618 / MIP-619). REQUIRED: `validate_web_config`
      # refuses to boot this service without them, so unlike the optional
      # secrets below they are wired unconditionally — seed both secret
      # versions BEFORE the first apply (Cloud Run won't start a revision that
      # references an unversioned secret). Each holds a comma-separated
      # keyring, newest first; the values must match Railway's. FIELD_ENCRYPTION_KEYS
      # wins over the legacy OAUTH_TOKEN_ENCRYPTION_KEY wired further down.
      env {
        name = "FIELD_ENCRYPTION_KEYS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.manual["genos-field-encryption-keys"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "BLIND_INDEX_KEYS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.manual["genos-blind-index-keys"].secret_id
            version = "latest"
          }
        }
      }

      # --- OAuth login (optional; inert unless a client ID is set in var.oauth).
      # Each provider is wired ONLY when its client ID is non-empty, so by
      # default this references no Secret Manager version — critical, because a
      # secret_key_ref to an unseeded (versionless) secret makes the revision
      # fail to start. Enabling a provider therefore requires, in order:
      # (1) seed genos-<p>-oauth-secret + genos-oauth-token-key versions,
      # (2) set var.oauth.<p>_client_id in tfvars, (3) `terraform apply` — this
      # change does NOT ride the image-only CI deploy. See README + variables.tf.
      dynamic "env" {
        for_each = var.oauth.google_client_id != "" ? [1] : []
        content {
          name  = "GOOGLE_OAUTH_CLIENT_ID"
          value = var.oauth.google_client_id
        }
      }
      dynamic "env" {
        for_each = var.oauth.google_client_id != "" ? [1] : []
        content {
          name = "GOOGLE_OAUTH_CLIENT_SECRET"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-google-oauth-secret"].secret_id
              version = "latest"
            }
          }
        }
      }
      dynamic "env" {
        for_each = var.oauth.github_client_id != "" ? [1] : []
        content {
          name  = "GITHUB_OAUTH_CLIENT_ID"
          value = var.oauth.github_client_id
        }
      }
      dynamic "env" {
        for_each = var.oauth.github_client_id != "" ? [1] : []
        content {
          name = "GITHUB_OAUTH_CLIENT_SECRET"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-github-oauth-secret"].secret_id
              version = "latest"
            }
          }
        }
      }
      # Fernet key for tokens stored at rest. REQUIRED by the login callback
      # (crypto.encrypt runs on every OAuth sign-in), not connect-only — wire it
      # whenever EITHER provider is enabled.
      dynamic "env" {
        for_each = (var.oauth.google_client_id != "" || var.oauth.github_client_id != "") ? [1] : []
        content {
          name = "OAUTH_TOKEN_ENCRYPTION_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-oauth-token-key"].secret_id
              version = "latest"
            }
          }
        }
      }
      # Tavily API key for the agent's `search_web` tool. Optional — the tool is
      # always registered but no-ops with a "not configured" ToolError when the
      # key is absent. Wired only when var.tavily_enabled; seed the
      # genos-tavily-api-key secret version FIRST (Cloud Run won't start a
      # revision referencing an unversioned secret). See README.
      dynamic "env" {
        for_each = var.tavily_enabled ? [1] : []
        content {
          name = "TAVILY_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-tavily-api-key"].secret_id
              version = "latest"
            }
          }
        }
      }

      # GIPHY API key for the chat GIF picker's search proxy
      # (/api/v2/gif/search/). Optional — the endpoint answers a clean 503
      # when the key is absent. Wired only when var.giphy_enabled; seed the
      # genos-giphy-api-key secret version FIRST.
      dynamic "env" {
        for_each = var.giphy_enabled ? [1] : []
        content {
          name = "GIPHY_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-giphy-api-key"].secret_id
              version = "latest"
            }
          }
        }
      }

      # --- Feature-parity secrets mirrored from Railway (each gated on its own
      # var.<feature>_enabled; seed the secret version FIRST). ---

      # Transactional email (Resend). Off ⇒ api uses the console backend (no send).
      dynamic "env" {
        for_each = var.email_enabled ? [1] : []
        content {
          name  = "EMAIL_BACKEND"
          value = "anymail.backends.resend.EmailBackend"
        }
      }
      dynamic "env" {
        for_each = var.email_enabled ? [1] : []
        content {
          name  = "DEFAULT_FROM_EMAIL"
          value = var.email_from
        }
      }
      dynamic "env" {
        for_each = var.email_enabled ? [1] : []
        content {
          name = "RESEND_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-resend-api-key"].secret_id
              version = "latest"
            }
          }
        }
      }

      # Anthropic Claude (user-selectable model). Model + max-tokens use code
      # defaults; only the key is wired.
      dynamic "env" {
        for_each = var.claude_enabled ? [1] : []
        content {
          name = "CLAUDE_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-claude-api-key"].secret_id
              version = "latest"
            }
          }
        }
      }

      # OpenAI GPT (user-selectable model). Model + max-tokens use code
      # defaults; only the key is wired. Unlike gemini/claude this does NOT
      # go through Vertex — asks bill to OpenAI directly, outside this project.
      dynamic "env" {
        for_each = var.openai_enabled ? [1] : []
        content {
          name = "OPENAI_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-openai-api-key"].secret_id
              version = "latest"
            }
          }
        }
      }

      # Web Push (VAPID). Public key + admin email are plain; private key is a
      # secret. The public key MUST equal the frontend's VITE_VAPID_PUBLIC_KEY.
      dynamic "env" {
        for_each = var.webpush_enabled ? [1] : []
        content {
          name  = "WEBPUSH_VAPID_PUBLIC_KEY"
          value = var.webpush_vapid_public_key
        }
      }
      dynamic "env" {
        for_each = var.webpush_enabled ? [1] : []
        content {
          name  = "WEBPUSH_VAPID_ADMIN_EMAIL"
          value = var.webpush_vapid_admin_email
        }
      }
      dynamic "env" {
        for_each = var.webpush_enabled ? [1] : []
        content {
          name = "WEBPUSH_VAPID_PRIVATE_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-webpush-vapid-private-key"].secret_id
              version = "latest"
            }
          }
        }
      }

      # Stripe subscription billing. Off ⇒ the billing API reports enabled:false
      # and checkout/portal endpoints 503. Wired only when var.stripe_enabled;
      # seed genos-stripe-secret-key + genos-stripe-webhook-secret versions FIRST
      # (Cloud Run won't start a revision referencing an unversioned secret). The
      # price ids / tax / ToS flags are non-secret config from tfvars.
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name = "STRIPE_SECRET_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-stripe-secret-key"].secret_id
              version = "latest"
            }
          }
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name = "STRIPE_WEBHOOK_SECRET"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.manual["genos-stripe-webhook-secret"].secret_id
              version = "latest"
            }
          }
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_PRICE_CORE"
          value = var.stripe_price_core
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_PRICE_PRO"
          value = var.stripe_price_pro
        }
      }
      # Grandfathered price ids — recognised on webhooks, never sold.
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_PRICE_PRO_LEGACY"
          value = var.stripe_price_pro_legacy
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_PRICE_MAX_LEGACY"
          value = var.stripe_price_max_legacy
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_PRICE_MAX"
          value = var.stripe_price_max
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_AUTOMATIC_TAX"
          value = var.stripe_automatic_tax
        }
      }
      dynamic "env" {
        for_each = var.stripe_enabled ? [1] : []
        content {
          name  = "STRIPE_TOS_CONSENT"
          value = var.stripe_tos_consent
        }
      }
    }
  }

  # The IAM grant must land before this revision starts, or the FUSE mount
  # can't authenticate and the revision fails to boot.
  depends_on = [
    google_secret_manager_secret_version.managed,
    google_project_iam_member.run,
    google_storage_bucket_iam_member.run_media,
  ]

  lifecycle {
    # image: CI owns the tag. scaling: google provider 6.x materializes a
    # service-level `scaling` block this config doesn't declare (min/manual =
    # 0), producing a permanent no-op 0↔null diff; ignore it so `plan` stays
    # clean. NB this is the SERVICE-level scaling, not template.scaling (min=1).
    ignore_changes = [template[0].containers[0].image, scaling]
  }
}

# --------------------------------------------------------------------------- #
# genos-sockets (Flask + Socket.IO)                                           #
# --------------------------------------------------------------------------- #
resource "google_cloud_run_v2_service" "sockets" {
  name                = "genos-sockets"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false # hackathon — allow teardown/recreate

  template {
    service_account = google_service_account.run.email

    # Socket.IO fan-out isn't cross-instance without a Redis adapter, so pin to
    # a single instance for the demo (events would otherwise misroute). The
    # agent path (api) is unaffected by this.
    scaling {
      min_instance_count = 1
      max_instance_count = 1
    }

    # Flask/Socket.IO holds long-lived connections; long request timeout so
    # websockets aren't culled mid-stream.
    timeout = "3600s"

    containers {
      image = var.images.sockets
      resources {
        limits = { cpu = "1", memory = "1Gi" }
      }

      env {
        name  = "DJANGO_BASEURL"
        value = local.api_url != "" ? "${local.api_url}/api/v2" : ""
      }
      env {
        name  = "CORS_ORIGINS"
        value = local.frontend_url
      }
      env {
        name = "JWT_SECRET_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-jwt-secret"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "FLASK_SECRET_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-flask-secret"].secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_version.managed, google_project_iam_member.run]

  lifecycle {
    # scaling: ignore the google-6.x service-level scaling perpetual diff
    # (see the api service for the full rationale).
    ignore_changes = [template[0].containers[0].image, scaling]
  }
}

# --------------------------------------------------------------------------- #
# genos-collab (Node / Hocuspocus) — persists Yjs docs to Cloud SQL           #
# --------------------------------------------------------------------------- #
resource "google_cloud_run_v2_service" "collab" {
  name                = "genos-collab"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false # hackathon — allow teardown/recreate

  template {
    service_account = google_service_account.run.email

    # Direct VPC egress (no Serverless VPC Access connector). The Cloud Run
    # instance draws an IP from genos-subnet directly, reaching Cloud SQL /
    # Memorystore over the VPC's PSA peering and OpenSearch on the subnet — the
    # same private targets the connector served, minus its 2 always-on e2-micro
    # instances. Migrated 2026-07-07 for cost.
    vpc_access {
      network_interfaces {
        subnetwork = google_compute_subnetwork.subnet.id
      }
      egress = "PRIVATE_RANGES_ONLY"
    }

    # Scale to zero: collab (Hocuspocus/Yjs note editing) tolerates a cold
    # start cleanly — the first note-open after an idle period pays it, which
    # is fine for the parallel demo env. Was min=1; changed 2026-07-07 for cost
    # (an always-on instance for occasional note editing is the clearest waste).
    # One instance only: nothing passes edits between instances, so two people on
    # different ones would not see each other type (MIP-698).
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    timeout = "3600s"

    containers {
      image = var.images.collab
      resources {
        limits = { cpu = "1", memory = "1Gi" }
      }

      env {
        name  = "DJANGO_BASE_URL"
        value = local.api_url != "" ? "${local.api_url}/api/v2" : ""
      }
      env {
        name  = "PG_HOST"
        value = google_sql_database_instance.pg.private_ip_address
      }
      env {
        name  = "PG_PORT"
        value = "5432"
      }
      env {
        name  = "PG_DATABASE"
        value = var.db_name
      }
      env {
        name  = "PG_USER"
        value = var.db_user
      }
      env {
        name = "PG_PASSWORD"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-db-password"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "JWT_SECRET" # same VALUE as the API's JWT_SECRET_KEY, different name
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.managed["genos-jwt-secret"].secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_version.managed, google_project_iam_member.run]

  lifecycle {
    # scaling: ignore the google-6.x service-level scaling perpetual diff
    # (see the api service for the full rationale).
    ignore_changes = [template[0].containers[0].image, scaling]
  }
}

# --------------------------------------------------------------------------- #
# genos-frontend (static Vite build) — VITE_* is baked at BUILD time, so this #
# service carries no runtime env; the image must be built with prod URLs.     #
# --------------------------------------------------------------------------- #
resource "google_cloud_run_v2_service" "frontend" {
  name                = "genos-frontend"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false # hackathon — allow teardown/recreate

  template {
    service_account = google_service_account.run.email
    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
    containers {
      image = var.images.frontend
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
    }
  }

  lifecycle {
    # scaling: ignore the google-6.x service-level scaling perpetual diff
    # (see the api service for the full rationale).
    ignore_changes = [template[0].containers[0].image, scaling]
  }
}

# --------------------------------------------------------------------------- #
# Public access — all four services are internet-facing.                      #
# --------------------------------------------------------------------------- #
resource "google_cloud_run_v2_service_iam_member" "public" {
  for_each = {
    api      = google_cloud_run_v2_service.api.name
    sockets  = google_cloud_run_v2_service.sockets.name
    collab   = google_cloud_run_v2_service.collab.name
    frontend = google_cloud_run_v2_service.frontend.name
  }
  location = var.region
  name     = each.value
  role     = "roles/run.invoker"
  member   = "allUsers"
}
