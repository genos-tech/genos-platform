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
| `docker/python/`, `react/`                | Build contexts / Dockerfiles for the compose stack    |
| `video/`                    | Films the app on demo data and renders product clips ([README](video/README.md)) |
| `tools/rotate/`             | `rotate`: the CLI that rotates production secrets ([README](tools/rotate/README.md)) |
| `tools/release/`            | `release`: puts what was merged live once a day. **Switched off** ([README](tools/release/README.md)) |
| `tools/testenv/`            | `testenv`: a test environment on Railway that is on only during a check ([README](tools/testenv/README.md)) |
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

The ports are published to this machine only (`DEV_BIND_ADDR=0.0.0.0` opens them to other devices).
On a Linux machine with both Docker Desktop and Docker Engine, see
[`docker/DOCKER_ENGINE.md`](docker/DOCKER_ENGINE.md): which one stacks that must stay up run on, and
what differs.

Secrets (VAPID keys, OAuth client secrets, GCP service-account key, provider API
keys) are supplied via `docker/.env` and mounted files — all gitignored. See the
`environment:` block in `docker/docker-compose.yml` for the full list.

## Dev Postgres: reading a crash (`genos-pg`)

`genos-pg` has crash-restarted four times in two days (2026-11-14 22:12, 11-15 11:21, 11-16 01:51 and
02:17 UTC): `server process (PID n) exited with exit code 2`, then `terminating any other active server
processes`, then recovery. The cause is **not found** (MIP-1636). It is not an OOM kill (that logs
`terminated by signal 9`), not shared memory, not laptop sleep. Exit code 2 is what a backend returns
when it takes SIGQUIT. In all four crashes that line is the FIRST thing logged, before `terminating any
other active server processes`, so the postmaster had not yet started the shutdown that sends SIGQUIT to
the other children: something else signalled that one backend (assumed, not shown). Every crash also came
with a stalled disk.

**Turn the diagnostics on without a restart.** All three settings are reloadable (`pg_settings.context`
is `superuser-backend` for the two `log_*` ones and `sighup` for `recovery_init_sync_method`, checked on
15.18), so this needs no recreate and no downtime; it only affects connections opened afterwards:

```bash
docker exec genos-pg psql -U postgres \
  -c "ALTER SYSTEM SET log_connections = on" \
  -c "ALTER SYSTEM SET log_disconnections = on" \
  -c "ALTER SYSTEM SET recovery_init_sync_method = syncfs" \
  -c "SELECT pg_reload_conf()"
```

`ALTER SYSTEM` writes `postgresql.auto.conf` in the `db-store` volume, so it survives a recreate. Undo with
`ALTER SYSTEM RESET <name>` plus `pg_reload_conf()`, **but only until the compose flags are merged**: the
`command:` flags on the `pg` service in `docker/docker-compose.yml` say the same thing and win over
`postgresql.auto.conf`, so afterwards you change them in the compose file. They are the durable copy for a
fresh volume, not a requirement.
**Merging a change to the `pg` service means the next `docker compose up` recreates `genos-pg`**, which
stops every test run on it: merge it when nothing is running.

The container log is unrotated, and each connection now adds about three lines. The compose healthcheck
(`pg_isready` every 5 s, over the local socket) logs `host=[local]` lines too; the commands below skip them
with `grep -v 'host=\[local\]'` where it matters.

`recovery_init_sync_method=syncfs` flushes the whole filesystem under the data directory, which in the Docker
VM is shared with the other containers' volumes. It replaces one fsync per file with one flush; it has not been
tried on a stalled disk, so treat it as an experiment (undo as above). Needs Linux 5.8+ (the VM runs 7.0).

**After a crash, read it in this order:**

```bash
# 1. The crash and what led up to it (PID n is the one named in "server process (PID n) exited")
docker logs --since 2h genos-pg 2>&1 | grep -E -B10 -A20 'exited with exit code|terminating any other|starting PostgreSQL'
# 2. Who that PID was: its "connection received: host=... port=..." line (logged before the startup
#    packet is read, so it exists even when the backend died silently), and the database it asked for.
#    Bound it by time: PIDs are reused. Replace 12345 and the times with the crash's.
docker logs --since 2026-11-16T01:40:00Z --until 2026-11-16T01:52:00Z genos-pg 2>&1 | grep -F '[12345]'
# 3. Which container that client was (TCP clients from other containers show their 172.x address;
#    clients on the Mac through port 15432 show the Docker gateway address instead).
#    The network is <compose project>_default, `docker_default` for this directory.
docker network inspect docker_default --format '{{range .Containers}}{{.Name}} {{.IPv4Address}}{{"\n"}}{{end}}'
# 4. How long recovery took, and whether the disk was the slow part
docker logs genos-pg 2>&1 | grep -E 'SIGKILL to recalcitrant|all server processes terminated|syncing data directory|redo (starts|done)'
```

`syncing data directory (syncfs)` is only printed when the sync takes more than 10 s, so its absence is good.
A long gap between `issuing SIGKILL to recalcitrant children` and `all server processes terminated`
means processes were stuck in the kernel (disk), not busy.

`docker events` keeps only the last 256 events in memory (measured on 29.9.2), so it cannot tell you
afterwards who sent a signal. To catch it next time, start a recorder before the crash and keep it
running; a `kill`/`exec_start` against `genos-pg` shows up with the signal or the command. It dies with
the terminal and with a Docker Desktop restart, so start it again after either (`signal` is empty for
actions other than `kill`):

```bash
nohup docker events --filter type=container --filter container=genos-pg \
  --format '{{.Time}} {{.Action}} {{.Actor.Attributes.signal}}' >> ~/genos-pg-events.log 2>&1 &
```

The Mac side (not the log) tells the rest: `ls -lt /Library/Logs/DiagnosticReports | grep -E
'Virtualization|docker|shutdown_stall'` lists the Docker VM's disk-write and CPU reports and any
shutdown stall; `pmset -g log | grep -E ' (Sleep|Wake) '` lists sleeps.

## Run the api tests without live credentials

The compose `api` environment carries the real model and billing keys, so a test container made from it
could make a BILLED call the moment a test forgot to stub one. Use the key-free runner instead:

```
cd genos-platform/docker
docker compose up -d pg redis opensearch        # once; the api image must be built once too
./dt.sh ~/git/genos-split/genos-api mine 'python manage.py test origin.tests.test_foo --noinput'
```

`docker/test.env` is generated from the compose file by `make-test-env.sh` (no credentials, no
dev-only AI flags, no `SOCKETS_INTERNAL_URL`/`_SECRET`, gitignored). The sockets push is left off
because CI runs without it, so "nothing is pushed" tests agree in both places; a test that wants the
push turns it on with `override_settings` (MIP-1723). `dt.sh` also blanks the two itself, so an old
`test.env` made before that change cannot bring them back; `docker compose` (the dev stack) is unaffected. `GEMINI_MODEL` is left out of
`test.env` and unset by `dt.sh` too (MIP-2490), so tests see the code's default model, as in CI. Give each concurrent run its own `<db-suffix>` (`mine` above): two
`manage.py test` on the same suffix destroy each other's database. genos-api's `settings_test`
also refuses a `manage.py test` run that has a live key in its environment (opt out on purpose with
`ALLOW_LIVE_LLM_IN_TESTS=1`).

`dt.sh` runs `docker-api:latest` (`DT_IMAGE=<tag>` for another). `docker compose up` does not rebuild an
image that exists, so after a lockfile change run `docker compose build api`; until then `dt.sh` warns
that the image was not built from the worktree's lock (MIP-2431).

If the dev Postgres (`genos-pg`) crashes or restarts mid-run, a test run used to end with ~1,500
`setUpClass ... in recovery mode` errors (MIP-1633). Now genos-api's test runner stops at the first
such error and says so, and `dt.sh` checks the `genos-pg` log after the run and exits 3 with a
"POSTGRES CRASHED/RESTARTED" message when it saw a restart (`DT_PG=<name>` for another container).
Either message means the results are not valid: re-run.

### Keep the test database off the SSD (`genos-pg-test`, MIP-1639)

Running the api suite on the shared `genos-pg` writes a lot to the Mac SSD. Measured on a throwaway Postgres
of the same image (15) on a Docker volume, 17,177 tests, one suite alone:

| What | Result |
| --- | --- |
| Creating and migrating one test database | about 48 MB of container block writes (about 35 s) |
| All plain `TestCase` tests (first 17 min) | 0.95 GB container block writes |
| The `TransactionTestCase` classes Django runs last (the next 7.5 min) | 5.4 GB, 99 % of the backend buffer writes. In the sampled Postgres these were `TRUNCATE` of every table (Django's flush after each such test) and the `post_migrate` re-inserts |
| 198 of those tests (undo, resume, decide, mention modules) | Docker VM disk (`/proc/diskstats vda`): **6,839 MB** disk-backed; 477 MB with `fsync=off, synchronous_commit=off, full_page_writes=off`; **4 MB** on tmpfs with the same flags. Wall time 136 s, 66 s, 59 s |

`docker stats` BlockIO counts about a quarter of what the VM disk saw (1.79 GB against 6.84 GB for the 198
tests; the other containers wrote 0.2 GB meanwhile), so use the VM counter when you measure this. The phase split is a time-window
correlation from 5 s samples, not a per-statement attribution.

`pg-test` is a second Postgres (`genos-pg-test`) whose data directory is tmpfs (RAM) and whose durability is
off. It is not started by `docker compose up` (profile `test`) and `genos-pg`, which holds the app's data, is
untouched.

```bash
cd genos-platform/docker
docker compose --profile test up -d --wait pg-test     # once; RAM only as the test databases need it (tmpfs cap 6g, container cap 8g)
./dt.sh ~/git/genos-split/genos-api mine 'python manage.py test origin.tests.test_foo --noinput'
```

`dt.sh` picks the database with `DT_DB`: `auto` (default) uses `genos-pg-test` when it is running and healthy and the
shared `genos-pg` otherwise, so nothing changes until you start it (its network and name assume the default compose project, `docker_default`, like the rest of `dt.sh`); `tmpfs` starts it for you; `shared`
always uses `genos-pg`. It says which one it used. The crash check (`DT_PG`) then watches `genos-pg-test`.

`pg-test` allows 300 connections. A `pg-test` that was started before that setting keeps the old limit
until it is recreated, and **recreating it drops every running test's database**: `DT_DB=tmpfs` and
`docker compose --profile test up` recreate it when its settings changed, so do it when nobody is testing
(`docker compose --profile test up -d --wait pg-test`).

The data directory is capped at 6 GB (`PG_TEST_TMPFS_SIZE`, container cap `PG_TEST_MEM_LIMIT`, 8 GB) and
the server writes the least WAL (`wal_level=minimal`): at 2 GB, several whole suites at once filled it and one
test failed with `DiskFull` (MIP-2649). Like the connection limit, a running `pg-test` keeps its old settings
until it is recreated. `dt.sh` drops its run's own databases afterwards (not with `--keepdb`) and says so when
the server ran out of space.

Limits, on purpose: the data is gone when the container stops, crashes or Docker restarts (fine for test
databases, never put anything else there); a run whose `dt.sh` is itself killed leaves its `test_origin_<suffix>` databases in
RAM (the next run with the same suffix drops them; or `docker exec genos-pg-test psql -U postgres -c 'DROP DATABASE test_origin_<suffix>'`; do not restart `pg-test` while other runs use it); it still shares redis and opensearch with the rest
of the stack. A full suite measured identical on both (17,177 tests, OK); it is not shown to be faster
(1,704 s against 1,476 s, other agents were running), the 198-test subset was 2.3x faster. Stop it with
`docker compose --profile test stop pg-test` (not checked: whether a plain `docker compose down` removes it).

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
