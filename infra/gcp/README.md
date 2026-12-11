# Genos on GCP (Terraform)

Full-stack deploy of Genos to **Google Cloud** in `asia-northeast1` (Tokyo):

> ⚠️ **Not running.** Production is Railway only. This environment was destroyed
> on 2026-07-30, and its DNS records and domain mappings were removed on
> 2026-12-11. The Terraform is kept for reference: an untargeted `terraform apply`
> would build it all again. Still used in this project: Vertex AI, the AI cost
> reports bucket and the `genos` Artifact Registry repo (CI evals).

| Piece | GCP resource |
| --- | --- |
| genos-api / sockets / collab / frontend | **Cloud Run** (v2) |
| Postgres (`origin`) | **Cloud SQL** (private IP) |
| Redis | **Memorystore** (private) |
| OpenSearch (custom multilingual image) | **GCE** COS VM + persistent disk (internal IP) |
| Agent LLM + embeddings | **Vertex AI** (Gemini), via the runtime SA (ADC, no key file) |
| Images | **Artifact Registry** |
| App secrets | **Secret Manager** |
| CI deploy auth | **Workload Identity Federation** (keyless) |

Cloud Run reaches the private data services (SQL / Redis / OpenSearch) through a
**Serverless VPC Access connector**. Public ingress is unaffected.

> ⚠️ **State holds generated secrets** (DB password, JWT, Django/Flask keys).
> Keep `terraform.tfstate` local + gitignored (already set), or switch to the
> locked-down GCS backend in `versions.tf`.

---

## Prerequisites

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project amplified-album-496413-t2
# Billing must be enabled on the project (hackathon credits count).
cp terraform.tfvars.example terraform.tfvars   # then edit
terraform init
```

## Bootstrap (order matters — image registry must exist before we push)

**1. Enable APIs + create the Artifact Registry repo first:**
```bash
terraform apply -target=google_project_service.enabled \
                -target=google_artifact_registry_repository.genos
gcloud auth configure-docker asia-northeast1-docker.pkg.dev
```

**2. Build + push the custom OpenSearch image** (the multilingual analyzers the
agent's JA/EN search needs — the same image `docker-compose` builds):
```bash
AR=asia-northeast1-docker.pkg.dev/amplified-album-496413-t2/genos
docker build -t $AR/opensearch-multilingual:3.10.1 ../../docker/opensearch
docker push $AR/opensearch-multilingual:3.10.1
```
Set `opensearch_image` in `terraform.tfvars` to that tag.

**3. Build + push the 4 app images** (reuse each repo's existing Dockerfile):
```bash
for s in api sockets collab; do
  docker build -t $AR/$s:latest ../../../genos-$s      # api uses genos-api/Dockerfile
  docker push $AR/$s:latest
done
```
> **Frontend is special — `VITE_*` is baked at BUILD time.** Build it with the
> *production* backend URLs (custom domains if you set them, else the run.app
> URLs from step 5's first apply):
> ```bash
> docker build -t $AR/frontend:latest \
>   --build-arg VITE_API_BASE_URL=https://api.genosai.dev/api/v2 \
>   --build-arg VITE_DJANGO_URL=https://api.genosai.dev \
>   --build-arg VITE_MEDIA_ROOT_DJANGO=https://api.genosai.dev/media \
>   --build-arg VITE_WS_BASE_URL=https://ws.genosai.dev \
>   --build-arg VITE_COLLAB_URL=wss://collab.genosai.dev \
>   ../../../genos-frontend
> ```
Uncomment + fill the `images` map in `terraform.tfvars`.

**3b. Seed the required keyrings** (`genos-field-encryption-keys`,
`genos-blind-index-keys`). Unlike the optional secrets below, genos-api **will
not boot** without them (`validate_web_config`), and Cloud Run won't start a
revision that references a secret with no version — so create the containers,
seed both, *then* run the full apply:
```bash
terraform apply -target=google_secret_manager_secret.manual    # empty containers
```
The values must be **production's keyrings**, byte for byte — not freshly
generated ones. A new `FIELD_ENCRYPTION_KEYS` can't decrypt the OAuth tokens,
webhook secrets and push keys already stored, and a new `BLIND_INDEX_KEYS`
stops every existing email lookup (sign-in, invites) from matching. Pipe them
across without printing them (`railway variables` shows every secret on the
service):
```bash
for pair in FIELD_ENCRYPTION_KEYS:genos-field-encryption-keys BLIND_INDEX_KEYS:genos-blind-index-keys; do
  railway variables --service backend-django --environment production --json \
    | python3 -c 'import json,sys; sys.stdout.write(json.load(sys.stdin)[sys.argv[1]])' "${pair%%:*}" \
    | gcloud secrets versions add "${pair##*:}" --data-file=-
done
```
Each is a comma-separated keyring, newest first (first key encrypts, every key
decrypts). After a rotation on Railway, add a new version here with the same
value and redeploy so both environments hold the same keyring. For a brand-new
environment with no data to read back, generate them: a Fernet key
(`python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`)
and, for the blind index, 32 random bytes in url-safe base64
(`python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`)
— the two must differ.

**4. Full apply:**
```bash
terraform apply
terraform output       # service URLs, DB/Redis/OpenSearch IPs, WIF provider
```

## Post-apply

- **DB schema** bootstraps on the api container's first boot (its Dockerfile
  runs `migrate` + `collectstatic`).
- **OpenSearch index + freshness** are owned by the **`genos-reindexer`
  scheduled job** (not the api boot): it runs `opensearch_setup` (idempotent —
  creates the index + mapping only if missing) then an incremental
  `opensearch_reindex` every 10 min. See
  [Scheduled maintenance jobs](#scheduled-maintenance-jobs). Before the first
  pass, **confirm the Vertex embedding dimension matches the index mapping**
  (docs flag a past 1536-vs-3072 mismatch → silent vector-search failure; see
  `docs/OPENSEARCH_COMMANDS.md`).
- **Optional feature secrets** (stack boots without them; only that feature
  degrades). The secret **containers** already exist (`manual_secrets` in
  `secrets.tf`); you add the **versions**:
  ```bash
  # Fernet key for OAuth tokens stored at rest. Shared by BOTH the agent tools
  # (Calendar / GitHub) AND OAuth *login* — the login callback encrypts the
  # provider token on every sign-in, so this is required for login, not just
  # the connect flow:
  KEY=$(python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())")
  printf '%s' "$KEY" | gcloud secrets versions add genos-oauth-token-key --data-file=-
  printf '%s' "$TAVILY_KEY" | gcloud secrets versions add genos-tavily-api-key --data-file=-
  printf '%s' "$GIPHY_KEY" | gcloud secrets versions add genos-giphy-api-key --data-file=-
  ```
  For the agent-tool keys above, then wire them into the api service env (add
  `env{value_source…}` blocks) and redeploy.

- **OAuth login (Google / GitHub sign-in buttons)** — off by default; a
  `terraform apply` turns it on once you've done all three of:
  1. **Register the OAuth apps** and set their callback URLs to exactly
     `https://<api-domain>/api/v2/oauth/<provider>/callback/` (with the domains
     in `tfvars`, that is `https://<api-domain>/api/v2/oauth/google/callback/`
     and `…/github/callback/`). Google also needs the frontend origin
     (`https://<frontend-domain>`) as an Authorized JavaScript origin. This yields
     a **client ID** (public) + **client secret** (sensitive) per provider.
  2. **Seed the secret versions** (client secrets + the shared Fernet key above):
     ```bash
     printf '%s' "$GOOGLE_OAUTH_CLIENT_SECRET" | gcloud secrets versions add genos-google-oauth-secret --data-file=-
     printf '%s' "$GITHUB_OAUTH_CLIENT_SECRET" | gcloud secrets versions add genos-github-oauth-secret --data-file=-
     # + genos-oauth-token-key from the block above if not already seeded
     ```
  3. **Set the client IDs** in `tfvars` and apply:
     ```hcl
     oauth = {
       google_client_id = "…apps.googleusercontent.com"
       github_client_id = "Iv1…"
     }
     ```
     ```bash
     terraform apply   # wires GOOGLE/GITHUB_OAUTH_CLIENT_ID/SECRET +
                       # OAUTH_TOKEN_ENCRYPTION_KEY into the api service
     ```
  Wiring is conditional on a non-empty client ID (`cloudrun.tf`), so an empty
  provider stays completely off. ⚠️ **Seed the secret versions *before* apply** —
  Cloud Run will not start a revision whose `secret_key_ref` points at a
  versionless secret. This change does **not** ride the image-only CI deploy;
  it needs an explicit `terraform apply`.
- **Custom domains** (recommended): `gcloud run domain-mappings create --service genos-frontend --domain genosai.dev` (repeat per service) and add the shown DNS records. Set `domains` in tfvars + re-apply so inter-service URLs are wired.
- **Vertex region:** if a required Gemini model isn't served in `asia-northeast1`, set `vertex_location = "us-central1"`. ⚠️ `vertex_location` also drives the Vertex **embedder** + reindex job — moving it re-regions embeddings and can silently break retrieval. To fix *only* the agent LLM (e.g. reach a `*-preview` model), set `vertex_llm_location = "global"` instead (maps to `GEMINI_LLM_LOCATION`), which leaves embeddings on `vertex_location`.

## Ongoing deploys

The Cloud Run `image` is under `lifecycle.ignore_changes`, so **CI owns image
tags** — after bootstrap, ship new revisions with `gcloud run deploy genos-<svc>
--image …` (this is what Part B's GitHub Actions pipeline does via the
`deploy_service_account` + `wif_provider` outputs). Terraform stays the source of
truth for infra, not for the app version.

## Scheduled maintenance jobs

The recurring jobs live in `jobs.tf` (plus `ai-cost-reports.tf`). Each is a
**Cloud Run Job** (the api image, serving CMD overridden to a management
command) triggered by a **Cloud Scheduler** job. They run AS the `genos-run`
runtime SA (so they already have Vertex, Secret Manager and Cloud SQL access);
a dedicated `genos-scheduler` SA holds `roles/run.invoker` on each job — the
minimum to execute it.

| Job | Schedule (UTC) | Command | Why it matters |
| --- | --- | --- | --- |
| `genos-reindexer` | `0 * * * *` | `opensearch_setup && opensearch_reindex --since-minutes 61` | The app writes to Postgres only; this makes new/changed content **searchable**. Without it, search silently goes stale. |
| `genos-demo-cleanup` | `0 3 * * *` | `cleanup_demo_users` | Sweeps `is_demo=True` users >24 h old + their team data + OpenSearch chunks. |
| `genos-judge-sampler` | `0 4 * * *` | `agent_judge_sample` | Samples ~10 % of recent grounded agent runs for the online LLM-as-judge quality trend. |
| `genos-os-maintenance` | `0 5 * * *` | `opensearch_maintain` | Logs chunk-index health and expunges accumulated deleted docs (≥ 5 % share) — the index is update-heavy, and deleted vectors slow the k-NN lane until merged away. |
| `genos-stale-run-reaper` | `30 * * * *` | `reap_stale_agent_runs` | Closes agent runs abandoned mid-stream, so `running` rows don't poison every cost-per-request figure. |
| `genos-ai-cost-report` | `0 6 * * *` | `ai_cost_report --days 1 --alert` | The **budget alarm**. Anthropic and OpenAI bill outside GCP, so a `google_billing_budget` is structurally blind to two of three providers — this is the only cross-provider one that can exist. Quiet until `AI_MONTHLY_BUDGET_JPY` is set. |
| `genos-ai-cost-dashboard-daily` | `15 6 * * *` | `ai_cost_dashboard --days 1 …` | The **record**, not the alarm. See below. |
| `genos-ai-cost-dashboard-weekly` | `30 6 * * 1` | `ai_cost_dashboard --days 7 …` | ″ |
| `genos-ai-cost-dashboard-monthly` | `45 6 1 * *` | `ai_cost_dashboard --last-month …` | ″ |

### AI cost dashboards (`ai-cost-reports.tf`)

Three cadences render the cost ledger as a self-contained HTML page and write
it into the **private** `${project_id}-ai-cost-reports` bucket, mounted via a
GCS FUSE volume (which is why these jobs — and only these — run
`EXECUTION_ENVIRONMENT_GEN2`). Each writes two objects into its own directory:

```text
gs://<project>-ai-cost-reports/{daily,weekly,monthly}/
    ai-cost-YYYY-MM-DD.html   the immutable record; the date is the LAST DAY
                              THE REPORT COVERS, not the day it ran
    latest.html               a stable name a runbook can point at
```

Separate directories because all three produce a `latest.html`. The monthly job
uses `--last-month` rather than `--days 31` because **provider invoices are
calendar months** and reconciling against them is the ledger's purpose.

The bucket is private with `public_access_prevention = enforced`. The pages
are **totals only**: `--by-user` is not passed and the command refuses it with
`--archive-dir` (MIP-1791), because the bucket keeps pages after account
deletion. Retention is a lifecycle rule: delete after **400 days** (the pages
are not reproducible — the command renders windows relative to *now* — so they
are the only history, kept for a year of invoice reconciliation), plus a
one-time purge of everything created before `var.ai_cost_purge_before` (pages
written while they still carried user ids).

The production bucket survived the 2026-07-30 destroy **outside terraform
state**, so apply the rule to it with gcloud (no terraform needed):

```bash
BUCKET=<project>-ai-cost-reports
sed "s/__PURGE_BEFORE__/<DAY_AFTER_DEPLOY, YYYY-MM-DD>/" infra/gcp/ai-cost-reports-lifecycle.json > /tmp/lc.json
gcloud storage buckets update "gs://${BUCKET}" --lifecycle-file=/tmp/lc.json
gcloud storage buckets describe "gs://${BUCKET}" --format="json(lifecycle_config)"
```

Run it only AFTER the api change is deployed on **all three** cron services
(`ai-cost-dashboard-daily/-weekly/-monthly`), and use the day after that deploy
as the date (a page written on or after it is never purged, so it must already
be totals only). Notes:

- Rules take up to 24 h to act. Check after a day:
  `gcloud storage ls -l "gs://${BUCKET}/**"` (nothing older than the date) and
  confirm no remaining object contains "Top users".
- The purge also deletes each folder's current `latest.html` and all dated
  history (not regenerable). After the date, re-run the weekly and monthly
  crons once so `latest.html` and `ai-cost-<last month>.html` exist again.
- GCS soft delete keeps deleted objects 7 days by default; if that is not
  acceptable, `gcloud storage buckets update "gs://${BUCKET}" --clear-soft-delete`.
  Object versioning must stay off, or old copies would survive deletion. If the terraform is ever re-applied, `terraform import` the bucket
first (`google_storage_bucket.ai_cost_reports`).

⚠️ **These render an empty page until `AI_COST_METER = "true"` in
`local.job_env` (jobs.tf) *and* `cloudrun.tf`.** The meter ships off and
collects nothing while off; the empty page says so rather than looking broken.

Download one without the console:
`gcloud storage cp gs://<project>-ai-cost-reports/daily/latest.html .`

> **Reindexer embedding provider must match the api.** The reindexer writes
> *document* vectors; the api embeds the *query* at search time. Both are pinned
> to `EMBEDDING_PROVIDER=vertex` here (via `local.job_env`). Diverge, and the
> k-NN lane returns noise — only BM25 keeps working. This is the #1 reindexer
> footgun; keep them in lockstep.

**Job images.** No CI owns the job images yet, so — unlike the services — they
are **not** under `ignore_changes`: `terraform apply` keeps them synced to
`var.images.api`. A `:latest` tag is resolved to a digest at apply time, so to
move a job onto a newer api build, re-apply or:
`gcloud run jobs update genos-reindexer --region asia-northeast1 --image <ref>`.

**First-fire auth check (do this once after apply).** Cloud Scheduler mints an
OAuth token as `genos-scheduler` to call the Cloud Run Admin API. This works out
of the box — `roles/cloudscheduler.serviceAgent` can mint tokens for
same-project SAs. If a trigger **403s**, grant the scheduler service agent
`roles/iam.serviceAccountTokenCreator` on the `genos-scheduler` SA and retry.
Verify without waiting for the schedule:

```bash
gcloud run jobs execute genos-reindexer --region asia-northeast1        # runs the job directly
gcloud scheduler jobs run genos-reindexer --location asia-northeast1     # exercises the scheduler→job auth path
gcloud scheduler jobs describe genos-reindexer --location asia-northeast1 --format='value(status)'
```

## Verify — the app must *work*, not just deploy

`terraform validate` can't catch these; check each after apply:

1. **Services up:** `curl -sS "$(terraform output -raw api_url)/..."` returns 200; frontend loads.
2. **Vertex model + region:** confirm `gemini-3.5-flash` **and** the embedding model are actually served on Vertex in `asia-northeast1`. If the LLM call 404s on a model the region doesn't serve (e.g. a `*-preview` pro model), set `vertex_llm_location = "global"` (LLM only — leaves embeddings put). If the *embedding* model itself 404s, move both with `vertex_location = "us-central1"` and re-apply, then re-check step 3. (Otherwise you just trade one 404 for another.)
3. **Vector search returns hits (the 1536-vs-3072 trap):** after the Vertex reindex, run a real **Spotlight ask** and confirm the `search_knowledge_base` tool comes back with results — a dimension mismatch fails **silently** (empty results, no error). This is the agent's core tool; don't assume it.
4. **Full agent loop:** ask → multi-step tool use → an **approval-gated write** (e.g. "create a task…") → cited answer.

```bash
terraform fmt -check && terraform validate
```
