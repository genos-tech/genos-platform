# genos-platform

Infrastructure and local orchestration for the Genos system. This repo ships no
application code of its own — it's the glue that ties the service repos together
(docker-compose dev stack, Terraform). System **documentation** lives in its own
repo, [genos-docs](https://github.com/genos-tech/genos-docs).

The other repos:

| Service                                                          | Role                                             |
| ---------------------------------------------------------------- | ------------------------------------------------ |
| [genos-api](https://github.com/genos-tech/genos-api)             | Django + DRF backend, Spotlight AI + OpenSearch  |
| [genos-sockets](https://github.com/genos-tech/genos-sockets)     | Flask Socket.IO real-time messaging              |
| [genos-collab](https://github.com/genos-tech/genos-collab)       | Hocuspocus/Yjs collaborative editing             |
| [genos-frontend](https://github.com/genos-tech/genos-frontend)   | React + Vite web client                          |
| [genos-docs](https://github.com/genos-tech/genos-docs)           | System documentation (architecture, runbooks)    |

## Layout

| Path                        | What it is                                                         |
| --------------------------- | ------------------------------------------------------------------ |
| `docker/docker-compose.yml` | Local dev stack — brings up all services + backing stores          |
| `docker/opensearch/`        | Custom OpenSearch image (ICU + Kuromoji analyzers, multilingual); production security config + `make-certs.sh` |
| `docker/python/`, `react/`, `ingestion/` | Build contexts / Dockerfiles for the compose stack    |
| `infra/tf/`                 | Terraform (WarpStream virtual cluster, schema registry, …)         |
| `infra/deployments/`        | Deployment configs (kafka, minio, warpstream)                      |

## Local development

The stack bind-mounts the service repos, so check them out as siblings of this one
(`genos-api`, `genos-sockets`, `genos-collab`, `genos-frontend` next to `genos-platform`):

```bash
cd genos-platform/docker
docker compose up -d --build --wait
```

- **`--wait`** blocks until every container is healthy and **fails, naming the container**, when one
  exits or never becomes healthy. Without it compose prints "Started" for a container that dies a
  second later (the api used to, after a `git pull`).
- **First run** pulls images and builds the api and sockets dev images; allow a few minutes. Later
  runs take about half a minute.
- **No `.env` is needed.** `docker/.env` is gitignored and optional: every value has a dev default,
  and the file only holds what switches features on (AI providers, Stripe, Web Push, a GCP key).
- **After a `git pull`**, just run the command again, or restart. The Node services run `npm install`
  at every start, and the Python ones (api, sockets) now install their locked dependencies at start
  when the image is behind the repo's lockfile (`docker/dev-sync-deps.sh`). `--build` bakes them into the
  image, which skips that step.
- **When something is not healthy:** `docker compose ps -a`, then `docker compose logs <service>`.
  The status column shows `(healthy)`, `(unhealthy)` or `Exited (n)`.
- **Stop it:** `docker compose stop` keeps your data; `docker compose down` removes the containers
  (named volumes, including the database, stay unless you add `-v`).

This starts:

| Service                 | Port(s)        | Notes                                       |
| ----------------------- | -------------- | ------------------------------------------- |
| frontend (React)        | 3000           |                                             |
| backend (Django + Flask)| 8889, 8890     | genos-api (8890) + genos-sockets (8889)     |
| collab (Hocuspocus)     | 8891           |                                             |
| postgres                | 15432 → 5432   | db `origin`                                 |
| opensearch              | 9200, 9600     | custom multilingual image; security off (local only) |
| opensearch-dashboards   | 5601           | local only, never deployed                  |
| redis                   | 16379 → 6379   |                                             |

Secrets (VAPID keys, OAuth client secrets, GCP service-account key, provider API
keys) are supplied via `docker/.env` and mounted files — all gitignored. See the
`environment:` block in `docker/docker-compose.yml` for the full list.

## Run the api tests without live credentials

The compose `api` environment carries the real model and billing keys, so a test container made from it
could make a BILLED call the moment a test forgot to stub one. Use the key-free runner instead:

```
cd genos-platform/docker
docker compose up -d pg redis opensearch        # once; the api image must be built once too
./dt.sh ~/git/genos-split/genos-api mine 'python manage.py test origin.tests.test_foo --noinput'
```

`docker/test.env` is generated from the compose file by `make-test-env.sh` (no credentials, no
dev-only AI flags, gitignored). Give each concurrent run its own `<db-suffix>` (`mine` above): two
`manage.py test` on the same suffix destroy each other's database. genos-api's `settings_test`
also refuses a `manage.py test` run that has a live key in its environment (opt out on purpose with
`ALLOW_LIVE_LLM_IN_TESTS=1`).

If the dev Postgres (`genos-pg`) crashes or restarts mid-run, a test run used to end with ~1,500
`setUpClass ... in recovery mode` errors (MIP-1633). Now genos-api's test runner stops at the first
such error and says so, and `dt.sh` checks the `genos-pg` log after the run and exits 3 with a
"POSTGRES CRASHED/RESTARTED" message when it saw a restart (`DT_PG=<name>` for another container).
Either message means the results are not valid: re-run.

## Infrastructure

`infra/tf/` holds the Terraform for the streaming/eventing infra (WarpStream
virtual cluster + schema registry on AWS `ap-southeast-1`). Standard workflow:

```bash
cd infra/tf
terraform init
terraform plan
terraform apply
```

State and `*.tfstate*` files are gitignored — configure a backend before use.

## Documentation

System documentation moved to its own repo:
**[genos-docs](https://github.com/genos-tech/genos-docs)** — architecture and
design (`SPOTLIGHT_ARCHITECTURE.md`, `OPENSEARCH_SYSTEM_OVERVIEW.md`),
implementation histories (the numbered `NN_*_implementation.md` series), and
operator runbooks (`RAILWAY_DEPLOY.md`, `OPENSEARCH_COMMANDS.md`,
`HOW_TO_TEST.md`, `MODEL_SWITCHING.md`, and more). It kept the full git history
of the docs.
