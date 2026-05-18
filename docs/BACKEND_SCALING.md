# Scaling the Backend

Practical reference for raising throughput on `backend-django` and
`backend-flask` when current capacity stops being enough. The optimization
pass that landed in early 2026 (Redis cache, gunicorn `gthread`, composite
indexes, query refactoring) was deliberately sized to "1 instance of each
service is plenty for now." This doc covers what to change, in what order,
and **which scripts/files need to be edited at each step**.

It does *not* cover what was already shipped — see [RAILWAY_DEPLOY.md](RAILWAY_DEPLOY.md)
for the current single-instance deploy procedure.

---

## Current state (baseline)

| Service          | Process model                                              | Concurrency      | Notes |
|------------------|------------------------------------------------------------|------------------|-------|
| `backend-django` | gunicorn, `--workers 1 --worker-class gthread --threads 4` | 4 requests       | psycopg2-safe; 1 process, 4 OS threads |
| `backend-flask`  | `python app.py` → `socketio.run()` with `async_mode=gevent`| ~1000 greenlets  | 1 process; gevent handles I/O concurrency cooperatively |
| `Redis`          | Railway plugin                                             | shared           | Backs Django cache; **not yet** wired to Flask SocketIO |
| `Postgres`       | Railway plugin                                             | direct           | `CONN_MAX_AGE=600`, `CONN_HEALTH_CHECKS=True` |
| Replicas         | 1 each                                                     | —                | No horizontal scaling yet |

**Current ceiling** (rough, depends on workload mix):
- Django: ~30-50 req/sec sustained on the hottest paths (heartbeat, message send) thanks to caching + indexes. CPU saturates one core first.
- Flask: gevent comfortably holds 1-2k concurrent WebSocket connections per process; message-handler latency dominates throughput, not connection count.
- Single PG instance: ~80-100 active connections before contention (Railway default `max_connections=100`).

---

## Signals: when to move to the next stage

Watch these in Railway → Service → Metrics:

| Signal                                                | Likely fix                  | Stage |
|-------------------------------------------------------|-----------------------------|-------|
| Django p95 > 500ms, CPU < 60%                         | More gthread threads        | 1     |
| Django CPU > 80% sustained                            | More gunicorn workers       | 2     |
| Flask `app.py` CPU > 80%                              | Switch Flask to gunicorn+gevent multi-worker | 1→2 |
| Container RAM hits cap                                | Replicas, not more workers  | 3     |
| `pg_stat_activity` rows > 80 of `max_connections`     | PgBouncer between app & PG  | 2/3   |
| Postgres CPU > 80% on reads                           | Read replica + router       | 4     |
| Frequent worker restarts (`SIGKILL`/OOM)              | Profile memory; bump tier   | any   |

Run this from the Postgres shell (`railway connect Postgres`) when triaging
connection issues:
```sql
SELECT count(*), state FROM pg_stat_activity GROUP BY state;
SHOW max_connections;
```

---

## Stage 1 — Vertical scaling (in-process)

Smallest changes, biggest immediate win. **No replicas, no new services.**

### 1.1 Bump Django thread count

File: [`backend_django/Dockerfile`](../backend_django/Dockerfile)

Change the `--threads` flag. Memory cost is negligible — each thread is a
few MB of stack.

```diff
-  --workers 1 \
+  --workers 1 \
-  --threads 4 \
+  --threads 8 \
```

Then `railway redeploy --service backend-django --yes`.

**Watch:** Django CPU % after the change. If still under 60% and latency
still high, the bottleneck is downstream (PG, OpenSearch) — go to 2.x.

### 1.2 Switch Flask from `python app.py` to gunicorn

File: [`backend/Dockerfile`](../backend/Dockerfile) (or wherever the Flask
service is started). Today the Flask service runs `python app.py` which
calls `socketio.run()` — convenient for dev, less robust for prod
(no graceful reload, no `--max-requests` worker recycling, harder to
swap worker counts).

Change start command to:
```
gunicorn \
  --bind 0.0.0.0:$PORT \
  --workers 1 \
  --worker-class geventwebsocket.gunicorn.workers.GeventWebSocketWorker \
  --worker-connections 1000 \
  --timeout 60 \
  --keep-alive 5 \
  --max-requests 5000 \
  --max-requests-jitter 500 \
  app:app
```

Required Pipfile additions (already present from the earlier optimization
pass, double-check both are locked):
```
gevent = "*"
gevent-websocket = "*"
gunicorn = "*"
```

The `geventwebsocket` worker class is the only gunicorn worker that
correctly speaks the Socket.IO WebSocket upgrade. Plain `gevent` worker
breaks `/socket.io/` traffic.

### 1.3 Wire Redis to Flask SocketIO (gates Stage 2)

File: [`backend/app.py`](../backend/app.py:1)

Adds Redis as a message queue so future workers can broadcast across
processes. Until you bump `--workers` past 1, this is effectively a
no-op (small extra round-trip), so it's safe to ship now.

```diff
 socketio = SocketIO(
     app,
     async_mode=_ASYNC_MODE,
+    message_queue=os.environ.get("REDIS_URL"),
     cors_allowed_origins=Config.CORS_ORIGINS,
     manage_session=True,
 )
```

Add the env var on Railway:
```bash
railway variables --service backend-flask \
  --set "REDIS_URL=${{Redis.REDIS_URL}}"
```

> Flask-SocketIO will fail loudly at startup if `message_queue` is set but
> Redis is unreachable. Leave the line out (or set `REDIS_URL=""`) until
> Stage 1.3 is actually deployed.

---

## Stage 2 — More workers per container

Once one worker saturates a CPU core, add more workers. Memory cost is
linear (~150-200 MB per Django worker, ~80-100 MB per Flask worker).
A typical Railway container ($5/mo) holds 4-6 workers comfortably.

### 2.1 Django: bump `--workers`

File: [`backend_django/Dockerfile`](../backend_django/Dockerfile)

```diff
-  --workers 1 \
+  --workers 4 \
```

Combined with `--threads 8` from Stage 1.1 → 32 concurrent requests per container.

### 2.2 Flask: bump `--workers` (only after 1.3 is shipped)

File: [`backend/Dockerfile`](../backend/Dockerfile)

```diff
-  --workers 1 \
+  --workers 4 \
```

**Sticky sessions caveat.** Socket.IO's HTTP long-polling fallback
requires consecutive HTTP requests from the same client to land on the
same worker process during the initial handshake. Three options:

1. **Trust the upgrade.** Modern browsers complete the WebSocket
   upgrade on the first try ~99% of the time. With `transports=['websocket']`
   forced on the client side, the long-polling phase is skipped entirely
   and sticky sessions are unnecessary. *Verify the React client config
   in `frontend/weikiy/src/.../socket.ts` before relying on this.*
2. **Single worker per container, multiple replicas (Stage 3).** Each
   container has exactly one Flask process; Railway's load balancer
   pins a TCP connection to a single replica naturally. This is the
   recommended path if option 1 isn't viable.
3. **Run nginx / a sticky-session proxy in front of gunicorn.** More
   infra than option 2 buys; only worth it on Railway if you outgrow
   the per-container limit.

### 2.3 Postgres connection accounting

Django workers × threads = max concurrent DB connections per container.

| Config                            | Connections per container |
|-----------------------------------|---------------------------|
| 1 worker × 4 threads (current)    | 4                         |
| 1 worker × 8 threads (Stage 1.1)  | 8                         |
| 4 workers × 8 threads (Stage 2.1) | 32                        |
| 4 replicas × 4 workers × 8 threads (Stage 3) | 128                |

Railway's default Postgres allows `max_connections=100`. The Stage 3
column above already exceeds it. Two mitigations:

**Quick fix:** raise `max_connections` on the Postgres service. Click
"Configure" on the Postgres plugin → set `max_connections=200` or `300`.
Each connection costs ~10 MB of RAM on the Postgres side, so watch the
Postgres container RAM headroom.

**Proper fix:** add **PgBouncer** as a separate Railway service in
transaction-pooling mode (see Stage 3.3 below).

### 2.4 Cache pressure under multi-worker

Once 4+ workers share the same Redis, watch:
- `INFO stats.evicted_keys` on Redis — if growing, the 256 MB cap on the
  `redis` service is too small. Raise it on the Railway dashboard.
- Cache stampedes: when a hot key expires, all workers will recompute
  simultaneously. The current `cache.set(...)` pattern is fine for our
  60s TTLs but if you cache anything expensive (>500ms recompute), wrap
  it with a probabilistic-early-expiration pattern or
  `cache.get_or_set()` with a lock.

---

## Stage 3 — Multiple Railway replicas (horizontal)

When a single container can't be bumped any higher (RAM tier maxed out,
or you want zero-downtime deploys), add replicas. **Each replica is an
independent container running the same image.**

### 3.1 Bump replica count

Dashboard: `railway open` → service → **Settings → Deploy → Replicas** → 3.

Or via CLI:
```bash
railway service set --replicas 3 --service backend-django
railway service set --replicas 3 --service backend-flask
```

### 3.2 What MUST be stateless before going past 1 replica

Audit each item below before the first `replicas > 1` deploy:

| State                      | Current location                  | Multi-replica fix                       |
|----------------------------|-----------------------------------|------------------------------------------|
| Django request cache       | Redis (✓ already shared)          | nothing — already correct                |
| Django sessions            | DB-backed (`django.contrib.sessions`) | nothing — already correct           |
| Flask session              | `manage_session=True` in-memory   | switch to `flask-session` w/ Redis backend |
| SocketIO rooms / broadcasts| in-process                        | **Stage 1.3 (Redis message_queue) is the prerequisite** |
| File uploads (`/media`)    | Ephemeral container filesystem    | S3 / R2 / Railway volume + `MEDIA_URL` rewrite |
| In-process locks / counters| any `threading.Lock` in handlers  | move to Redis-backed lock if cross-replica correctness matters |
| In-process background tasks| any `Thread(...)` in handler code | move to Celery or Railway cron service   |

**Flask sessions fix** (concrete, file-level):

File: `backend/Pipfile` — add `flask-session = "*"`.

File: [`backend/app.py`](../backend/app.py):
```python
from flask_session import Session  # new import

app.config["SESSION_TYPE"] = "redis"
app.config["SESSION_REDIS"] = redis.from_url(os.environ.get("REDIS_URL"))
Session(app)
```

**File uploads fix** is more involved — defer until users actually
upload enough to fill a single container.

### 3.3 PgBouncer in front of Postgres

Once you have replicas × workers × threads > 80 connections, you need
connection pooling.

Add as a Railway service:
```bash
railway add --service pgbouncer --image edoburu/pgbouncer:latest

railway variables --service pgbouncer \
  --set "DATABASE_URL=${{Postgres.DATABASE_URL}}" \
  --set "POOL_MODE=transaction" \
  --set "MAX_CLIENT_CONN=1000" \
  --set "DEFAULT_POOL_SIZE=20"
```

Then point Django and any other PG consumer at PgBouncer instead of
Postgres directly:
```bash
railway variables --service backend-django \
  --set "DATABASE_URL=postgresql://USER:PASS@pgbouncer.railway.internal:6432/origin"
```

(You'll need to substitute the actual user/pass from `${{Postgres.PGUSER}}`
/ `${{Postgres.PGPASSWORD}}` — Railway reference vars don't auto-rewrite
the hostname when nested.)

> **Transaction mode caveat.** `pgbouncer` in transaction-pool mode
> breaks prepared statements and `LISTEN/NOTIFY`. Django uses neither by
> default. Verify before flipping — read the
> [PgBouncer compatibility list](https://www.pgbouncer.org/features.html).

---

## Stage 4 — Database scaling

Only relevant once Postgres CPU or storage becomes the bottleneck, which
on this workload is probably far past 10x current traffic.

### 4.1 Read replica + router

Railway exposes Postgres read replicas as a separate plugin. Add one:
```bash
railway add --database postgres-replica
```

Wire Django to route reads:

File: `backend_django/apis/settings.py` (extend the existing
`DATABASES` block):
```python
DATABASES = {
    "default": dj_database_url.parse(os.environ["DATABASE_URL"], ...),
    "replica": dj_database_url.parse(os.environ["DATABASE_REPLICA_URL"], ...),
}
DATABASE_ROUTERS = ["origin.routers.ReplicaRouter"]
```

File: new `backend_django/origin/routers.py`:
```python
class ReplicaRouter:
    def db_for_read(self, model, **hints):
        return "replica"
    def db_for_write(self, model, **hints):
        return "default"
    def allow_relation(self, *args, **kwargs):
        return True
    def allow_migrate(self, db, *args, **kwargs):
        return db == "default"  # never run migrations on replica
```

**Replication lag caveat.** A read immediately following a write may not
see the write yet. Endpoints that POST-then-GET inside the same handler
(or that the client expects to be read-your-writes consistent) should
opt out by routing to default explicitly:
```python
Model.objects.using("default").filter(...)
```

### 4.2 Partitioning chat message tables

When `origin_dmmessages` / `origin_gmmessages` / etc. exceed
~50M rows, partition them by `chat_id` range (preferred) or `ts_sent_at`
month. Django itself doesn't manage partitions — use raw SQL in a
migration or `django-postgres-extra`.

This is a long migration that needs careful planning; budget a sprint
and dual-write through the change.

---

## Cheat sheet: file changes per stage

| Stage | Change                                            | Files                                                                                      |
|-------|---------------------------------------------------|--------------------------------------------------------------------------------------------|
| 1.1   | Django threads ↑                                  | `backend_django/Dockerfile`                                                                |
| 1.2   | Flask → gunicorn                                  | `backend/Dockerfile` (or wherever Flask start cmd lives) + `Pipfile` lock check            |
| 1.3   | SocketIO message_queue                            | `backend/app.py`, Railway env on `backend-flask`                                           |
| 2.1   | Django workers ↑                                  | `backend_django/Dockerfile`                                                                |
| 2.2   | Flask workers ↑ (after 1.3)                       | `backend/Dockerfile`; verify React socket config uses `transports: ['websocket']`         |
| 2.3   | Postgres `max_connections` ↑                      | Railway dashboard → Postgres → Configure                                                   |
| 3.1   | Replicas                                          | Railway dashboard (or `railway service set --replicas N`)                                  |
| 3.2   | Flask sessions → Redis                            | `backend/Pipfile`, `backend/app.py`                                                        |
| 3.2   | File uploads → object storage                     | `backend_django/apis/settings.py` (`DEFAULT_FILE_STORAGE`, `STORAGES`)                     |
| 3.3   | PgBouncer service                                 | New Railway service; rewrite `DATABASE_URL` on Django                                      |
| 4.1   | Read replica + router                             | `backend_django/apis/settings.py`, new `backend_django/origin/routers.py`                  |
| 4.2   | Partitioning                                      | New migration files; coordinated multi-deploy                                              |

---

## Rolling back

Every change above is a single-file or single-env-var revert. Specific
gotchas:

- **Reverting `--workers 4` → `--workers 1`** is instant. Existing
  in-flight requests on the killed workers will 502; for zero-downtime,
  set `--graceful-timeout 30` first and let in-flight finish.
- **Reverting Redis message_queue (Stage 1.3)** is safe to do at any
  worker count down to 1, but **NOT** while running multi-worker — room
  broadcasts will silently break across processes.
- **Reverting PgBouncer** requires pointing `DATABASE_URL` back at
  Postgres directly. Connections will jump on the next deploy; if PG
  `max_connections` was lowered in the meantime, raise it back first.
- **Reverting read replica routing** — `DATABASE_ROUTERS = []` and
  redeploy. Reads instantly hit the writer again.

---

## What this doc does NOT cover

- CDN / edge caching for static assets and `/media/` (separate concern;
  Railway already serves via whitenoise + edge).
- Frontend scaling (handled by Vercel/Railway-Vite automatically).
- OpenSearch sharding (current single-node is fine for MVP; see
  `01_agentic_ai_opensearch_mvp_roadmap.md` for the longer plan).
- Disaster recovery / multi-region (out of scope until paid tier).
