# Railway Deploy (CLI)

End-to-end instructions for deploying every app in this repo to Railway from the command line.

## Topology

One Railway project, 6 services, all built from this repo (plus Postgres):

| Service          | Root Directory     | Config Path                      | Builder            |
| ---------------- | ------------------ | -------------------------------- | ------------------ |
| `frontend`       | `frontend/weikiy`  | `frontend/weikiy/railway.toml`   | Nixpacks (Node)    |
| `backend-flask`  | `/` (repo root)    | `backend/railway.toml`           | Nixpacks (Pipenv)  |
| `backend-django` | `/` (repo root)    | `backend_django/railway.toml`    | Nixpacks (Pipenv)  |
| `backend-collab` | `backend_collab`   | `backend_collab/railway.toml`    | Nixpacks (Node)    |
| `opensearch`     | n/a (Docker image) | n/a                              | Docker image       |
| `Postgres`       | n/a (DB plugin)    | n/a                              | Railway template   |

The two Python services share the root `Pipfile` / `Pipfile.lock`, so they both build from repo root and select the right `railway.toml` via "Config-as-code Path". `opensearch` runs the upstream `opensearchproject/opensearch` image with a persistent Volume — see §4.5 below.

---

## 0. One-time setup

```bash
# Install the Railway CLI (macOS)
brew install railway

# Login (opens browser)
railway login

# (Optional) verify
railway whoami
```

If you prefer not to use Homebrew:

```bash
npm i -g @railway/cli
# or
curl -fsSL https://railway.com/install.sh | sh
```

---

## 1. Create the project & link the repo

From the repo root:

```bash
cd /Users/ken.kamiya/Personal/chat-app-prototype

# Create an empty project and link this directory to it
railway init -n chat-app-prototype

# Link this directory to the freshly-created project for subsequent commands
railway link
```

`railway link` will prompt you to pick the project, environment (`production`), and—when relevant—the service to operate on.

---

## 2. Add the Postgres database

```bash
railway add --database postgres
```

This provisions a Postgres service named `Postgres` and exposes:

- `DATABASE_URL`
- `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`

Confirm:

```bash
railway status
railway variables --service Postgres
```

---

## 3. Generate shared secrets once

We'll reuse these in the variable commands below.

```bash
export JWT_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export FLASK_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export DJANGO_SECRET=$(openssl rand -base64 48 | tr -d '\n')
```

> **Important:** `JWT_SECRET` MUST be identical across `backend-flask`, `backend-django`, and `backend-collab` or auth between the three will fail.

---

## 4. Create each app service

Each service is created from the same GitHub repo. We use `railway add` with a service name, then immediately set its source config (Root Directory + Config Path) and variables.

> **Note:** if `railway add --service` doesn't accept the `--source` flag in your CLI version, create the service with `railway add --service <name>`, then go to the dashboard once to point the service at this GitHub repo. Everything else below is fully scriptable from the CLI.

### 4.1 backend-django

```bash
railway add --service backend-django

railway variables \
  --service backend-django \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=\${{RAILWAY_PUBLIC_DOMAIN}}"

# Generate a public domain so we can reference it from other services
railway domain --service backend-django
```

### 4.2 backend-flask

```bash
railway add --service backend-flask

railway variables \
  --service backend-flask \
  --set "FLASK_SECRET_KEY=$FLASK_SECRET" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "DJANGO_BASEURL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2"

railway domain --service backend-flask
```

### 4.3 backend-collab

```bash
railway add --service backend-collab

railway variables \
  --service backend-collab \
  --set "JWT_SECRET=$JWT_SECRET" \
  --set "PG_HOST=\${{Postgres.PGHOST}}" \
  --set "PG_PORT=\${{Postgres.PGPORT}}" \
  --set "PG_DATABASE=\${{Postgres.PGDATABASE}}" \
  --set "PG_USER=\${{Postgres.PGUSER}}" \
  --set "PG_PASSWORD=\${{Postgres.PGPASSWORD}}"

railway domain --service backend-collab
```

### 4.4 opensearch (search engine backing store for the agent)

The `backend-django` agent feature talks to OpenSearch on every `search_knowledge_base` tool call. Without this service the agent loop crashes when it tries to retrieve. We run the upstream Docker image as its own Railway service with a Volume for the data directory.

```bash
railway add --service opensearch --image opensearchproject/opensearch:3.6.0

railway variables \
  --service opensearch \
  --set "cluster.name=semantic-search-cluster" \
  --set "node.name=opensearch" \
  --set "discovery.type=single-node" \
  --set "bootstrap.memory_lock=true" \
  --set "OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m" \
  --set "DISABLE_INSTALL_DEMO_CONFIG=true" \
  --set "DISABLE_SECURITY_PLUGIN=true"
```

> Heap sized at 512m for a Hobby-plan single replica. Bump to 1024m if the Railway service runs out of memory under load (Railway shows the OOM in the deploy log as `Killed`).

> `DISABLE_SECURITY_PLUGIN=true` mirrors local-dev: the cluster speaks plain HTTP with no auth. **Acceptable only because the service is on a private Railway network**, never exposed publicly. If you ever generate a public domain for this service, immediately turn the security plugin back on and provision creds — otherwise the cluster is open-world readable/writable.

**One-time dashboard config** (CLI doesn't expose volumes or private networking):

1. `railway open` → `opensearch` service → **Settings → Volumes → New Volume**
   - **Mount path**: `/usr/share/opensearch/data`
   - **Size**: 1 GB (resize later if needed)
2. Same service → **Settings → Networking** → make sure the public domain is **disabled**. Only the private Railway DNS name (`opensearch.railway.internal:9200`) should be reachable.

After the volume is attached and the container restarts, the service exposes itself on the private network as `opensearch.railway.internal:9200`. We point `backend-django` at it in §4.6.

### 4.5 frontend

The frontend's `VITE_*` variables are baked into the bundle at **build time**, so set them before triggering the first deploy. They reference the three backend domains we just generated.

```bash
railway add --service frontend

railway variables \
  --service frontend \
  --set "VITE_API_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_API_DJANGO_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_DJANGO_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_MEDIA_ROOT_DJANGO=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/media" \
  --set "VITE_WS_BASE_URL=wss://\${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_COLLAB_URL=wss://\${{backend-collab.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_VAPID_PUBLIC_KEY=BAw9moJxvztZmoIil3wuNr-q52xaUcwOlKfKc3F1WMvfjF_bi_Xf7HCIT3w2Td7BOTSw3zJvyUplp-coule3vAM"

railway domain --service frontend
```

> The `${{service.VAR}}` syntax is Railway's reference-variable interpolation. The `\` in front escapes it so your shell doesn't try to expand it before sending it to Railway.


```bash
railway variables \
  --service backend-django \
  --set "CSRF_TRUSTED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "CORS_ALLOWED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"

railway variables \
  --service backend-flask \
  --set "CORS_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"
```

### 4.6 Search engine + agent env vars on `backend-django`

The agent stack (Spotlight + `search_knowledge_base` tool + the four write tools) needs three sets of variables on `backend-django`. None of the per-phase tuning knobs are required — they all have safe defaults — but the three credentials and the OpenSearch host pointer are non-negotiable.

#### 4.6.1 OpenSearch pointer

```bash
railway variables \
  --service backend-django \
  --set "OPENSEARCH_HOST=opensearch.railway.internal" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false"
```

`opensearch.railway.internal` is the Railway private-DNS name for the service we created in §4.4. Plain HTTP is fine because the traffic never leaves the private network.

#### 4.6.2 OpenAI embeddings

Used by the chunker (writes embeddings into OpenSearch during reindex) and the search lane (embeds the user query for vector search). Without this var, the vector lane silently degrades to keyword-only.

```bash
railway variables \
  --service backend-django \
  --set "OPENAI_API_KEY=sk-..."
```

#### 4.6.3 Gemini via Vertex AI

The agent loop (Phase 3+) uses the Gemini SDK in Vertex mode. Railway has no host-volume mounts, so the service-account JSON has to be delivered as an env var. The Dockerfile decodes it on container start (see `backend_django/Dockerfile`).

Encode the SA key:

```bash
# On your laptop, with the gemini-sa.json downloaded from GCP:
SA_B64=$(base64 -i /path/to/gemini-sa.json | tr -d '\n')
```

Then set the variables:

```bash
railway variables \
  --service backend-django \
  --set "GEMINI_USE_VERTEX=true" \
  --set "GEMINI_PROJECT=your-gcp-project-id" \
  --set "GEMINI_LOCATION=us-central1" \
  --set "GEMINI_MODEL=gemini-2.5-flash" \
  --set "GEMINI_SERVICE_ACCOUNT_FILE=/tmp/gemini-sa.json" \
  --set "GEMINI_SA_BASE64=$SA_B64"
```

`/tmp/gemini-sa.json` is the path the Dockerfile's `CMD` writes to when `GEMINI_SA_BASE64` is set. The SA needs `roles/aiplatform.user` in the GCP project; everything else is read at request time.

> **Don't commit the SA JSON or its base64.** Both forms are credentials. `GEMINI_SA_BASE64` lives in Railway's encrypted variable store only.

> **Alternative (simpler) — Gemini AI Studio API key:** drop the four `GEMINI_USE_VERTEX/PROJECT/LOCATION/SA_BASE64` vars and instead set `GEMINI_API_KEY=AIza...` from `https://aistudio.google.com/apikey`. No service account, no Vertex billing. The code picks whichever mode is configured; setting both is fine — Vertex wins.

#### 4.6.4 Optional — Claude as a fallback / alternate provider

If you want the option to flip `LLM_PROVIDER=claude` at runtime:

```bash
railway variables \
  --service backend-django \
  --set "CLAUDE_API_KEY=sk-ant-..." \
  --set "CLAUDE_MODEL=claude-sonnet-4-6"
```

Leave `LLM_PROVIDER` unset to default to Gemini; set `LLM_PROVIDER=claude` to switch.

#### 4.6.5 Optional — RAG quality knobs

All have defaults that match local dev. Only set on Railway if you want to override.

| Env var | Default | When to set |
|---|---|---|
| `RAG_FRESHNESS_HALF_LIFE_DAYS` | `90` | Tighten recency boost (`30`) or disable (`0`) |
| `RAG_DEDUP_BY_HASH` | `true` | Set `false` only to compare |
| `RAG_USE_RERANKER` | `false` | Set `true` to enable LLM-as-judge reranking (adds ~500ms per search) |
| `RAG_RERANK_INPUT_K` | `20` | Top-K candidates sent to the reranker |
| `RAG_RERANK_OUTPUT_K` | `10` | Top-K returned from the reranker |
| `RAG_CHAT_CONTEXT_WINDOW` | `2` | Preceding messages folded into each chat-message chunk's `search_text`. Change requires a reindex. |
| `RAG_USE_QUERY_REWRITE` | `false` | Set `true` to expand agent queries into N LLM-generated variants before retrieval |
| `RAG_REWRITE_NUM_VARIANTS` | `3` | Variants per query when rewrite is on |
| `SESSION_MAX_PRIOR_TURNS` | `3` | How many prior Q&A pairs to thread into multi-turn Spotlight |
| `SESSION_TTL_MINUTES` | `30` | Idle minutes before a Spotlight session is considered expired |
| `AGENT_MAX_STEPS` | `5` | Tool-call cap per agent run |

#### 4.6.6 First reindex (one-time, after the first deploy)

The OpenSearch index is empty after the service starts. Run two commands once to bootstrap it from Postgres:

```bash
# 1. Create the physical index + alias. Idempotent — safe to re-run.
railway run --service backend-django \
  -- pipenv run python backend_django/manage.py opensearch_setup

# 2. Full reindex: walks every chat / task / note in Postgres, chunks
# them, embeds the chunks via OpenAI, and writes them to OpenSearch.
# Takes 30 sec – a few minutes depending on workspace size.
railway run --service backend-django \
  -- pipenv run python backend_django/manage.py opensearch_reindex
```

After this you can run incremental passes manually:

```bash
railway run --service backend-django \
  -- pipenv run python backend_django/manage.py opensearch_reindex --since-minutes 10
```

The `RagChunk` tracking table makes the reindex idempotent: chunks whose `text_hash` hasn't changed are skipped (zero embedding cost, zero OpenSearch write). Re-running is cheap.

You don't want to run this by hand forever. See §4.7 for the scheduled-cron service that does it automatically.

### 4.7 opensearch-reindexer (cron job, ongoing incremental indexing)

The `backend-django` service writes to Postgres at write time but does NOT push into OpenSearch synchronously — that would put OpenAI embedding latency on every user request. Instead, a separate Railway cron service runs `manage.py opensearch_reindex --since-minutes 11` every 10 minutes, picking up everything that changed since the last pass.

Source-of-truth for the schedule lives in [`backend_django/railway-reindexer.toml`](../backend_django/railway-reindexer.toml):

```toml
[deploy]
cronSchedule = "*/10 * * * *"
startCommand = "python backend_django/manage.py opensearch_reindex --since-minutes 11"
restartPolicyType = "NEVER"
```

The 1-minute overlap (`--since-minutes 11` vs `*/10 *`) covers the gap between cron ticks — a row updated 0.5 sec before the previous run kicked off is still inside the window the next run scans. Idempotency in `ingestion.py` makes the overlap harmless.

#### Create the service

```bash
railway add --service opensearch-reindexer

# Same env vars as backend-django — the reindexer queries Postgres,
# calls OpenAI for embeddings, and writes to OpenSearch. Reuse the
# `$GEMINI_SA_B64` value from §4.6.3 (no Vertex calls happen during
# reindex, but the settings module still parses the config).
railway variables --service opensearch-reindexer \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "OPENSEARCH_HOST=opensearch.railway.internal" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false" \
  --set "OPENAI_API_KEY=sk-..."
```

> **Why the same secrets**: `manage.py opensearch_reindex` imports the same `apis.settings` module the web service does. Anything that module reads at startup must be defined. The JWT / Django secret keys aren't *used* by the reindex command but their absence at import time raises.

#### One-time dashboard config

```text
Service → Settings → Source:
  Root Directory:        /
  Config-as-code Path:   backend_django/railway-reindexer.toml
  GitHub repo:           (connect this repo, same as backend-django)
```

After save, Railway picks up the `cronSchedule` from the toml and will run the service on the schedule. The first run fires immediately on save; subsequent runs follow the cron expression.

#### Verify

```bash
# Check deploy log of the most recent cron run
railway logs --service opensearch-reindexer --lines 200
```

Expected tail: `Ingestion done: {"entities_processed": N, "chunks_total": M, "chunks_new": ..., "chunks_changed": ..., "chunks_unchanged": ..., "chunks_deleted": ...}`. Most ticks on a quiet workspace will show all-zeros — that's correct; nothing changed.

#### Tuning the cadence

| Workload | Recommended schedule | `--since-minutes` |
|---|---|---|
| Personal / low-write | `*/30 * * * *` (every 30 min) | `31` |
| Team / steady-write | `*/10 * * * *` (every 10 min, default) | `11` |
| Aggressive freshness | `*/2 * * * *` (every 2 min) | `3` |

Tighter cadence costs more (each tick spins up a container) but shortens the gap between "user saves a task" and "agent can find it". The Phase 6 freshness multiplier already biases the ranker toward recent edits, so 10-minute cadence is usually enough.

#### Triggering a full reindex (rare)

After a chunker change (Phase 9 is the canonical example), the incremental path won't re-process rows whose `ts_updated_at` hasn't moved. Force a full pass by-passing the cron service:

```bash
railway run --service opensearch-reindexer \
  -- pipenv run python backend_django/manage.py opensearch_reindex
```

This runs once in the same Railway environment as the cron, then exits. The next scheduled tick resumes the incremental cadence.

---

## 5. Point each service at its `Root Directory` (one-time, dashboard)

The CLI doesn't currently expose a per-service "Root Directory" / "Watch Paths" setter, so do this once in the dashboard:

1. Open the project: `railway open`
2. For each service → **Settings → Source**:

   | Service                | Root Directory     | Config-as-code Path                     |
   | ---------------------- | ------------------ | --------------------------------------- |
   | `frontend`             | `frontend/weikiy`  | _(blank — auto-detects `railway.toml`)_ |
   | `backend-collab`       | `backend_collab`   | _(blank — auto-detects `railway.toml`)_ |
   | `backend-flask`        | `/`                | `backend/railway.toml`                  |
   | `backend-django`       | `/`                | `backend_django/railway.toml`           |
   | `opensearch-reindexer` | `/`                | `backend_django/railway-reindexer.toml` |

   > **Important rule:** Config-as-code Path is interpreted **relative to Root Directory**, not relative to the repo. If Root Directory already points at the folder that contains `railway.toml`, leave Config Path **blank**. Setting both produces an error like `config file frontend/weikiy/railway.toml does not exist` (Railway looks for `frontend/weikiy/frontend/weikiy/railway.toml`).

   Also connect each service to the GitHub repo (`Settings → Source → Connect Repo`) if you skipped that during `railway add`.

(If you'd rather skip this dashboard step, use `railway up` from each subdirectory instead; see **Alternative: deploy local code** below.)

---

## 6. First deploy

After the GitHub repo is connected, Railway auto-deploys on every push to your default branch. To trigger an immediate deploy without pushing:

> Better to deploy via UI!!
> The `railway up` commands below got failed.

```bash
railway up --service backend-django --detach
railway up --service backend-flask  --detach
railway up --service backend-collab --detach
railway up --service frontend       --detach
```

`railway up` uploads the current working directory and deploys. Run each from the repo root (the per-service `railway.toml` defines what to build).

Tail logs:

```bash
railway logs --service backend-django
railway logs --service frontend
```

---

## 7. Verify

```bash
# Public URLs
railway domain --service frontend
railway domain --service backend-django
railway domain --service backend-flask
railway domain --service backend-collab

# All variables for a service
railway variables --service backend-django

# Open the project canvas in a browser
railway open
```

Smoke test:

- `curl -i -X POST https://<backend-django-domain>/api/v2/user/signup/ -H "Content-Type: application/json" -d '{}'` should return a DRF JSON `400` ("This field is required…"). That proves gunicorn + Django + DRF are all wired up. (`/admin/` is intentionally disabled in this project, so don't use it as a smoke test.)
- `curl -i https://<backend-flask-domain>/health` should return `{"status":"ok"}`.
- `curl -I https://<frontend-domain>` should return `200`.
- Browser DevTools → Network on the frontend should show successful `wss://` connects to flask + collab.

---

## Stopping and restarting services to save cost

Railway charges by **active CPU/memory + egress**, so any container that isn't running costs $0. There are three ways to pause this project, ordered from simplest to most granular.

### Option A — Pause the entire project (recommended for full-day breaks)

Dashboard: **Project Settings → Danger Zone → Pause Project**.

- All 5 services (frontend, flask, django, collab, Postgres) stop simultaneously.
- All env vars, deployments, domains, and Postgres data are retained.
- To restart: same screen → **Resume Project**. Each service redeploys its last known build (no rebuild from source).

This is one click stop / one click resume. Ideal if you only use the project on weekdays / during dev sessions.

### Option B — Stop only the app services, keep Postgres running

Useful when you want the database reachable (e.g., to inspect data via `railway connect Postgres`) but not pay for the four app services.

```bash
# Stop (removes the running deployment for each app service; service config + env vars retained)
railway down --service frontend       --yes
railway down --service backend-flask   --yes
railway down --service backend-django  --yes
railway down --service backend-collab  --yes

# Restart (redeploys each service's last successful build, no GitHub push needed)
railway redeploy --service frontend       --yes
railway redeploy --service backend-flask   --yes
railway redeploy --service backend-django  --yes
railway redeploy --service backend-collab  --yes
```

Postgres keeps running (a few cents/day on Hobby). If you also want Postgres off, pause the whole project (Option A) — `railway down` on a database service is not supported.

### Option C — Auto-sleep on inactivity (Pro plan)

If you're on the Pro plan, enable **App Sleeping** per service: Service → **Settings → Deploy → Serverless / App Sleeping**. Replicas scale to 0 after a configurable idle period and cold-start on the next request. Not available on Hobby.

### Convenience aliases

Drop these into your `~/.zshrc` (or wherever) so you don't have to remember the four service names:

```bash
chat_stop() {
  railway link  # ensure linked to this project
  for svc in frontend backend-flask backend-django backend-collab; do
    railway down --service "$svc" --yes
  done
  echo "Stopped 4 app services. Postgres still running. Use 'railway open' to pause the whole project including DB."
}

chat_start() {
  railway link
  for svc in backend-django backend-flask backend-collab frontend; do
    railway redeploy --service "$svc" --yes
  done
  echo "Restarted 4 app services."
}
```

Order matters slightly: bring `backend-django` back first so `frontend`'s VITE_* references resolve correctly, and `frontend` last.

### Verifying things are off

```bash
railway status
# Or check the dashboard — every service card should show "Removed" / "Sleeping" / no active deployment.
```

### One thing that does NOT save cost

Generated domains stay attached even when the service is stopped — but **domains alone are free**. You don't need to delete or unbind them.

---

## Alternative: deploy local code (no GitHub)

If you skip the GitHub integration entirely and want to push the working tree directly:

```bash
# from repo root, target a specific service
railway up --service backend-django

# from each subdir for the others
cd frontend/weikiy   && railway up --service frontend       && cd -
cd backend_collab    && railway up --service backend-collab && cd -
```

For the Python services, always run `railway up --service backend-flask` / `backend-django` from the **repo root** so the shared `Pipfile` is included.

---

## Common operations

```bash
railway status                                  # current project + linked service
railway logs --service <name> --lines 200       # last 200 log lines
railway logs --service <name> --deployment      # build/deploy logs
railway redeploy --service <name>               # redeploy current deployment
railway down --service <name>                   # remove the latest deployment

# Run a one-off command against a deployed service (uses its env vars)
railway run --service backend-django -- pipenv run python backend_django/manage.py createsuperuser

# Connect to the database
railway connect Postgres
```

---

## Troubleshooting

### "No start command detected" on every service

Railway's default builder is **Railpack** (the successor to Nixpacks). Railpack autodetects a start command only when it can read your `railway.toml`. If you see this error on all four services, your services aren't pointing at their toml file. Fix:

1. Open each service → **Settings → Source** and set Root Directory + Config-as-code Path:

   | Service          | Root Directory     | Config-as-code Path                 |
   | ---------------- | ------------------ | ----------------------------------- |
   | `frontend`       | `frontend/weikiy`  | _(leave blank — auto-detected)_     |
   | `backend-collab` | `backend_collab`   | _(leave blank — auto-detected)_     |
   | `backend-flask`  | `/`                | `backend/railway.toml`              |
   | `backend-django` | `/`                | `backend_django/railway.toml`       |

2. Redeploy each service. The build log should show `Using config from <path>/railway.toml` near the top.

### `Error: config file frontend/weikiy/railway.toml does not exist`

Path-doubling. The **Config-as-code Path** field is **relative to Root Directory**, not to the repo root. If you've already set Root Directory to `frontend/weikiy`, Config Path must be blank or just `railway.toml` — otherwise Railway looks for `frontend/weikiy/frontend/weikiy/railway.toml`.

Same rule for `backend-collab`: if Root Directory = `backend_collab`, leave Config Path blank.

Only services with Root Directory = `/` (the two Python ones) need a Config Path that includes a sub-folder (e.g. `backend/railway.toml`).

### Config-as-code field is missing from the UI

Some Railpack-only accounts hide the Config Path field. As a fallback, set the start/build commands directly in **Settings → Deploy** and **Settings → Build**:

| Service          | Custom Build Command                                                                                              | Custom Start Command                                                                                                                                                |
| ---------------- | ----------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend`       | `npm ci && npm run build`                                                                                         | `npx serve -s dist -l $PORT`                                                                                                                                        |
| `backend-flask`  | _(default)_                                                                                                       | `pipenv run python backend/app.py`                                                                                                                                  |
| `backend-django` | `pipenv install --deploy --ignore-pipfile && pipenv run python backend_django/manage.py collectstatic --noinput`  | `pipenv run python backend_django/manage.py migrate --noinput && pipenv run gunicorn apis.wsgi:application --chdir backend_django --bind 0.0.0.0:$PORT --workers 3` |
| `backend-collab` | `npm ci --omit=dev`                                                                                               | `node server.js`                                                                                                                                                    |

These dashboard values override `railway.toml`.

### Build picks Railpack but you want Nixpacks (or vice-versa)

`Settings → Build → Builder` lets you flip between **Nixpacks**, **Railpack**, **Dockerfile**, and **Buildpacks**. Both Nixpacks and Railpack read `[deploy].startCommand` from `railway.toml`, so either works for this repo.

### Python service can't find `Pipfile`

If you set Root Directory to `backend/` or `backend_django/`, Railway won't see the root `Pipfile`. Set Root Directory back to `/` and use the Config-as-code Path column above.

### Flask healthcheck fails with "service unavailable" forever

The Flask app in this repo is a pure Socket.IO server with no HTTP routes, so any healthcheck path returns 404 → Railway marks the service unhealthy. Fixed by adding `/health` and `/` routes in `backend/app.py` and pointing `healthcheckPath` at `/health` in `backend/railway.toml`.

If you're seeing the same on a different service, either add a 200-returning route or remove `healthcheckPath` from the toml entirely.

### Django build "fails" but log shows no error

Railway truncates the build-log preview. Get the full log from the deployment page (**Deployments → failed deployment → Build Logs**) or run `railway logs --service backend-django --deployment`. Common culprits once you can see the rest:

- `pipenv install --deploy --ignore-pipfile` aborts because Railway's pipenv version is older than the one that wrote `Pipfile.lock`. Workaround: use `pipenv install --skip-lock` (in `backend_django/railway.toml` already).
- `Pipfile` pins `python_full_version = "3.9.6"` — Python 3.9 is EOL since Oct 2025 and Railway's runtime image doesn't ship that exact patch. Symptom is the runtime log spamming `Python 3.9.6 was not found on your system. Neither 'pyenv' nor 'asdf' could be found to install Python.` Fix: replace the `[requires]` block in `Pipfile` with just `python_version = "3.11"` and re-lock (`docker cp Pipfile python:/tmp/work/ && docker exec -w /tmp/work python pipenv lock --python /usr/local/bin/python && docker cp python:/tmp/work/Pipfile.lock ./`). One change fixes both Flask and Django since they share the lockfile.
- A successful build can still fail at startup. Check **Deploy Logs** (separate tab from Build Logs) — that's where missing env vars, failed migrations, and `gunicorn` import errors show up.

### Frontend builds but page is blank / API calls 404

`VITE_*` variables are baked at **build time**. After changing one, redeploy: `railway redeploy --service frontend`.

### Frontend hits `https://api/v2/...` (no hostname) — reference variable resolved to empty

If `VITE_API_BASE_URL` is set to `https://${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2` and the reference resolves to empty (e.g., service-name mismatch, or the Django domain wasn't generated when the build ran), the bundled URL becomes `https:///api/v2`. Browsers/axios then parse that as host=`api`, path=`/v2`, hence requests go to `https://api/v2/...` and DNS-fail.

Diagnose:

```bash
railway variables --service frontend | grep VITE_
railway status                             # confirm exact service names
railway domain --service backend-django    # confirm domain exists
```

Most reliable fix is to bake the **literal** domains into the variables (references are great for runtime env vars, but VITE_* are build-time and should be deterministic):

```bash
DJANGO_DOMAIN="$(railway domain --service backend-django | tail -1 )"
DJANGO_DOMAIN="${DJANGO_DOMAIN#🚀 }"
DJANGO_DOMAIN="${DJANGO_DOMAIN#https://}"
DJANGO_DOMAIN="${DJANGO_DOMAIN#http://}"
FLASK_DOMAIN="$(railway domain --service backend-flask | tail -1)"
FLASK_DOMAIN="${FLASK_DOMAIN#🚀 }"
FLASK_DOMAIN="${FLASK_DOMAIN#https://}"
FLASK_DOMAIN="${FLASK_DOMAIN#http://}"
COLLAB_DOMAIN="$(railway domain --service backend-collab | tail -1)"
COLLAB_DOMAIN="${COLLAB_DOMAIN#🚀 }"
COLLAB_DOMAIN="${COLLAB_DOMAIN#https://}"
COLLAB_DOMAIN="${COLLAB_DOMAIN#http://}"

echo $DJANGO_DOMAIN
echo $FLASK_DOMAIN
echo $COLLAB_DOMAIN

railway variables --service frontend \
  --set "VITE_API_BASE_URL=https://$DJANGO_DOMAIN/api/v2" \
  --set "VITE_API_DJANGO_BASE_URL=https://$DJANGO_DOMAIN/api/v2" \
  --set "VITE_DJANGO_URL=https://$DJANGO_DOMAIN" \
  --set "VITE_MEDIA_ROOT_DJANGO=https://$DJANGO_DOMAIN/media" \
  --set "VITE_WS_BASE_URL=wss://$FLASK_DOMAIN" \
  --set "VITE_COLLAB_URL=wss://$COLLAB_DOMAIN"

railway redeploy --service frontend --yes
```

After redeploy, hard-reload the browser (the old bundle is cached) and confirm in DevTools → Network that requests now go to `https://<DJANGO_DOMAIN>/api/v2/...`.

### Socket.IO / WebSocket blocked by CORS: `No 'Access-Control-Allow-Origin' header is present`

Same root cause as the previous entry: the `CORS_ORIGINS` env var on `backend-flask` was set with a Railway reference like `${{frontend.RAILWAY_PUBLIC_DOMAIN}}` that didn't resolve (e.g., your frontend service is actually named `genos`, not `frontend`). Result: Flask's CORS allow-list is empty → no origin header on the preflight → browser blocks. Same applies to Django's `CSRF_TRUSTED_ORIGINS`.

Bake the literal frontend domain into the variables and redeploy:

```bash
# FRONTEND_DOMAIN="$(railway domain --service genos | tail -1)"   # use your actual frontend service name
FRONTEND_DOMAIN="genos.up.railway.app"

# Flask: Socket.IO + REST CORS
railway variables --service backend-flask \
  --set "CORS_ORIGINS=https://$FRONTEND_DOMAIN"
railway redeploy --service backend-flask --yes

# Django: CSRF allow-list
railway variables --service backend-django \
  --set "CSRF_TRUSTED_ORIGINS=https://$FRONTEND_DOMAIN"
railway redeploy --service backend-django --yes
```

Multiple origins are supported — comma-separated, no spaces:

```bash
railway variables --service backend-flask \
  --set "CORS_ORIGINS=https://genos.up.railway.app,http://localhost:3000"
```

Code-side fixes that go with this (already applied in the repo, mentioned for completeness):

- `backend/app.py` was using `CORS(app, responses={...})` — typo, should be `resources`. Plus `*` is invalid with `supports_credentials=True`. Fixed to use `Config.CORS_ORIGINS` as the explicit origin list.
- `backend/config/config.py` now parses `CORS_ORIGINS` as a comma-separated list (with `"*"` still supported as the only string value).

Verify it's working: in the browser DevTools → Network tab → click on the failing `/socket.io/?...` polling request → response headers should now show `Access-Control-Allow-Origin: https://<your-frontend-domain>`.

### Frontend build fails with `EBUSY: resource busy or locked` on `node_modules/.vite`

Railpack mounts `node_modules` (and its sub-dirs like `.vite`) as **buildkit cache mounts** between builds. You can't `rm -rf` a mount point, so `npm ci` (which always wipes `node_modules` first) fails with EBUSY. `rm -rf node_modules` from a custom build command fails for the same reason.

The fix is to **not delete the mount**. Use `npm install` instead of `npm ci`:

```toml
[build]
buildCommand = "npm install --no-audit --no-fund && npm run build"
```

`npm install` reconciles `node_modules` in place. As long as your `package-lock.json` is committed and in sync (see next entry), it installs the exact same tree `npm ci` would have.

Side fix already applied: `.vite/` is now in `frontend/weikiy/.gitignore` and the previously-committed `.vite/deps/*` files were untracked, so future clones don't ship a vite cache.

### `npm ci` fails with "Missing: <pkg> from lock file" / "package.json and package-lock.json are not in sync"

You added a dependency to `package.json` without running `npm install` to refresh `package-lock.json`. `npm ci` (used by Nixpacks/Railpack) is strict — it refuses to install if the two files disagree.

Fix:

```bash
# from frontend/weikiy (or via the running react container)
npm install --package-lock-only --no-audit --no-fund

git add package-lock.json
git commit -m "Sync package-lock.json"
git push
```

If you don't have a local node toolchain, use the dev container:

```bash
docker exec -w /app/weikiy react npm install --package-lock-only --no-audit --no-fund
```

The same rule applies to the root `Pipfile` / `Pipfile.lock` — adding a Python dep without `pipenv lock` will break the Django service's `pipenv install --deploy --ignore-pipfile`.

---

## Persistent media (user uploads) on `backend-django`

User-uploaded files (avatars, chat attachments, note attachments, task attachments) are written to `MEDIA_ROOT`, which defaults to `/app/backend_django/uploads` inside the container. Two prod-only details that aren't true in local dev:

1. Railway containers have an **ephemeral filesystem**. Without a volume, every deploy / container recycle wipes everything that was uploaded.
2. The `/media/<path>` URL is now wired in `apis/urls.py` for both dev and prod. Before that fix it was DEBUG-only, so prod requests for `/media/...` 404'd even when files were on disk.

For MVP we attach a Railway **Volume** so `MEDIA_ROOT` is a persistent disk; Django serves the files directly. When the app outgrows a single replica or needs CDN-quality delivery, swap to object storage — see the upgrade path at the bottom of this section.

### Attach the volume (one-time, dashboard)

1. Open the project: `railway open`
2. Select `backend-django` → **Settings → Volumes → New Volume**
3. **Mount path**: `/app/backend_django/uploads`
   - This matches `MEDIA_ROOT`'s default value, so the code change needs *no* env override. If you'd rather mount somewhere conventional like `/data/uploads`, also set `DJANGO_MEDIA_ROOT=/data/uploads` on the service (step 4).
4. **Size**: 1 GB is plenty for an MVP. You can resize up later without losing data.
5. Save. Railway will restart the service with the volume attached.

If you used a non-default mount path, point Django at it:

```bash
railway variables \
  --service backend-django \
  --set "DJANGO_MEDIA_ROOT=/data/uploads"
railway redeploy --service backend-django --yes
```

### Verify

After redeploy:

```bash
# Upload a profile image from the running app, then:
railway logs --service backend-django --lines 50

# Confirm the file is on the volume — open a shell into the container
railway run --service backend-django -- ls -la /app/backend_django/uploads
# (or your custom DJANGO_MEDIA_ROOT)
```

`curl -I https://<backend-django-domain>/media/<path-stored-in-DB>` should return `200`. If it returns `404`, double-check that `MEDIA_ROOT` matches the volume's mount path and that `apis/urls.py` includes the unconditional `static(MEDIA_URL, …)` line.

### Caveats with the volume approach

- **Single replica only.** Railway volumes don't sync between replicas. The moment you scale `backend-django` past 1 replica, half the requests will hit a container that doesn't have the file. That's the trigger to migrate to object storage.
- **No CDN.** Every `/media/...` hit goes through gunicorn. Fine for MVP traffic, painful at scale.
- **Public access.** `static()` serves the directory openly — anyone with a path can fetch the file. This matches how local dev works today, but if any of your attachments contain private data, gate them behind an authenticated view before going to real production.

### Upgrade path: Cloudflare R2 (or AWS S3) when MVP starts to grow

Cloudflare R2 is the cheapest realistic choice (10 GB free, **zero egress fees**). The migration is a config change, not a rewrite:

1. Add `django-storages[s3]` and `boto3` to `Pipfile`, `pipenv lock`.
2. In `settings.py`, set:

   ```python
   STORAGES = {
       "default": {
           "BACKEND": "storages.backends.s3.S3Storage",
           "OPTIONS": {
               "bucket_name": os.environ["R2_BUCKET"],
               "endpoint_url": os.environ["R2_ENDPOINT"],   # e.g. https://<accountid>.r2.cloudflarestorage.com
               "access_key": os.environ["R2_ACCESS_KEY"],
               "secret_key": os.environ["R2_SECRET_KEY"],
               "region_name": "auto",
               "addressing_style": "path",
               "default_acl": None,                          # R2 ignores ACLs
           },
       },
       "staticfiles": {  # leave whitenoise as-is
           "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
       },
   }
   ```

3. Drop the `static(MEDIA_URL, …)` line from `apis/urls.py` — the bucket (or a CDN like a custom R2 domain) serves `/media/` instead.
4. Frontend: change `VITE_MEDIA_ROOT_DJANGO` to your R2 public URL (e.g. `https://media.yourapp.com`).
5. One-shot copy the contents of the Railway volume up to the bucket with `aws s3 cp --recursive` against the R2 endpoint, then delete the volume.

Same shape for AWS S3 — just different endpoint/credentials and you'll want to budget for egress.

---

## Caveats

- **Single-replica uploads**: see the persistent-media section above. The volume approach we ship by default works for one Django replica only.
- **Flask-SocketIO uses Werkzeug** (`allow_unsafe_werkzeug=True`). OK for a prototype; swap to `eventlet` + `gunicorn -k eventlet` for real load.
- **JWT secret**: must be identical across `backend-flask`, `backend-django`, `backend-collab`. The `$JWT_SECRET` shell variable in the steps above keeps them in sync. If you rotate it, redeploy all three.
- **Python pin**: `Pipfile` requires `python_full_version = 3.9.6`. Nixpacks honors this. Bump to `3.11` if you want Django 5.x.
- **CORS / CSRF**: `CSRF_TRUSTED_ORIGINS` (Django) and `CORS_ORIGINS` (Flask) reference `${{frontend.RAILWAY_PUBLIC_DOMAIN}}`. After the very first deploy of `frontend`, redeploy Django + Flask once so they pick up the resolved domain.
- **Frontend env vars are build-time**: changing a `VITE_*` variable requires a new build (`railway redeploy --service frontend`).

---

## Cheat sheet (entire flow in ~20 commands)

```bash
brew install railway
railway login
cd /Users/ken.kamiya/Personal/chat-app-prototype
railway init -n chat-app-prototype
railway link

railway add --database postgres

export JWT_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export FLASK_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export DJANGO_SECRET=$(openssl rand -base64 48 | tr -d '\n')

# Encode the Vertex AI service-account JSON for delivery via env var
# (Railway has no host volumes). See §4.6.3.
export GEMINI_SA_B64=$(base64 -i /path/to/gemini-sa.json | tr -d '\n')

railway add --service backend-django
railway variables --service backend-django \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=\${{RAILWAY_PUBLIC_DOMAIN}}" \
  --set "CSRF_TRUSTED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "OPENSEARCH_HOST=opensearch.railway.internal" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false" \
  --set "OPENAI_API_KEY=sk-..." \
  --set "GEMINI_USE_VERTEX=true" \
  --set "GEMINI_PROJECT=your-gcp-project-id" \
  --set "GEMINI_LOCATION=us-central1" \
  --set "GEMINI_MODEL=gemini-2.5-flash" \
  --set "GEMINI_SERVICE_ACCOUNT_FILE=/tmp/gemini-sa.json" \
  --set "GEMINI_SA_BASE64=$GEMINI_SA_B64"
railway domain --service backend-django

railway add --service backend-flask
railway variables --service backend-flask \
  --set "FLASK_SECRET_KEY=$FLASK_SECRET" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "DJANGO_BASEURL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "CORS_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"
railway domain --service backend-flask

railway add --service backend-collab
railway variables --service backend-collab \
  --set "JWT_SECRET=$JWT_SECRET" \
  --set "PG_HOST=\${{Postgres.PGHOST}}" \
  --set "PG_PORT=\${{Postgres.PGPORT}}" \
  --set "PG_DATABASE=\${{Postgres.PGDATABASE}}" \
  --set "PG_USER=\${{Postgres.PGUSER}}" \
  --set "PG_PASSWORD=\${{Postgres.PGPASSWORD}}"
railway domain --service backend-collab

# OpenSearch (for the agent's search_knowledge_base tool — see §4.4).
# Volume + private-network toggle are dashboard-only, do them after this.
railway add --service opensearch --image opensearchproject/opensearch:3.6.0
railway variables --service opensearch \
  --set "cluster.name=semantic-search-cluster" \
  --set "node.name=opensearch" \
  --set "discovery.type=single-node" \
  --set "bootstrap.memory_lock=true" \
  --set "OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m" \
  --set "DISABLE_INSTALL_DEMO_CONFIG=true" \
  --set "DISABLE_SECURITY_PLUGIN=true"

# Cron-only reindexer (incremental opensearch_reindex every 10 min — see §4.7).
# Config-as-code Path is set in the dashboard (Settings → Source).
railway add --service opensearch-reindexer
railway variables --service opensearch-reindexer \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "OPENSEARCH_HOST=opensearch.railway.internal" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false" \
  --set "OPENAI_API_KEY=sk-..."

railway add --service frontend
railway variables --service frontend \
  --set "VITE_API_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_API_DJANGO_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_DJANGO_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_MEDIA_ROOT_DJANGO=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/media" \
  --set "VITE_WS_BASE_URL=wss://\${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_COLLAB_URL=wss://\${{backend-collab.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_VAPID_PUBLIC_KEY=BAw9moJxvztZmoIil3wuNr-q52xaUcwOlKfKc3F1WMvfjF_bi_Xf7HCIT3w2Td7BOTSw3zJvyUplp-coule3vAM"
railway domain --service frontend

# One-time dashboard work:
#   * Root Directory + Config Path per Python service (§5)
#   * opensearch: attach a 1 GB Volume at /usr/share/opensearch/data,
#     keep its public domain disabled (§4.4)
railway open

# Trigger first deploy of all four
for svc in backend-django backend-flask backend-collab frontend; do
  railway up --service "$svc" --detach
done

# Once backend-django is up: populate the OpenSearch index.
railway run --service backend-django -- pipenv run python backend_django/manage.py opensearch_setup
railway run --service backend-django -- pipenv run python backend_django/manage.py opensearch_reindex
```

That's it — your project should now be live on `*.up.railway.app`.
