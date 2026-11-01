# =========================================================================== #
# Scheduled maintenance jobs — the GCP equivalent of the four Railway crons  #
# (opensearch-reindexer / demo-user-cleanup / agent-judge-sampler /          #
# opensearch-maintenance).                                                   #
#                                                                             #
# Pattern: one Cloud Run *Job* per cron (the same api image, with the serving #
# CMD overridden to the management command) + one Cloud Scheduler job that    #
# triggers it on the Railway cadence by POSTing to the Cloud Run Admin API    #
# `:run` endpoint.                                                            #
#                                                                             #
# Auth: a dedicated `genos-scheduler` SA holds `roles/run.invoker` on each    #
# job (that role includes `run.jobs.run`, verified against the live project). #
# The jobs themselves run AS the existing `genos-run` runtime SA, so they     #
# inherit Vertex (aiplatform.user), Secret Manager and Cloud SQL access with  #
# no new grants.                                                              #
# =========================================================================== #

locals {
  # Plain env shared by every management-command job. Mirrors the api service.
  # EMBEDDING_PROVIDER especially MUST match the api: the reindexer writes
  # *document* vectors while the api embeds the *query* at search time — if the
  # two use different providers/models the vectors land in different embedding
  # spaces and the k-NN lane returns noise (only BM25 keeps working).
  job_env = {
    DJANGO_DEBUG      = "false"
    ALLOWED_HOSTS     = local.allowed_hosts
    OPENSEARCH_HOST   = local.opensearch_host
    OPENSEARCH_PORT   = "9200"
    LLM_PROVIDER      = "gemini"
    GEMINI_USE_VERTEX = "true"
    GEMINI_PROJECT    = var.project_id
    GEMINI_LOCATION   = var.vertex_location
    # LLM-only region override, same as the api service in cloudrun.tf.
    # The judge sampler makes real Gemini LLM calls, and the current
    # models (gemini-3.6-flash, gemini-3.5-flash-lite) are not served in
    # asia-northeast1 — without this every judge call 404s NOT_FOUND
    # while embeddings (regional gemini-embedding-001) keep working.
    # Empty falls back to GEMINI_LOCATION in settings.py, so deploys
    # that don't set var.vertex_llm_location are unchanged.
    GEMINI_LLM_LOCATION = var.vertex_llm_location
    EMBEDDING_PROVIDER  = var.embedding_provider
    # Cron jobs run the same code as the service, so the meter and its
    # budget must agree across both. A job recording nothing — the judge
    # sampler makes real LLM calls every night — would silently
    # under-report total spend, and the daily cost report reads the
    # budget from here. Keep both in lockstep with cloudrun.tf.
    AI_COST_METER         = "false"
    AI_MONTHLY_BUDGET_JPY = "0"
    # Shadow credits, same lockstep rule and the same reason: the judge
    # sampler makes real LLM calls, and `ai_credit_report` reads what
    # the request path posted. A service writing charges while the jobs
    # do not would produce a ledger that disagrees with itself about
    # which spend was billable.
    AI_CREDITS_SHADOW = "false"
  }

  # Secret env shared by every job (env var name -> Secret Manager secret_id).
  job_secret_env = {
    DATABASE_URL      = "genos-database-url"
    DJANGO_SECRET_KEY = "genos-django-secret"
    JWT_SECRET_KEY    = "genos-jwt-secret"
    # The same keyrings as the api service (cloudrun.tf): a job that decrypts a
    # stored token or looks an email up (demo cleanup, the reindexer) reads
    # them too, and a keyring that differs from the api's cannot read what the
    # api wrote.
    FIELD_ENCRYPTION_KEYS = "genos-field-encryption-keys"
    BLIND_INDEX_KEYS      = "genos-blind-index-keys"
  }

  # One entry per Railway cron: schedule + the management command + any extra
  # secret env beyond the shared set above.
  cron_jobs = {
    reindexer = {
      job_name = "genos-reindexer"
      # Hourly (was */10; slowed 2026-07-07 for cost — light-traffic demo env,
      # search staleness up to ~1h is acceptable). --since-minutes MUST exceed
      # the schedule gap so no changes fall between ticks: 61 = 60-min gap +
      # 1-min overlap. Keep the two in lockstep if you retune the cadence.
      schedule = "0 * * * *"
      # Mirror the Railway reindexer entrypoint (minus the Railway SA-key decode
      # — GCP authenticates to Vertex via ADC): make sure the index + mapping
      # exist (opensearch_setup is a near-no-op when the index already exists;
      # it only recreates the mapping / clears stale RagChunk on a *fresh*
      # index) THEN push the last ~61 min of changes (1-min overlap covers the
      # gap between ticks).
      command          = ["sh", "-c", "python manage.py opensearch_setup && python manage.py opensearch_reindex --since-minutes 61"]
      extra_secret_env = {}
    }
    demo_cleanup = {
      job_name = "genos-demo-cleanup"
      schedule = "0 3 * * *" # daily 03:00 UTC — low-traffic window (matches Railway)
      command  = ["python", "manage.py", "cleanup_demo_users"]
      # cleanup fires post_delete cache-invalidation signals on the SAME Redis
      # the api uses, so it needs REDIS_URL (the reindexer/judge jobs don't).
      extra_secret_env = { REDIS_URL = "genos-redis-url" }
    }
    opensearch_maintenance = {
      job_name = "genos-os-maintenance"
      # Daily 05:00 UTC — staggered after demo_cleanup (03:00) and
      # judge_sampler (04:00) so the background jobs don't stack. Logs chunk-
      # index health (docs / deleted ratio / segments / disk) and runs
      # `_forcemerge?only_expunge_deletes=true` when the deleted-doc share is
      # >= 5% — the index is update-heavy (re-ingests and purges are Lucene
      # delete + re-add), and deleted vectors slow the k-NN lane until merged
      # away. See genos-api origin/search_engine/maintenance.py.
      #
      # The shared 900s job timeout is fine here: at this corpus size merges
      # finish in seconds, and even if a huge merge outlived the container the
      # merge continues server-side — only the execution record would go red.
      schedule         = "0 5 * * *"
      command          = ["python", "manage.py", "opensearch_maintain"]
      extra_secret_env = {}
    }
    judge_sampler = {
      job_name = "genos-judge-sampler"
      # Daily 04:00 UTC (was hourly; changed 2026-07-07 for cost). This job makes
      # Gemini LLM-judge calls (the Model Garden spend), so hourly = 24×/day of
      # background inference independent of user activity. Daily quality sampling
      # is plenty for a light-traffic demo env. 04:00 avoids stacking with
      # demo_cleanup at 03:00.
      schedule         = "0 4 * * *"
      command          = ["python", "manage.py", "agent_judge_sample"]
      extra_secret_env = {}
    }
    stale_run_reaper = {
      job_name = "genos-stale-run-reaper"
      # Hourly, at :30 so it never lands on the reindexer's :00 tick.
      #
      # Closes AgentRun rows stuck in "running" — the worker process died
      # mid-run (deploy, OOM, scale-in) so nothing was left alive to write
      # the terminal state. Those rows never resolve on their own and
      # nothing else looks at them: the chunkers and the judge sampler both
      # filter status="done" exactly, so an abandoned row is invisible right
      # up until it silently skews a cost-per-completed-run figure.
      #
      # Cheap and DB-only: one indexed SELECT plus at most one UPDATE. No
      # LLM calls, no OpenSearch — unlike every other job in this map, it
      # costs nothing per tick, which is why hourly is fine.
      #
      # The command's own --hours default (2) is deliberately far above the
      # longest legitimate run: reaping a LIVE run marks a watching user's
      # answer failed underneath them, which is much worse than a stale row
      # living another hour.
      schedule         = "30 * * * *"
      command          = ["python", "manage.py", "reap_stale_agent_runs"]
      extra_secret_env = {}
    }
    ai_cost_report = {
      job_name = "genos-ai-cost-report"
      # Daily 06:00 UTC (15:00 JST) — after opensearch_maintenance at
      # 05:00, so the background jobs stay staggered, and early enough
      # that a runaway spend day is caught the next morning rather than
      # at the end of the month.
      #
      # `--alert` compares the window against AI_MONTHLY_BUDGET_JPY,
      # pro-rated, and logs at ERROR when over — which fails the run via
      # CronCommand's tripwire and turns this job red. The budget is 0
      # by default, meaning nothing is checked, so this is quiet until
      # an operator sets one from real measured data.
      #
      # This is the ONLY cross-provider budget alarm that can exist:
      # Anthropic and OpenAI bill outside GCP entirely, so a
      # google_billing_budget is structurally blind to two of the three
      # providers no matter how it is configured.
      schedule         = "0 6 * * *"
      command          = ["python", "manage.py", "ai_cost_report", "--days", "1", "--alert"]
      extra_secret_env = {}
    }
  }
}

# --- Cloud Run Jobs -------------------------------------------------------- #
resource "google_cloud_run_v2_job" "cron" {
  for_each = local.cron_jobs

  name                = each.value.job_name
  location            = var.region
  deletion_protection = false # hackathon — allow teardown/recreate

  template {
    template {
      service_account = google_service_account.run.email
      max_retries     = 0 # match Railway restartPolicyType=NEVER; the next tick is the retry
      timeout         = "900s"

      # Direct VPC egress (no connector) — reaches Cloud SQL / Redis (PSA) +
      # OpenSearch (subnet) directly. Matches the api/collab services.
      vpc_access {
        network_interfaces {
          subnetwork = google_compute_subnetwork.subnet.id
        }
        egress = "PRIVATE_RANGES_ONLY"
      }

      containers {
        # Same image as the api service. NOTE: a `:latest` tag is resolved to a
        # digest at apply time and pinned — re-apply (or `gcloud run jobs update
        # <name> --image ...`) to move a job onto a newer api build. No CI owns
        # the job image today, so it is intentionally NOT under ignore_changes:
        # `terraform apply` keeps it synced to var.images.api. See README.
        image   = var.images.api
        command = each.value.command

        resources {
          limits = { cpu = "1", memory = "1Gi" }
        }

        dynamic "env" {
          for_each = local.job_env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = merge(local.job_secret_env, each.value.extra_secret_env)
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = local.secret_ids[env.value]
                version = "latest"
              }
            }
          }
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_version.managed, google_project_iam_member.run]
}

# --- Cloud Scheduler SA + permission to execute the jobs ------------------- #
# Cloud Scheduler mints an OAuth token as this SA and calls the Cloud Run
# Admin API. run.invoker on the job includes run.jobs.run — the minimum needed
# to execute it (no project-wide grant).
resource "google_service_account" "scheduler" {
  account_id   = "genos-scheduler"
  display_name = "Genos Cloud Scheduler -> Cloud Run Jobs"
  depends_on   = [google_project_service.enabled]
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_invoke" {
  for_each = google_cloud_run_v2_job.cron

  location = var.region
  name     = each.value.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

# --- Cloud Scheduler triggers ---------------------------------------------- #
resource "google_cloud_scheduler_job" "cron" {
  for_each = local.cron_jobs

  name             = each.value.job_name
  region           = var.region
  schedule         = each.value.schedule
  time_zone        = "Etc/UTC" # Railway crons are UTC — keep the same wall-clock
  attempt_deadline = "320s"    # deadline for the *trigger* call, not the job run

  retry_config {
    retry_count = 1 # retry only the trigger HTTP call; task retries are max_retries above
  }

  http_target {
    http_method = "POST"
    # Cloud Run Admin API: execute the job (regional endpoint).
    uri = "https://${var.region}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${var.project_id}/jobs/${each.value.job_name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
    }
  }

  depends_on = [
    google_cloud_run_v2_job.cron,
    google_cloud_run_v2_job_iam_member.scheduler_invoke,
    google_project_service.enabled,
  ]
}

# --- On-demand: seed the global default emoji catalog -------------------- #
# NOT a cron (no scheduler). Syncs the curated default emoji (team=NULL rows)
# to genos-api's bundled fixtures/default_emoji.zip AND writes the images into
# the media bucket — so it MUST mount that bucket at the SAME path as the api
# service (`/mnt/media`), because seed_default_emoji writes via the FileField
# (paths relative to MEDIA_ROOT). Idempotent. Run after apply, and after any
# change to the bundle (re-pin its image to the new build first, like the crons):
#   gcloud run jobs execute genos-seed-emoji --region asia-northeast1 --wait
resource "google_cloud_run_v2_job" "seed_emoji" {
  name                = "genos-seed-emoji"
  location            = var.region
  deletion_protection = false

  template {
    template {
      service_account       = google_service_account.run.email
      max_retries           = 0
      timeout               = "600s"
      execution_environment = "EXECUTION_ENVIRONMENT_GEN2" # required for the GCS volume

      vpc_access {
        network_interfaces {
          subnetwork = google_compute_subnetwork.subnet.id
        }
        egress = "PRIVATE_RANGES_ONLY"
      }

      volumes {
        name = "media"
        gcs {
          bucket    = google_storage_bucket.media.name
          read_only = false
        }
      }

      containers {
        image   = var.images.api
        command = ["python", "manage.py", "seed_default_emoji"]

        resources {
          limits = { cpu = "1", memory = "1Gi" }
        }

        volume_mounts {
          name       = "media"
          mount_path = "/mnt/media"
        }
        env {
          name  = "DJANGO_MEDIA_ROOT"
          value = "/mnt/media"
        }

        dynamic "env" {
          for_each = local.job_env
          content {
            name  = env.key
            value = env.value
          }
        }
        dynamic "env" {
          for_each = local.job_secret_env
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = local.secret_ids[env.value]
                version = "latest"
              }
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_version.managed,
    google_project_iam_member.run,
    google_storage_bucket_iam_member.run_media,
  ]
}
