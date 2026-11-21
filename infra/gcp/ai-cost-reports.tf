# =========================================================================== #
# AI cost dashboards — three cadences, archived to GCS.                       #
#                                                                             #
# `genos-ai-cost-report` (jobs.tf) is the ALARM: it runs daily, compares       #
# spend against the budget and reds the job when over. These three jobs are    #
# the RECORD: they render the same ledger as a self-contained HTML page and    #
# write it into a bucket, so there is something to look at and a history to    #
# compare against. Neither replaces the other — an alarm nobody can            #
# investigate is as useless as a dashboard nobody is paged by.                 #
#                                                                             #
# Deliberately NOT folded into `local.cron_jobs`: these need a GCS FUSE        #
# volume and therefore a GEN2 execution environment, and adding optional       #
# volume attributes to that shared map would re-render all six existing crons  #
# — whose images are pinned by hand and revert to `:latest` on an untargeted   #
# apply. This file keeps the blast radius to itself.                           #
# =========================================================================== #

# --- The bucket ------------------------------------------------------------ #
# PRIVATE, and it must stay that way: these pages carry internal yen figures
# (since MIP-1791 they no longer carry user ids: no `--by-user`, and the
# command refuses it together with `--archive-dir`). Deliberately NOT the media bucket, whose
# contents are reachable through Django's `serve_media` view.
resource "google_storage_bucket" "ai_cost_reports" {
  name                        = "${var.project_id}-ai-cost-reports"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Retention (MIP-1791). Two independent rules (GCS deletes on EITHER):
  #
  # 1. age: pages are totals-only now (see below) and are NOT reproducible
  #    (`ai_cost_dashboard` renders windows relative to NOW), so they are the
  #    only history. 400 days covers a year of calendar-month invoice
  #    reconciliation plus slack. It is a ceiling, not a target.
  # 2. created_before: a ONE-TIME purge of every page written before the
  #    per-user breakdown was dropped from the archive. Those carry user ids
  #    and sit outside Railway; account deletion never reached them. Set
  #    var.ai_cost_purge_before to the day AFTER the api change that removed
  #    `--by-user` was deployed. Harmless to leave in place afterwards.
  lifecycle_rule {
    condition {
      age = 400
    }
    action {
      type = "Delete"
    }
  }

  lifecycle_rule {
    condition {
      created_before = var.ai_cost_purge_before
    }
    action {
      type = "Delete"
    }
  }

  force_destroy = false
}

# The Cloud Run runtime SA mounts this read-write via GCS FUSE. objectAdmin
# covers create + overwrite (`latest.html` is rewritten on every run).
resource "google_storage_bucket_iam_member" "run_ai_cost_reports" {
  bucket = google_storage_bucket.ai_cost_reports.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.run.email}"
}

# --- The three cadences ---------------------------------------------------- #
locals {
  ai_cost_mount = "/mnt/ai-cost-reports"

  # Each writes into its OWN directory: all three produce a `latest.html`
  # and would otherwise overwrite each other.
  #
  # Staggered after `genos-ai-cost-report` (06:00) so the alarm always
  # evaluates first — if spend is over budget, the red job is the signal and
  # these are what you open next.
  ai_cost_dashboards = {
    daily = {
      job_name = "genos-ai-cost-dashboard-daily"
      schedule = "15 6 * * *"
      window   = ["--days", "1"]
    }
    weekly = {
      job_name = "genos-ai-cost-dashboard-weekly"
      # Mondays. A 7-day rolling window rather than an ISO calendar week:
      # the point is the trend, and no invoice is denominated in weeks.
      schedule = "30 6 * * 1"
      window   = ["--days", "7"]
    }
    monthly = {
      job_name = "genos-ai-cost-dashboard-monthly"
      # 1st of the month, reporting the PREVIOUS COMPLETE month.
      # `--last-month`, not `--days 31`: provider invoices are calendar
      # months, and reconciliation against them is the whole purpose of the
      # ledger. A window that is nearly a month cannot be checked against a
      # bill that is exactly one.
      schedule = "45 6 1 * *"
      window   = ["--last-month"]
    }
  }
}

resource "google_cloud_run_v2_job" "ai_cost_dashboard" {
  for_each = local.ai_cost_dashboards

  name                = each.value.job_name
  location            = var.region
  deletion_protection = false

  template {
    template {
      service_account       = google_service_account.run.email
      max_retries           = 0 # the next tick is the retry
      timeout               = "900s"
      execution_environment = "EXECUTION_ENVIRONMENT_GEN2" # required for the GCS volume

      vpc_access {
        network_interfaces {
          subnetwork = google_compute_subnetwork.subnet.id
        }
        egress = "PRIVATE_RANGES_ONLY"
      }

      volumes {
        name = "reports"
        gcs {
          bucket    = google_storage_bucket.ai_cost_reports.name
          read_only = false
        }
      }

      containers {
        # Same image as the api service, and the same `:latest`-is-pinned-at-
        # apply-time caveat as the other jobs — see the note in jobs.tf.
        image = var.images.api
        command = concat(
          ["python", "manage.py", "ai_cost_dashboard"],
          each.value.window,
          ["--archive-dir", "${local.ai_cost_mount}/${each.key}"],
        )

        resources {
          limits = { cpu = "1", memory = "1Gi" }
        }

        volume_mounts {
          name       = "reports"
          mount_path = local.ai_cost_mount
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
    google_storage_bucket_iam_member.run_ai_cost_reports,
  ]
}

# --- Scheduler triggers ---------------------------------------------------- #
resource "google_cloud_run_v2_job_iam_member" "scheduler_invoke_ai_cost_dashboard" {
  for_each = google_cloud_run_v2_job.ai_cost_dashboard

  location = var.region
  name     = each.value.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "ai_cost_dashboard" {
  for_each = local.ai_cost_dashboards

  name             = each.value.job_name
  region           = var.region
  schedule         = each.value.schedule
  time_zone        = "Etc/UTC" # the windows are computed in UTC — keep them aligned
  attempt_deadline = "320s"    # deadline for the *trigger* call, not the job run

  retry_config {
    retry_count = 1 # retry the trigger HTTP call only
  }

  http_target {
    http_method = "POST"
    uri         = "https://${var.region}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${var.project_id}/jobs/${each.value.job_name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
    }
  }

  depends_on = [
    google_cloud_run_v2_job.ai_cost_dashboard,
    google_cloud_run_v2_job_iam_member.scheduler_invoke_ai_cost_dashboard,
    google_project_service.enabled,
  ]
}
