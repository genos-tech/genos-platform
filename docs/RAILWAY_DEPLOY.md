# Railway Deploy

End-to-end instructions for deploying every service in this repo to Railway.

---

## Topology

One Railway project, 10 services:

| Service                | Root Directory     | Config Path                              | Builder          |
| ---------------------- | ------------------ | ---------------------------------------- | ---------------- |
| `frontend`             | `genos-frontend`  | _(auto-detected)_                        | Nixpacks (Node)  |
| `backend-flask`        | `/`                | `backend/railway.toml`                   | Nixpacks (Pipenv)|
| `backend-django`       | `/`                | `backend_django/railway.toml`            | Nixpacks (Pipenv)|
| `backend-collab`       | `backend_collab`   | _(auto-detected)_                        | Nixpacks (Node)  |
| `opensearch`           | n/a                | n/a (Docker image)                       | Docker image     |
| `opensearch-reindexer` | `/`                | `backend_django/railway-reindexer.toml`  | Nixpacks (Pipenv)|
| `demo-user-cleanup`    | `/`                | `backend_django/railway-demo-cleanup.toml` | Dockerfile     |
| `agent-judge-sampler`  | `/`                | `backend_django/railway-judge-sampler.toml` | Dockerfile    |
| `Postgres`             | n/a                | n/a                                      | Railway plugin   |
| `Redis`                | n/a                | n/a                                      | Railway plugin   |

The two Python services (`backend-django`, `backend-flask`) share the root `Pipfile` / `Pipfile.lock`, so both build from the repo root and use "Config-as-code Path" to select the right `railway.toml`.

> **Note on `railway run`:** `railway run --service X -- <cmd>` injects Railway's environment variables into a process running **on your local machine**, not inside the Railway container. Commands that connect to `*.railway.internal` hostnames (like OpenSearch) will fail from your laptop — those hostnames only resolve inside Railway's private network. Use the approaches described in §4.6 and §6 instead.

---

## 0. One-time CLI setup

```bash
# macOS
brew install railway

# or via npm / curl
npm i -g @railway/cli
curl -fsSL https://railway.com/install.sh | sh

railway login      # opens browser
railway whoami     # verify
```

---

## 1. Create the project and link the repo

```bash
cd /path/to/chat-app-prototype

railway init -n chat-app-prototype
railway link   # pick: project=chat-app-prototype, environment=production
```

---

## 2. Add Postgres + Redis

```bash
railway add --database postgres
railway add --database redis
```

Confirm:

```bash
railway variables --service Postgres
railway variables --service Redis
```

> **Redis is required.** Django uses Redis as its cache backend for the
> read-mostly endpoints hit on every chat event (`team/getMyTeams/`,
> `team/getTeamMemberInfo/`, `mdm/members/`, `dm/ids/`, `gm/ids/`,
> `mdm/ids/`, `project/projects/`). The view layer is wrapped with
> `django_redis` and configured with `IGNORE_EXCEPTIONS=True`, so a Redis
> outage degrades to "cold reads" instead of 500-ing — but production
> latency and Django CPU both balloon without it. Use the Railway-managed
> Redis plugin (above) so the URL is auto-wired into the service canvas.

---

## 3. Generate shared secrets

```bash
export JWT_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export FLASK_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export DJANGO_SECRET=$(openssl rand -base64 48 | tr -d '\n')
```

> `JWT_SECRET` must be identical across `backend-flask`, `backend-django`, and `backend-collab`. Rotating it requires redeploying all three.

---

## 4. Create each service

### 4.1 backend-django

```bash
railway add --service backend-django

railway variables --service backend-django \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "REDIS_URL=\${{Redis.REDIS_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=\${{RAILWAY_PUBLIC_DOMAIN}}"

railway domain --service backend-django
```

> `REDIS_URL` is read by `apis/settings.py:CACHES`. Use the
> `\${{Redis.REDIS_URL}}` reference (not a hardcoded string) so the
> connection arrow appears in the canvas and Railway resolves it via the
> private network. `django_redis` is configured with `IGNORE_EXCEPTIONS=True`
> — if Redis is paused or briefly unreachable the API stays up; only cache
> hits stop working.

### 4.2 backend-flask

```bash
railway add --service backend-flask

railway variables --service backend-flask \
  --set "FLASK_SECRET_KEY=$FLASK_SECRET" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "DJANGO_BASEURL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2"

railway domain --service backend-flask
```

### 4.3 backend-collab

```bash
railway add --service backend-collab

railway variables --service backend-collab \
  --set "JWT_SECRET=$JWT_SECRET" \
  --set "DJANGO_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "PG_HOST=\${{Postgres.PGHOST}}" \
  --set "PG_PORT=\${{Postgres.PGPORT}}" \
  --set "PG_DATABASE=\${{Postgres.PGDATABASE}}" \
  --set "PG_USER=\${{Postgres.PGUSER}}" \
  --set "PG_PASSWORD=\${{Postgres.PGPASSWORD}}"

railway domain --service backend-collab
```

> `DJANGO_BASE_URL` is read by `backend_collab/server.js` for the note
> role-check gate in `onLoadDocument` (it fetches `<DJANGO_BASE_URL>/note/role/check/`).
> If it is unset the server falls back to the compose-only host
> `http://python:8890/api/v2`, which fails with `ENOTFOUND python` on Railway —
> and because the role check is fail-closed, every `my-note:` / `task-note:` /
> `chat-note:` document load is rejected. Mind the underscore: collab reads
> `DJANGO_BASE_URL`, whereas backend-flask (§4.2) reads `DJANGO_BASEURL`.

### 4.4 opensearch

```bash
railway add --service opensearch --image opensearchproject/opensearch:3.6.0

railway variables --service opensearch \
  --set "cluster.name=semantic-search-cluster" \
  --set "node.name=opensearch" \
  --set "discovery.type=single-node" \
  --set "bootstrap.memory_lock=true" \
  --set "OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m -Dperformance_analyzer.enabled=false -Dperformance_analyzer.rca.enabled=false" \
  --set "DISABLE_INSTALL_DEMO_CONFIG=true" \
  --set "DISABLE_SECURITY_PLUGIN=true" \
  --set "UID=0" \
  --set "GID=0"
```

> **Volume permissions:** Railway mounts volumes owned by root, but the OpenSearch image runs as user `opensearch` (uid 1000). `UID=0`/`GID=0` tells the entrypoint to run as root so it can write to the volume. This is safe because the service is private-network only.
>
> The `-Dperformance_analyzer.*=false` flags disable the PerformanceAnalyzer plugin, which also tries to write to the data directory and floods the logs with `AccessDeniedException` errors on startup.
>
> **Heap is the bare minimum.** `-Xms512m -Xmx512m` is tight for OpenSearch 3.x under indexing load. If the reindexer logs `Connection refused` only _some_ ticks, the node is likely OOM-restarting — raise to `-Xms1g -Xmx1g` and give the service ≥2 GB RAM.
>
> **Private-network binding (IPv6).** Railway's private network is IPv6-only on legacy environments (and dual-stack on newer ones), but the stock OpenSearch image binds `network.host: 0.0.0.0` (IPv4 only). If `opensearch.railway.internal:9200` is refused/unreachable from `backend-django` or the reindexer, add `--set "network.host=::"` to the variables above and redeploy. See [Railway private networking](https://docs.railway.com/private-networking) and the Troubleshooting section.

**One-time dashboard step** (not scriptable via CLI):

`railway open` → `opensearch` → **Networking** — disable the public domain. OpenSearch must only be reachable on the private Railway network (`opensearch.railway.internal:9200`).

> **No volume needed for MVP.** OpenSearch data is a derived cache of Postgres — the `opensearch-reindexer` cron rebuilds it from Postgres every 10 minutes. Using the container's ephemeral filesystem avoids Railway's volume permission issue entirely. The only trade-off is a short cold-start window (≤10 min) after a redeploy while the first reindex pass completes.

#### Post-MVP: adding a persistent volume

Add a volume when **any** of these become true:

| Trigger | Why it matters |
|---|---|
| Full reindex takes >10 minutes | Cold-start window after every deploy exceeds one cron cycle |
| Workspace has >10 000 entities | Full reindex cost (OpenAI embedding calls) becomes significant |
| Search must work instantly after deploy | No tolerance for a cold-start window |

**How to add it:**

1. Ship the entrypoint that makes a volume usable. The `opensearch` service builds from this repo's `docker/opensearch/Dockerfile`, whose baked-in entrypoint starts as root, `chown`s the data dir to the `opensearch` user (uid 1000), then drops privileges. **This is required** — Railway mounts volumes owned by `root`, but the OpenSearch process runs as 1000, so without the chown the node dies on boot with `AccessDeniedException: /usr/share/opensearch/data/nodes`. (The old `UID=0`/`GID=0` + `chmod` recipe does **not** work: this image's process still runs as 1000, and its stock entrypoint has no `TAKE_FILE_OWNERSHIP` chown.) Make sure the deployed `opensearch` image is on a commit that includes this Dockerfile.

2. `railway open` → `opensearch` → **Settings → Volumes → New Volume**
   - Mount path: `/usr/share/opensearch/data`
   - Size: start at 5 GB, resize later if needed

3. Redeploy `opensearch`. On boot the image's entrypoint chowns the freshly-mounted (root-owned) volume, so the node starts cleanly — confirm the logs reach cluster health `GREEN` with zero `AccessDenied`.

4. The new volume mounts **empty** over the previous ephemeral data, so the index starts empty. Repopulate once from the `backend-django` dashboard shell:
   ```bash
   python manage.py opensearch_setup     # creates index + alias, clears stale RagChunk
   python manage.py opensearch_reindex    # full pass
   ```
   (`opensearch_setup` clearing `RagChunk` on a fresh index is what lets the reindex re-push everything.)

After the volume is attached, restarts and redeploys no longer wipe the index — an OOM-restart or deploy comes back with its data intact, and the incremental cron only picks up what changed.

### 4.5 frontend

```bash
railway add --service frontend

railway variables --service frontend \
  --set "VITE_API_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_API_DJANGO_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_DJANGO_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_MEDIA_ROOT_DJANGO=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/media" \
  --set "VITE_WS_BASE_URL=wss://\${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_COLLAB_URL=wss://\${{backend-collab.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_VAPID_PUBLIC_KEY=BAw9moJxvztZmoIil3wuNr-q52xaUcwOlKfKc3F1WMvfjF_bi_Xf7HCIT3w2Td7BOTSw3zJvyUplp-coule3vAM" \
  --set "VITE_POSTHOG_KEY=phc_..." \
  --set "VITE_POSTHOG_HOST=https://us.i.posthog.com"

railway domain --service frontend

# Once the frontend domain exists, back-fill CORS on django + flask
railway variables --service backend-django \
  --set "CSRF_TRUSTED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "CORS_ALLOWED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"

railway variables --service backend-flask \
  --set "CORS_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"
```

> `VITE_*` variables are baked into the bundle **at build time**. After changing any of them, you must redeploy the frontend. See §4.9 for which of these the v3 chat depends on.

### 4.6 backend-django — AI / search variables

#### 4.6.1 OpenSearch connection

Use a Railway reference variable so the service connection arrow appears in the canvas and the hostname resolves correctly inside the private network:

```bash
railway variables --service backend-django \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false"
```

#### 4.6.2 OpenAI embeddings

Required for vector search (the chunker and the query embedding lane both call OpenAI). Without it, search falls back to keyword-only.

```bash
railway variables --service backend-django \
  --set "OPENAI_API_KEY=sk-..."
```

#### 4.6.3 Gemini (LLM for the agent loop)

**Option A — Gemini AI Studio API key (simpler)**

```bash
railway variables --service backend-django \
  --set "GEMINI_API_KEY=AIza..."
```

Get a key at <https://aistudio.google.com/apikey>. No GCP project or service account needed.

**Option B — Vertex AI (enterprise / GCP billing)**

```bash
# Encode your GCP service-account JSON (never commit the file itself)
SA_B64=$(base64 -i /path/to/gemini-sa.json | tr -d '\n')

railway variables --service backend-django \
  --set "GEMINI_USE_VERTEX=true" \
  --set "GEMINI_PROJECT=your-gcp-project-id" \
  --set "GEMINI_LOCATION=us-central1" \
  --set "GEMINI_MODEL=gemini-2.5-flash" \
  --set "GEMINI_SERVICE_ACCOUNT_FILE=/tmp/gemini-sa.json" \
  --set "GEMINI_SA_BASE64=$SA_B64"
```

The SA needs `roles/aiplatform.user`. The Dockerfile CMD decodes `GEMINI_SA_BASE64` to `/tmp/gemini-sa.json` at container start.

#### 4.6.4 Claude (optional alternate provider)

```bash
railway variables --service backend-django \
  --set "CLAUDE_API_KEY=sk-ant-..." \
  --set "CLAUDE_MODEL=claude-sonnet-4-6"
```

Leave `LLM_PROVIDER` unset to default to Gemini; set `LLM_PROVIDER=claude` to switch.

#### 4.6.5 AI agent — subscription tier

Three tiers control the daily quotas for every AI feature in one shot:

| Tier | LLM asks / day | Web searches / day | Per-model / day |
|---|---|---|---|
| `free` | 10 | 5 | 5–10 |
| `pro`  | 100 | 50 | 30–100 |
| `max`  | 1000 | 500 | 500–1000 |

Exact numbers live in `SEARCH_ENGINE["TIER_QUOTAS"]` in
`backend_django/apis/settings.py`. New users land on `free` automatically.

Set a user's tier with one command — this replaces the old
`grant` recipes for `unlimited_agent`, `paid_tier`, and `web_search`:

```bash
railway run --service backend-django \
  python backend_django/manage.py feature_access set-tier \
  --email user@example.com --tier pro     # one of: free | pro | max
```

`set-tier` is idempotent. Demoting is the same shape:

```bash
railway run --service backend-django \
  python backend_django/manage.py feature_access set-tier \
  --email user@example.com --tier free
```

> `railway run` is used here because the command only writes to Postgres
> (via `DATABASE_URL`), which is reachable from your local machine. It
> does not touch OpenSearch or any `.railway.internal` hostname.

For the Tavily API key (required for the web search tool to work at all,
regardless of tier):

```bash
railway variables --service backend-django \
  --set "TAVILY_API_KEY=tvly-..."
```

#### 4.6.6 Optional tuning knobs

All have safe defaults. Only set if you want to override.

| Variable | Default | Notes |
|---|---|---|
| `AGENT_MAX_STEPS` | `5` | Max tool calls per agent run |
| `SESSION_MAX_PRIOR_TURNS` | `3` | Prior Q&A turns injected into multi-turn Spotlight context |
| `SESSION_TTL_MINUTES` | `30` | Idle minutes before a Spotlight session expires |
| `RAG_USE_QUERY_REWRITE` | `false` | Expand queries into LLM-generated variants before retrieval |
| `RAG_USE_RERANKER` | `false` | Enable LLM-as-judge reranking (~500 ms overhead per search) |
| `RAG_FRESHNESS_HALF_LIFE_DAYS` | `90` | Recency boost half-life in days (`0` = disabled) |
| `RAG_CHAT_CONTEXT_WINDOW` | `2` | Preceding messages folded into each chat chunk (requires reindex on change) |

### 4.7 opensearch-reindexer (cron service)

The `backend-django` web service writes to Postgres only — it does not push to OpenSearch synchronously. A separate cron service handles incremental indexing every 10 minutes.

```bash
railway add --service opensearch-reindexer

railway variables --service opensearch-reindexer \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false"
```

**Embedding provider — must match `backend-django`.** The reindexer writes *document* vectors; `backend-django` embeds the *query* at search time. If the two services use different embedding providers (or different models / dimensions), document and query vectors land in **different embedding spaces** and the semantic / k-NN lane returns noise — only the BM25 keyword lane keeps working. Env vars are **not** shared between services, so you must set the embedding config here too, identical to §4.6. Pick the variant matching `backend-django`:

```bash
# Vertex (gemini-embedding-001, 1536-dim — drops into the existing index, no recreate)
railway variables --service opensearch-reindexer \
  --set "EMBEDDING_PROVIDER=vertex" \
  --set "GEMINI_USE_VERTEX=true" \
  --set "GEMINI_PROJECT=your-gcp-project-id" \
  --set "GEMINI_LOCATION=us-central1" \
  --set "GEMINI_SERVICE_ACCOUNT_FILE=/tmp/gemini-sa.json" \
  --set "GEMINI_SA_BASE64=$SA_B64" \
  --set "SEARCH_EMBEDDING_BATCH_SIZE=1"   # gemini-embedding-001 accepts 1 input/request

# …or OpenAI
railway variables --service opensearch-reindexer \
  --set "EMBEDDING_PROVIDER=openai" \
  --set "OPENAI_API_KEY=sk-..."
```

> `$SA_B64` is the base64-encoded service-account JSON from §4.6.3 Option B (reuse the same shell session, or re-run the `base64` line). The SA needs `roles/aiplatform.user`. **`EMBEDDING_PROVIDER` defaults to `openai` when unset** — a reindexer with only `OPENAI_API_KEY` set keeps embedding via OpenAI even after `backend-django` is switched to Vertex, which is the most common cause of "the reindexer logs show OpenAI after I moved off it" (see Troubleshooting). After changing the provider, run a full reindex so every chunk is re-embedded under the new model.

**One-time dashboard step:** `railway open` → `opensearch-reindexer` → **Settings → Source**:
- Root Directory: `/`
- Config-as-code Path: `backend_django/railway-reindexer.toml`

The cron schedule (`*/10 * * * *`) and start command are defined in that toml file. After saving, Railway triggers the first run immediately and follows the schedule thereafter.

### 4.8 demo-user-cleanup (cron service)

The sign-in page exposes a "Try with Demo User" button that provisions an isolated, fully-seeded throwaway account. `LogoutView` deletes the demo account when the user explicitly signs out, but users who close the tab without signing out leak rows. This cron sweeps any `is_demo=True` user older than 24 hours along with their team, bot peer users, all team-scoped data, and the matching OpenSearch chunks + `RagChunk` tracking rows.

```bash
railway add --service demo-user-cleanup

railway variables --service demo-user-cleanup \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "REDIS_URL=\${{Redis.REDIS_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false"
```

> `REDIS_URL` must point at the **same** Redis instance backend-django uses.
> When this cron deletes a demo user it triggers `post_delete` signals on
> TeamMembers / MDMMembers / GMMembers / ProjectMembers in
> `origin/signals/cache_invalidation.py`, which `cache.delete(...)` the
> matching keys. Without a shared Redis connection here, backend-django
> would keep serving stale `team:my_teams:*` etc. for up to 60s after a
> sweep.

**One-time dashboard step:** `railway open` → `demo-user-cleanup` → **Settings → Source**:
- Root Directory: `/`
- Config-as-code Path: `backend_django/railway-demo-cleanup.toml`

The cron schedule (`0 3 * * *` — daily at 03:00 UTC) and start command are defined in that toml file. 03:00 UTC was chosen as a low-traffic window because the delete sweep enumerates every team-scoped table explicitly (most FKs use `SET_NULL`, several chat tables reference rows via bare `UUIDField` with no FK at all), so you don't want it competing with peak-hour queries.

To dry-run from a Railway shell first (no DB or OpenSearch changes):

```bash
python manage.py cleanup_demo_users --dry-run
```

To force an immediate purge of stale demos (e.g. before a planned demo session, or after an abandoned-tab spike):

```bash
python manage.py cleanup_demo_users --hours 1
```

> `OPENAI_API_KEY` is intentionally omitted — the cleanup command only deletes rows and OpenSearch chunks; it never embeds. If OpenSearch is unreachable when the cron fires, the Postgres side still cleans up; the leftover chunks will be filtered out at retrieval (Spotlight filters by `team_id`, so deleted-team chunks are never returned to a different demo).

### 4.9 V3 chat (unified messaging) variables

The unified-messaging chat — `/api/v3/...` REST on `backend-django` plus the
`/v3` socket namespace on `backend-flask` — is the **default production chat
surface**. There is no feature flag to turn it on; it reuses variables already
set in the sections above. This section just calls out which ones it depends on
and the two it does **not** need.

**Already set above — V3 relies on these being correct:**

| Variable | Service | V3 role |
| --- | --- | --- |
| `VITE_DJANGO_URL` | `frontend` (§4.5) | Django host root (**no `/api` suffix**) for every `/api/v3/...` call — channels, messages, attachment/inline upload, GM profile image. If unset, the client falls back to `VITE_API_BASE_URL` with its `/api/vN` suffix stripped, so keep `VITE_API_BASE_URL` correctly suffixed too. |
| `VITE_WS_BASE_URL` | `frontend` (§4.5) | The v3 socket connects to the **`/v3` namespace** on `backend-flask` (`io(VITE_WS_BASE_URL + "/v3")`). Point it at the Flask service (`wss://…`), same value the legacy socket uses. |
| `DJANGO_BASEURL` | `backend-flask` (§4.2) | The Flask `/v3` handlers call Django through this (`…/api/v2`) — e.g. GM-join approval (`POST /api/v2/gm/join/fromInbox/`) and activity emits. |
| `JWT_SECRET_KEY` | `backend-django` + `backend-flask` (§3) | Must be identical across services — it authenticates the `/v3` socket connection. |

**Do NOT set these for the cutover:**

- **`VITE_USE_V3_CHAT`** (`frontend`) — *optional, leave unset.* It only
  registers the standalone `/v3` and `/v3/:channelId` **proof-of-life** demo
  routes (`V3ChatShell`); the production chat at `chat/*` already runs on the
  v3 backend regardless. Set it only if you want that separate demo surface.
- **`UNIFIED_MESSAGING_DUAL_WRITE`** (`backend-django`) — *leave unset
  (defaults `false`).* It mirrored legacy chat writes into the unified schema
  **during** the migration. After the cutover the legacy chat write paths are
  gone, and the task-comment → PM-thread mirror runs on its own internal flag
  regardless, so enabling it does nothing useful.

> **Chat attachments depend on the media volume (§8).** The v3 inline-upload
> endpoint (`POST /api/v3/channels/{id}/uploads/`, used by the message editors
> for drag/paste/insert) and message attachments both write through Django's
> default storage to `MEDIA_ROOT`. Without the persistent volume from §8,
> uploaded images and files are wiped on every redeploy.

### 4.10 agent-judge-sampler (cron service)

F2 online judge sampling (SPOTLIGHT_QUALITY_ARCHITECTURE.md §F2). Every hour it
samples a deterministic fraction (`RAG_JUDGE_SAMPLE_RATE`, default 0.1) of
recently-completed, grounded `AgentRun`s that haven't been judged yet, scores
each with the LLM judge, and stores faithfulness / citation_precision /
completeness in `AgentRunJudgement` — the production quality trend the fixed
offline eval suite can't see. Idempotent (a run is judged at most once), bounded
by `--limit` per pass and by the sample rate; runs **off** the request path.

```bash
railway add --service agent-judge-sampler

railway variables --service agent-judge-sampler \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "GEMINI_API_KEY=AIza..."
  # …or the Vertex set (GEMINI_USE_VERTEX / GEMINI_PROJECT / GEMINI_LOCATION /
  #    GEMINI_MODEL / GEMINI_SERVICE_ACCOUNT_FILE / GEMINI_SA_BASE64), matching
  #    whatever backend-django uses. Set CLAUDE_API_KEY + LLM_PROVIDER=claude
  #    instead to judge with Claude (a stricter grader).
```

> The judge calls `get_model_client()`, so this service needs the **same
> LLM-provider creds as `backend-django`** (and the same `GEMINI_MODEL` — the
> bare `gemini-3.1-pro` 404s; use `gemini-3.1-pro-preview` or `gemini-2.5-flash`).
> It does **NOT** need `OPENSEARCH_*` (sources are reconstructed from persisted
> `AgentStep` rows, not the index) or `OPENAI_API_KEY` (it never embeds).
> `RAG_JUDGE_SAMPLE_RATE` defaults to 0.1 in settings; override here to tune the
> sample rate (or set 0.0 to pause sampling without removing the service).

**One-time dashboard step:** `railway open` → `agent-judge-sampler` → **Settings → Source**:
- Root Directory: `/`
- Config-as-code Path: `backend_django/railway-judge-sampler.toml`

The cron schedule (`0 * * * *` — hourly) and start command are defined in that
toml file. To read the trend or page on drift (from a Railway shell, or wire a
second daily tick with `--alert` to fail and notify):

```bash
python manage.py agent_judge_sample --report          # day-by-day trend
python manage.py agent_judge_sample --report --alert   # exit 1 if recent half regressed vs prior
```

---

## 5. Point each service at its Root Directory (one-time, dashboard)

`railway open` → each service → **Settings → Source**:

| Service                | Root Directory     | Config-as-code Path                        |
| ---------------------- | ------------------ | ------------------------------------------ |
| `frontend`             | `genos-frontend`  | _(leave blank — auto-detected)_            |
| `backend-collab`       | `backend_collab`   | _(leave blank — auto-detected)_            |
| `backend-flask`        | `/`                | `backend/railway.toml`                     |
| `backend-django`       | `/`                | `backend_django/railway.toml`              |
| `opensearch-reindexer` | `/`                | `backend_django/railway-reindexer.toml`    |
| `demo-user-cleanup`    | `/`                | `backend_django/railway-demo-cleanup.toml` |
| `agent-judge-sampler`  | `/`                | `backend_django/railway-judge-sampler.toml` |

> Config-as-code Path is relative to Root Directory. If Root Directory already points at the folder containing `railway.toml`, leave Config Path **blank** — setting both causes Railway to look for a doubled path.

Also connect each service to the GitHub repo (**Settings → Source → Connect Repo**).

---

## 6. First deploy

Push to your default branch. Railway deploys automatically when GitHub integration is connected.

To trigger a deploy without pushing:

```bash
railway redeploy --service backend-django  --yes
railway redeploy --service backend-flask   --yes
railway redeploy --service backend-collab  --yes
railway redeploy --service frontend        --yes
```

`backend-django`'s startup sequence (defined in `backend_django/Dockerfile`) runs automatically on every deploy:
1. Decode Vertex AI service-account (if `GEMINI_SA_BASE64` is set)
2. `manage.py collectstatic`
3. `manage.py migrate`
4. `manage.py opensearch_setup` — creates the physical index and alias if they don't exist; idempotent
5. Start gunicorn

Tail logs:

```bash
railway logs --service backend-django --lines 200
railway logs --service frontend       --lines 100
```

---

## 7. First reindex (one-time, after initial deploy)

`opensearch_setup` creates the empty index automatically at startup. You still need to populate it from Postgres once.

`railway run` executes commands **on your local machine** and cannot reach `*.railway.internal` hostnames. Run the reindex from inside the Railway container instead:

**Option A — Railway dashboard shell**

`railway open` → `backend-django` → latest deployment → **Shell** (or **Execute Command** depending on your Railway plan) → run:

```bash
python manage.py opensearch_reindex
```

**Option B — Wait for the cron**

The `opensearch-reindexer` cron runs every 10 minutes and will pick up all existing rows within two passes. On a small workspace this is usually fine.

**Option C — Trigger a one-off via CLI (Postgres-based commands only)**

If you need to run management commands that only touch Postgres (not OpenSearch), `railway run` works:

```bash
railway run --service backend-django python backend_django/manage.py createsuperuser
```

After the initial full index is built, the reindexer cron handles all incremental updates automatically.

---

## 8. Persistent media (user uploads) — REQUIRED, or avatars 404 after every deploy

User-uploaded files (avatars, etc.) are served by Django off `MEDIA_ROOT`. In
`genos-api`, `MEDIA_ROOT` defaults to `BASE_DIR/uploads` and `BASE_DIR` is the
repo root (`settings.py` is at `apis/settings.py`, and the image `WORKDIR` is
`/app`), so the default is **`/app/uploads`** — on the container's **ephemeral**
disk. **Every redeploy/restart wipes it**, while the DB rows keep pointing at the
now-missing files. Symptom: a user's avatar 404s in a freshly-loaded browser
even though it still shows in another browser that cached it before the wipe.

> ⚠️ The mount path is **`/app/uploads`**, NOT `/app/backend_django/uploads` —
> that older path is a leftover from the monorepo layout and does **not** match
> this split repo's `MEDIA_ROOT`. A volume mounted there does nothing; Django
> keeps writing to the ephemeral `/app/uploads` and the files still vanish.

**Already have a volume mounted at the wrong path?** (e.g. an existing
`/app/backend_django/uploads` mount.) Don't create a new one and don't edit the
mount path — just point Django at the mount you already have and redeploy:

```bash
railway variables --service backend-django \
  --set "DJANGO_MEDIA_ROOT=/app/backend_django/uploads"   # = your volume's Mount Path
railway redeploy --service backend-django --yes
```

`MEDIA_ROOT = os.environ.get("DJANGO_MEDIA_ROOT", BASE_DIR/uploads)`, so this
forces `MEDIA_ROOT` onto the existing volume regardless of what `BASE_DIR`
resolves to. Verify with:

```bash
railway run --service backend-django python manage.py shell -c \
  "from django.conf import settings; print(settings.MEDIA_ROOT)"
```

**Fresh setup — pin the path explicitly, then mount the volume at it.** Setting
`DJANGO_MEDIA_ROOT` removes any ambiguity about where `MEDIA_ROOT` resolves:

```bash
railway variables --service backend-django \
  --set "DJANGO_MEDIA_ROOT=/data/media"
```

Then attach the volume at that same path (one-time, dashboard):

`railway open` → `backend-django` → **Settings → Volumes → New Volume**

- Mount path: `/data/media`   ← must equal `DJANGO_MEDIA_ROOT`
- Size: 1 GB

```bash
railway redeploy --service backend-django --yes
```

(If you skip `DJANGO_MEDIA_ROOT`, the volume's mount path must be exactly
`/app/uploads` instead.)

**Note:** files already lost to a previous wipe are unrecoverable — affected
users must re-upload. The volume only prevents _future_ loss. When the app
outgrows a single replica or wants CDN delivery, move media to object storage
(`django-storages` + Cloudflare R2 / S3) and drop the volume — see the comment
above `MEDIA_ROOT` in `apis/settings.py`.

---

## Stopping and restarting services

### Pause everything (recommended for full-day breaks)

Dashboard → **Project Settings → Danger Zone → Pause Project**

All services stop. Env vars, deployments, domains, and Postgres data are retained. Resume from the same screen — no rebuild required.

### Stop only the app services (keep Postgres running)

```bash
railway down --service frontend         --yes
railway down --service backend-flask    --yes
railway down --service backend-django   --yes
railway down --service backend-collab   --yes
```

Restart:

```bash
railway redeploy --service backend-django  --yes
railway redeploy --service backend-flask   --yes
railway redeploy --service backend-collab  --yes
railway redeploy --service frontend        --yes
```

### Convenience aliases

```bash
chat_stop() {
  for svc in frontend backend-flask backend-django backend-collab; do
    railway down --service "$svc" --yes
  done
}

chat_start() {
  for svc in backend-django backend-flask backend-collab frontend; do
    railway redeploy --service "$svc" --yes
  done
}
```

---

## Common operations

```bash
railway status                                   # project + service overview
railway logs --service <name> --lines 200        # recent logs
railway logs --service <name> --deployment       # build/deploy logs
railway variables --service <name>               # show all variables
railway domain --service <name>                  # show public domain
railway redeploy --service <name> --yes          # redeploy current build

# Run a one-off command (Postgres-accessible commands only — not OpenSearch)
railway run --service backend-django \
  python backend_django/manage.py createsuperuser

# Manage AI feature access
railway run --service backend-django \
  python backend_django/manage.py feature_access list --feature unlimited_agent

# Connect to Postgres
railway connect Postgres

# Connect to Redis (opens redis-cli)
railway connect Redis

# Open project canvas in browser
railway open
```

---

## Troubleshooting

### `ModuleNotFoundError: No module named 'opensearchpy'` (or similar AI packages)

The root `Pipfile.lock` is stale and missing the AI/search packages. The `backend_django/Dockerfile` installs them directly with `pip install` after `pipenv sync`. If you see this error, verify the Dockerfile contains:

```dockerfile
RUN pip install opensearch-py==3.0.0 openai==2.5.0 google-genai==2.3.0 anthropic==0.102.0 PyYAML==6.0.2 tavily-python
```

Long-term fix: run `pipenv install opensearch-py==3.0.0 openai==2.5.0 ...` locally to regenerate `Pipfile.lock`, commit both files, then the explicit `pip install` line can be removed.

### No arrow between `backend-django` and `opensearch` in the canvas

The arrow only appears when you use a Railway reference variable. Set:

```bash
railway variables --service backend-django \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}"
```

A hardcoded string like `opensearch.railway.internal` works at runtime but does not create the visual connection.

### `Failed to resolve 'opensearch.railway.internal'` when running `railway run`

`railway run` executes locally — it cannot resolve `*.railway.internal` hostnames. Use the Railway dashboard shell to run commands that touch OpenSearch (see §7).

### "No start command detected" on all services

Services are not pointing at their `railway.toml`. Fix in the dashboard: **Settings → Source → Root Directory + Config-as-code Path** per the table in §5, then redeploy.

### `Error: config file genos-frontend/railway.toml does not exist`

Path-doubling. Config-as-code Path is relative to Root Directory. If Root Directory is already `genos-frontend`, leave Config Path blank. Only services with Root Directory `/` need a Config Path that includes a subdirectory.

### CORS / WebSocket blocked (`No 'Access-Control-Allow-Origin' header`)

The `CORS_ORIGINS` / `CSRF_TRUSTED_ORIGINS` reference variables didn't resolve (service-name mismatch or domain not yet generated). Bake in the literal domain:

```bash
railway variables --service backend-flask \
  --set "CORS_ORIGINS=https://your-frontend.up.railway.app"
railway variables --service backend-django \
  --set "CSRF_TRUSTED_ORIGINS=https://your-frontend.up.railway.app"
```

### Frontend build fails: `EBUSY: resource busy or locked` on `node_modules/.vite`

Railpack caches `node_modules` as a build-kit mount. Use `npm install` instead of `npm ci` in the frontend build command:

```toml
[build]
buildCommand = "npm install --no-audit --no-fund && npm run build"
```

### Django responses are slow but no errors (Redis unreachable)

`django_redis` is configured with `IGNORE_EXCEPTIONS=True`, so a paused or
misconfigured Redis silently degrades to "cache miss everything" instead
of 500-ing. Symptoms: heartbeat-driven endpoints (`team/getMyTeams/`,
`team/getTeamMemberInfo/`) get slow under load, Postgres CPU climbs,
cache-hit logging disappears.

Verify from the backend-django shell:

```bash
python manage.py shell -c "from django.core.cache import cache; cache.set('ping', 1); print(cache.get('ping'))"
```

If this prints `None` (instead of `1`), Redis isn't reachable. Check:

1. `railway variables --service backend-django | grep REDIS_URL` — must be set and use `\${{Redis.REDIS_URL}}`.
2. `railway status` — confirm the `Redis` service is running, not paused.
3. The two services share a project (Railway Redis plugins are project-private).

### `opensearch-reindexer` logs show OpenAI calls after you moved embeddings off OpenAI

`EMBEDDING_PROVIDER` defaults to `openai` and is configured **per-service** — switching `backend-django` to Vertex does not change the reindexer. A reindexer with only `OPENAI_API_KEY` set keeps embedding via OpenAI (and starts _failing_ if that key was disabled, so recently-edited content silently stops being indexed). It also means document vectors (written by the reindexer) and query vectors (computed by `backend-django`) land in different embedding spaces, so semantic search returns noise even when indexing "succeeds".

Fix: set the **same** embedding provider on both services (§4.6 and §4.7), then run a full reindex from the dashboard shell so every chunk is re-embedded under the new model:

```bash
python /app/backend_django/manage.py opensearch_reindex
```

Confirm the active provider/model from a `backend-django` shell (and again on the reindexer — they must match):

```bash
python manage.py shell -c "from origin.search_engine.embeddings import get_active_embedding_model_name as m; print(m())"
```

### `Connection refused` to `opensearch.railway.internal:9200` (reindexer fails, search empty/stale)

`Bulk index reported N errors (success=0)` in the reindexer logs means the cron ran but couldn't write to OpenSearch. The hostname resolved (so it's not DNS) — the `opensearch` service is either down or not listening on the private network. Decide persistent-vs-transient from the **dashboard shell** on `backend-django` (not `railway run`, which can't reach `*.railway.internal`):

```bash
curl http://opensearch.railway.internal:9200/_cluster/health
curl http://opensearch.railway.internal:9200/knowledge_chunks_current/_count
```

- **Transient** — health responds, count > 0, only some ticks error: OpenSearch restarted mid-reindex. The 512 MB heap (§4.4) is tight for OpenSearch 3.x; an OOM-restart drops connections mid-`_bulk`. With the MVP's ephemeral storage the index is also rebuilt after every redeploy, leaving a ≤10-min cold-start window. Raise the heap (`-Xms1g -Xmx1g`, ≥2 GB RAM) and/or attach a volume (§4.4 Post-MVP).
- **Persistent** — `curl` itself is refused, count is 0 / every tick errors: the node isn't reachable on the private network at all. Railway private networking is IPv6-only (legacy) / dual-stack (new), but the stock image binds `network.host: 0.0.0.0` (IPv4 only), so connections over the IPv6 `*.railway.internal` address are refused. Bind IPv6 and redeploy:

```bash
railway variables --service opensearch --set "network.host=::"
```

  Then re-check `_cluster/health` and read the `opensearch` service logs for OOM / `bind` / bootstrap errors. Ref: [Railway private networking](https://docs.railway.com/private-networking).

### `index_not_found_exception` / `no such index [knowledge_chunks_current]` (404)

OpenSearch is reachable but the index is gone. With the MVP's ephemeral storage an OpenSearch restart/redeploy wipes the index — and `opensearch_setup` only runs in `backend-django`'s boot CMD (`backend_django/Dockerfile`), so an _independent_ OpenSearch restart leaves the index missing until `backend-django` redeploys or you recreate it by hand. The incremental cron can't recover it: it neither creates the index nor (with `--since-minutes`) repopulates older rows.

Recover from the dashboard shell on `backend-django` (after confirming the embedding provider matches §4.7):

```bash
python manage.py opensearch_setup     # recreates index + alias, clears stale RagChunk rows
python manage.py opensearch_reindex   # FULL pass (no --since) — repopulates the whole corpus
```

`opensearch_setup` clearing the `RagChunk` table is essential here: those rows track "already indexed" by content hash, so a reindex against a freshly-wiped index would otherwise see every chunk as "unchanged" and skip it, leaving search empty.

**Durable fix:** attach a persistent volume to the `opensearch` service (§4.4 Post-MVP) so the index survives restarts. Until then, every OpenSearch restart needs the two commands above (or a `backend-django` redeploy followed by a manual full reindex).

### `FileNotFoundError: [Errno 2] No such file or directory: '/tmp/gemini-sa.json'` (reindexer, Vertex)

`EMBEDDING_PROVIDER=vertex` reads its service-account key from a file decoded out of `$GEMINI_SA_BASE64` at container start. That decode lives in the **Dockerfile CMD**, but the `opensearch-reindexer` cron's `startCommand` _replaces_ the CMD — so the key file is never written there and Vertex auth dies with this error. The cron's start command therefore runs through `backend_django/railway-reindexer-entrypoint.sh`, which repeats the decode before the reindex (wired up in `railway-reindexer.toml`). If you still hit this:

1. Confirm `$GEMINI_SA_BASE64` is set **on the `opensearch-reindexer` service** — env vars are not shared between services (§4.7). Without it the wrapper no-ops and the file stays missing.
2. Confirm the cron's `startCommand` points at the wrapper (`sh /app/backend_django/railway-reindexer-entrypoint.sh --since-minutes 11`), not `manage.py` directly.

To repopulate immediately without waiting on the cron, run a full reindex from the **`backend-django`** dashboard shell — that container _does_ have `/tmp/gemini-sa.json` (its Dockerfile CMD decoded it at boot):

```bash
python manage.py opensearch_reindex
```

### Search returns nothing / wrong mapping (`knowledge_chunks_current` is a concrete index)

Symptom: OpenSearch is up and `_count` shows docs, but Spotlight returns nothing (or search 500s). Cause: a write reached the alias name before `opensearch_setup` created the real index, so `action.auto_create_index` made `knowledge_chunks_current` a **concrete index with a dynamic mapping** — `embedding` becomes `float` (not `knn_vector`), and `team_id` / `acl_user_ids` / `search_text` become `text` (not `keyword`, no `.icu/.ja/.en` analyzers). The hybrid query's kNN clause then errors and the ACL term-filters match nothing, while the real index (`knowledge_chunks_v3`) sits empty because the alias name is taken.

Diagnose from the `backend-django` shell:

```bash
python manage.py shell -c "from origin.search_engine.opensearch_client import get_client, get_index_alias as A; c=get_client(); a=A(); p=list(c.indices.get_mapping(index=a).values())[0]['mappings']['properties']; print('is_concrete_index:', c.indices.exists(index=a), '| embedding:', p.get('embedding',{}).get('type'), '| team_id:', p.get('team_id',{}).get('type'))"
```

Healthy is `embedding: knn_vector | team_id: keyword`. If you see `embedding: float | team_id: text`, delete the rogue index and rebuild from the schema:

```bash
python manage.py shell -c "from origin.search_engine.opensearch_client import get_client; get_client().indices.delete(index='knowledge_chunks_current')"
python manage.py opensearch_setup --recreate     # builds the v3 index + alias + clears RagChunk
SEARCH_EMBEDDING_BATCH_SIZE=1 python manage.py opensearch_reindex   # full repopulate (Vertex: 1 input/request)
```

**Prevention:** the `opensearch-reindexer` now runs `opensearch_setup` before its first write (`railway-reindexer-entrypoint.sh`), so a wiped OpenSearch gets the correct index + alias before any bulk can auto-create a broken one. Belt-and-suspenders: set `action.auto_create_index=false` on the `opensearch` service.

### Frontend shows blank page / API calls go to `https://api/v2/...`

A `VITE_*` reference variable resolved to empty (service-name mismatch, or domain wasn't generated when the build ran). Bake in the literal domain and redeploy:

```bash
DJANGO_DOMAIN="your-django-service.up.railway.app"

railway variables --service frontend \
  --set "VITE_API_BASE_URL=https://$DJANGO_DOMAIN/api/v2" \
  --set "VITE_API_DJANGO_BASE_URL=https://$DJANGO_DOMAIN/api/v2" \
  --set "VITE_DJANGO_URL=https://$DJANGO_DOMAIN" \
  --set "VITE_MEDIA_ROOT_DJANGO=https://$DJANGO_DOMAIN/media"

railway redeploy --service frontend --yes
```

---

## Cheat sheet (full setup in ~20 commands)

```bash
brew install railway && railway login
cd /path/to/chat-app-prototype
railway init -n chat-app-prototype && railway link

railway add --database postgres
railway add --database redis

export JWT_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export FLASK_SECRET=$(openssl rand -base64 48 | tr -d '\n')
export DJANGO_SECRET=$(openssl rand -base64 48 | tr -d '\n')

# backend-django
railway add --service backend-django
railway variables --service backend-django \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "REDIS_URL=\${{Redis.REDIS_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=\${{RAILWAY_PUBLIC_DOMAIN}}" \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false" \
  --set "OPENAI_API_KEY=sk-..." \
  --set "GEMINI_API_KEY=AIza..."
railway domain --service backend-django

# backend-flask
railway add --service backend-flask
railway variables --service backend-flask \
  --set "FLASK_SECRET_KEY=$FLASK_SECRET" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "DJANGO_BASEURL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2"
railway domain --service backend-flask

# backend-collab
railway add --service backend-collab
railway variables --service backend-collab \
  --set "JWT_SECRET=$JWT_SECRET" \
  --set "DJANGO_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "PG_HOST=\${{Postgres.PGHOST}}" \
  --set "PG_PORT=\${{Postgres.PGPORT}}" \
  --set "PG_DATABASE=\${{Postgres.PGDATABASE}}" \
  --set "PG_USER=\${{Postgres.PGUSER}}" \
  --set "PG_PASSWORD=\${{Postgres.PGPASSWORD}}"
railway domain --service backend-collab

# opensearch (disable public domain in dashboard after this — no volume needed)
railway add --service opensearch --image opensearchproject/opensearch:3.6.0
railway variables --service opensearch \
  --set "cluster.name=semantic-search-cluster" \
  --set "node.name=opensearch" \
  --set "discovery.type=single-node" \
  --set "bootstrap.memory_lock=true" \
  --set "OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m -Dperformance_analyzer.enabled=false -Dperformance_analyzer.rca.enabled=false" \
  --set "DISABLE_INSTALL_DEMO_CONFIG=true" \
  --set "DISABLE_SECURITY_PLUGIN=true" \
  --set "UID=0" \
  --set "GID=0"

# opensearch-reindexer (set Source config in dashboard after this)
railway add --service opensearch-reindexer
railway variables --service opensearch-reindexer \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false" \
  --set "OPENAI_API_KEY=sk-..."

# demo-user-cleanup (set Source config in dashboard after this)
# Cron: 0 3 * * *  — sweeps is_demo=True users older than 24h.
# REDIS_URL is required so post_delete signals can invalidate the cache
# keys backend-django serves (otherwise users see stale team/DM lists
# for up to 60s after a sweep).
railway add --service demo-user-cleanup
railway variables --service demo-user-cleanup \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "REDIS_URL=\${{Redis.REDIS_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "OPENSEARCH_HOST=\${{opensearch.RAILWAY_PRIVATE_DOMAIN}}" \
  --set "OPENSEARCH_PORT=9200" \
  --set "OPENSEARCH_USE_SSL=false"

# agent-judge-sampler (set Source config in dashboard after this)
# Cron: 0 * * * *  — F2: judges ~10% of grounded done-runs → AgentRunJudgement.
# Needs the SAME LLM creds as backend-django (GEMINI_API_KEY / Vertex set +
# GEMINI_MODEL); NOT OpenSearch (sources rebuilt from AgentStep rows) and NOT
# OPENAI (never embeds). RAG_JUDGE_SAMPLE_RATE defaults to 0.1.
railway add --service agent-judge-sampler
railway variables --service agent-judge-sampler \
  --set "DATABASE_URL=\${{Postgres.DATABASE_URL}}" \
  --set "DJANGO_SECRET_KEY=$DJANGO_SECRET" \
  --set "DJANGO_DEBUG=false" \
  --set "JWT_SECRET_KEY=$JWT_SECRET" \
  --set "ALLOWED_HOSTS=*" \
  --set "GEMINI_API_KEY=AIza..."

# frontend
railway add --service frontend
railway variables --service frontend \
  --set "VITE_API_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_API_DJANGO_BASE_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2" \
  --set "VITE_DJANGO_URL=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_MEDIA_ROOT_DJANGO=https://\${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/media" \
  --set "VITE_WS_BASE_URL=wss://\${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_COLLAB_URL=wss://\${{backend-collab.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "VITE_VAPID_PUBLIC_KEY=BAw9moJxvztZmoIil3wuNr-q52xaUcwOlKfKc3F1WMvfjF_bi_Xf7HCIT3w2Td7BOTSw3zJvyUplp-coule3vAM" \
  --set "VITE_POSTHOG_KEY=phc_..." \
  --set "VITE_POSTHOG_HOST=https://us.i.posthog.com"
railway domain --service frontend

# CORS / CSRF (after frontend domain exists)
railway variables --service backend-django \
  --set "CSRF_TRUSTED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}" \
  --set "CORS_ALLOWED_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"
railway variables --service backend-flask \
  --set "CORS_ORIGINS=https://\${{frontend.RAILWAY_PUBLIC_DOMAIN}}"

# Dashboard one-time steps (§5):
#   - Set Root Directory + Config Path per service
#   - opensearch: disable public domain (no volume needed — ephemeral storage is fine)
#   - opensearch-reindexer: set Root Directory=/ and Config Path=backend_django/railway-reindexer.toml
#   - demo-user-cleanup: set Root Directory=/ and Config Path=backend_django/railway-demo-cleanup.toml
#   - agent-judge-sampler: set Root Directory=/ and Config Path=backend_django/railway-judge-sampler.toml
railway open

# Deploy (or just push to GitHub — Railway auto-deploys on push)
for svc in backend-django backend-flask backend-collab frontend; do
  railway redeploy --service "$svc" --yes
done

# Initial reindex — run from the Railway dashboard shell on backend-django
# (railway run cannot reach opensearch.railway.internal from your laptop)
# Dashboard: backend-django → latest deployment → Shell → run:
#   python manage.py opensearch_reindex
```
