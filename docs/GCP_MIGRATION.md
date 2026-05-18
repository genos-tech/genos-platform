# Migrating from Railway to GCP

Short answer: **medium effort, ~1-2 weeks of focused work for someone
already familiar with GCP, 3-4 weeks otherwise.** The application code
barely changes. Most of the work is infra plumbing — VPC, secrets, IAM,
service-to-service networking. The only meaningful headache is
**OpenSearch**, which has no drop-in managed GCP equivalent.

This doc is a brief roadmap, not a full runbook. AWS is similar in
structure; ECS/Fargate → Cloud Run, RDS → Cloud SQL, ElastiCache →
Memorystore, OpenSearch Service → has a managed equivalent on AWS
(this is the one place AWS is materially easier than GCP).

---

## Service mapping

| Railway today                | GCP                                                   | Notes |
|------------------------------|-------------------------------------------------------|-------|
| `frontend` (Vite/React)      | Cloud Storage + Cloud CDN, **or** Firebase Hosting    | Static site; either works. Firebase has nicer DX. |
| `backend-django` (HTTP)      | Cloud Run (gen2)                                      | Containerized as-is. Use Cloud Run's Min/Max instances for autoscaling. |
| `backend-flask` (WebSocket)  | Cloud Run (gen2) **or** GKE                           | See "WebSocket gotcha" below. |
| `backend-collab` (Node WS)   | Same as Flask                                         | Same WebSocket considerations. |
| `Postgres`                   | Cloud SQL for PostgreSQL                              | Direct managed equivalent; supports `CONN_MAX_AGE`, health checks. |
| `Redis`                      | Memorystore for Redis                                 | Direct managed equivalent. Same `REDIS_URL` shape. |
| `opensearch`                 | **No drop-in.** Options: self-managed on GKE/GCE, Elastic Cloud on GCP, Vertex AI Search (different product) | Biggest unknown — see below. |
| `opensearch-reindexer` (cron)| Cloud Scheduler + Cloud Run Jobs                      | Direct equivalent. |
| `demo-user-cleanup` (cron)   | Cloud Scheduler + Cloud Run Jobs                      | Direct equivalent. |
| Env-var references (`${{X.Y}}`) | Secret Manager + env var bindings                  | Code keeps reading `os.environ.get(...)` — only the wiring changes. |
| `railway.internal` DNS       | Serverless VPC Connector + internal DNS               | Cloud Run reaches Cloud SQL/Memorystore over private IPs via a VPC connector. |
| CI/CD (auto-deploy on push)  | Cloud Build trigger + Artifact Registry               | Or keep GitHub Actions and push images to Artifact Registry. |

---

## What stays the same (no code changes)

- All Python (Django + Flask) source code
- `Pipfile` / `Pipfile.lock`
- Dockerfile build steps (you may need to add Cloud SQL's IAM auth plugin, otherwise unchanged)
- All `os.environ.get("X")` calls — env vars are env vars
- Database schema and migrations
- Redis cache code (key shapes, TTLs, `IGNORE_EXCEPTIONS=True`)
- React frontend (only `VITE_*` env-var values change)

---

## What needs code/config changes

1. **Internal hostnames.** Anywhere a service hardcodes
   `*.railway.internal`, replace with the VPC connector's resolved DNS
   (typically the Cloud SQL instance's private IP, or `redis-host:6379`
   for Memorystore). Grep for `railway.internal` across the repo before
   the cutover.

2. **File uploads (`/media/`).** Railway uses an ephemeral container
   filesystem or a mounted volume. On Cloud Run, the container is fully
   stateless — you **must** move uploads to Cloud Storage. Concretely:

   ```python
   # backend_django/apis/settings.py
   STORAGES = {
       "default": {
           "BACKEND": "storages.backends.gcloud.GoogleCloudStorage",
           "OPTIONS": {"bucket_name": os.environ["GCS_MEDIA_BUCKET"]},
       },
       "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
   }
   ```

   Add `django-storages[google]` to `Pipfile`. Existing files need a one-time
   sync (`gsutil -m cp -r` from a temporary Railway shell to the GCS bucket).

3. **Cloud Run request timeout.** Default is 5 min, max is 60 min (gen2).
   Long-lived Socket.IO connections must use Cloud Run gen2 with
   `--timeout=3600` AND `session affinity` enabled to keep the same
   instance for the lifetime of the WebSocket. If you outgrow 60 min, move
   the Flask service to **GKE** (Kubernetes) where there's no timeout cap.

4. **PostgreSQL connection method.** Cloud Run reaches Cloud SQL via
   either:
   - **Public IP** + Cloud SQL Auth Proxy sidecar (simplest)
   - **Private IP** via Serverless VPC Connector (recommended, no public exposure)

   Either way the `DATABASE_URL` shape stays the same; only the host
   changes. Add the Cloud SQL Auth Proxy to the Dockerfile if you pick
   the IAM-auth path.

5. **Secrets.** Replace Railway env vars with Secret Manager refs:
   ```bash
   gcloud secrets create JWT_SECRET_KEY --data-file=- <<< "$JWT_SECRET"
   gcloud run services update backend-django \
     --update-secrets JWT_SECRET_KEY=JWT_SECRET_KEY:latest
   ```

---

## WebSocket gotcha (Flask)

This is the only piece where GCP is materially different from Railway.

**Cloud Run gen2** does support WebSockets, but:
- 60-minute hard cap per request (Socket.IO reconnects when hit; fine for most apps)
- Requires `--session-affinity` (otherwise reconnects scatter across instances and `message_queue` traffic spikes)
- Requires `--cpu-boost` for fast cold-start handshakes
- Concurrency setting matters — set `--concurrency=200` (default 80 is too low for gevent)

**GKE Autopilot** is the alternative if the 60-min cap is a problem (e.g.,
clients on cellular reconnecting constantly). GKE has no timeout but adds
significant infra overhead — a Deployment + Service + Ingress + autoscaler.

For an MVP, start with Cloud Run gen2 + session affinity + REDIS_URL
message queue. Migrate to GKE only if Socket.IO connection churn
becomes the dominant cost.

---

## OpenSearch on GCP — the actual hard part

There is no managed OpenSearch on GCP. Pick one:

| Option                                  | Effort  | Cost            | Notes |
|-----------------------------------------|---------|-----------------|-------|
| Self-manage on GKE                      | High    | ~$50-200/mo     | Use the OpenSearch Helm chart. You own backups, upgrades, security. |
| Self-manage on a single GCE VM          | Medium  | ~$25-100/mo     | Mirrors current Railway "single Docker container" setup. Easy for MVP, no HA. |
| **Elastic Cloud on GCP marketplace**    | Low     | starts ~$95/mo  | Fully managed by Elastic. Drop-in for OpenSearch (close enough; small client-library diffs). |
| Migrate to Vertex AI Search             | Highest | usage-based     | A different product (managed RAG). Would require rewriting `origin/search_engine/` substantially. |

Recommendation: **Elastic Cloud** unless cost is a hard ceiling. The
~$95/mo buys back probably two engineer-weeks of operational burden.

If you self-manage on GCE: replicate the docker-compose `opensearch` block as
a one-off VM with `gcloud compute instances create-with-container`. The
existing `opensearch_setup` + reindexer cron then work unchanged.

---

## Migration order (suggested)

Do this *in parallel* with Railway still running — flip DNS only at the
end. Total wall-clock ~10 days assuming familiarity with GCP.

1. **Day 1-2: Foundation.**
   Create GCP project. Enable APIs (Cloud Run, Cloud SQL, Memorystore,
   Cloud Build, Artifact Registry, Secret Manager, Serverless VPC). Set up
   VPC + Serverless VPC Connector. Provision Cloud SQL + Memorystore.

2. **Day 3: Postgres snapshot + restore.**
   `pg_dump` from Railway Postgres → `pg_restore` into Cloud SQL. Verify
   row counts. Save the dump as a snapshot for the cutover.

3. **Day 4-5: Build images + deploy Django.**
   Push the existing `backend_django/Dockerfile` image to Artifact Registry.
   Deploy to Cloud Run. Point it at the new Cloud SQL + Memorystore.
   Smoke test with `curl` against the Cloud Run URL.

4. **Day 6: Deploy Flask + collab.**
   Same pattern. Enable `--session-affinity` and `--cpu-boost`. Test
   WebSocket round-trip from a local browser.

5. **Day 7: Search engine.**
   Spin up Elastic Cloud (or your chosen option). Run
   `manage.py opensearch_reindex` against the new endpoint. Verify
   queries return results.

6. **Day 8: Cron jobs.**
   Create Cloud Run Jobs for `opensearch-reindexer` and
   `demo-user-cleanup`. Wire up Cloud Scheduler with the same cron expressions.

7. **Day 9: Frontend.**
   Build the React bundle with new `VITE_*` URLs pointing at the GCP
   services. Deploy to Firebase Hosting or Cloud Storage+CDN.

8. **Day 10: Cutover.**
   Re-snapshot Postgres for any data drift since Day 3.
   Flip DNS for the public domains (use a low-TTL `CNAME` switch).
   Stop the Railway services after 24h of stable traffic on GCP.

**Rollback at any stage** = flip DNS back. The Railway stack stays
running and warm throughout the migration.

---

## Cost ballpark

For workload similar to current Railway usage (~$30-50/mo total):

| Component                          | GCP cost (approx)   |
|------------------------------------|---------------------|
| Cloud Run (3 services, min=0)      | $5-15/mo            |
| Cloud SQL (db-f1-micro)            | $10-15/mo           |
| Memorystore (1 GB Basic)           | $35/mo              |
| Cloud Storage (uploads + static)   | $1-3/mo             |
| Cloud Scheduler + Cloud Run Jobs   | <$1/mo              |
| Egress + load balancer             | $5-15/mo            |
| **OpenSearch (Elastic Cloud)**     | **$95/mo**          |
| **Total**                          | **~$150/mo**        |

GCP is **roughly 3-5× more expensive** than Railway at this scale,
primarily because Memorystore and Elastic Cloud both have per-hour
minimums. The trade-off is mature infra: native VPC, IAM, audit logs,
multi-region readiness, better autoscaling at large scale.

---

## Should you do it?

**Stay on Railway if:**
- You're under ~1000 daily active users
- You don't need multi-region
- You're happy with the operational defaults
- Cost matters more than fine-grained control

**Move to GCP (or AWS) when:**
- You need compliance certifications (SOC 2, HIPAA, etc.) that Railway
  doesn't formally cover
- You're hitting Railway's per-service resource limits
- You want VPC-isolated services with custom networking
- You're integrating with other GCP products (BigQuery, Vertex AI,
  Pub/Sub) — colocation matters
- A specific GCP service (Vertex AI, BigQuery streaming, etc.) is
  central to a new feature

The optimizations from the Redis + indexes + worker tuning pass that
landed earlier work identically on GCP — none of that work is wasted by
a migration. Same Dockerfile, same `Pipfile`, same query patterns. The
migration is plumbing, not a rewrite.
