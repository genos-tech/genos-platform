# Dev Postgres: the `chat_app` collation-version warning (MIP-1637)

Every connection to the `chat_app` database on `genos-pg` logs

```
WARNING:  database "chat_app" has a collation version mismatch
DETAIL:  The database was created using collation version 2.36, but the operating system provides version 2.41.
```

Postgres stores the glibc version a database was created with and compares it on connect. The `db-store`
volume was created when `postgres:15` was Debian 12 (glibc 2.36); the image is now Debian 13 (glibc 2.41).
Text indexes built under the old glibc *can* be wrong under the new one, which is why Postgres warns.

## What was measured (2026-11-16, read-only; `genos-pg` was not changed)

| Fact | Result |
| --- | --- |
| Databases with a mismatch | Only `chat_app` (2.36 vs 2.41). `origin`, `origin_perf904`, `eval_paid`, `postgres`, `template1` and all `test_origin_*` are 2.41 |
| Who uses `chat_app` | Nothing in the compose stack: collab's `PG_DATABASE` is `origin`, the api uses `origin`. Until genos-collab #31 (MIP-1638) merged, the only references were genos-collab's *defaults* (`server.js`, `orphanSweep.js`) and its README, which told a local run outside compose to use `chat_app`; its default is now `origin`. Railway sets `PG_DATABASE` explicitly on `backend-collab` (to `railway`), so it never used the default |
| Contents | 1 table, `yjs_documents` (381 rows, 1.2 MB, last write 2026-06-06), no extensions |
| Collation-dependent indexes | One: `yjs_documents_pkey`, btree on `document_name varchar(255)`, default collation |
| Is that index wrong? | No evidence. `bt_index_check(..., heapallindexed)` passed on every btree index of `chat_app` and `origin` on a physical copy (below): the stored order matches what glibc 2.41 produces, which is the property that matters. Corroborating: all 381 keys are ASCII (`task-body:N`, `chat-note:N`, ...) and sort the same under `en_US.utf8` and `C` (measured), so the old and new glibc had little room to disagree |
| Is the data only here? | 323 of the 381 documents do not exist in `origin` or `origin_perf904`; the 58 shared ones differ in content. Do not drop it without a backup |
| New test databases | Not affected today: Django creates them from `template1`, which is 2.41. But when a **template** mismatches, `CREATE DATABASE` fails with `ERROR: template database "template1" has a collation version mismatch` (reproduced on a throwaway container). The next glibc change under this volume would therefore break every test-database creation, not just warn |

`origin` and `template1` carry 2.41 although the volume is older than the image's glibc, so each was
refreshed or recreated at some point (not recorded). If it was refreshed without a REINDEX, `origin`'s indexes
could still be stale; the amcheck run below says they are consistent now.

## Options for `chat_app` (Ken decides; none was applied)

All commands run from the host against the shared container. `ALTER DATABASE ... REFRESH COLLATION VERSION`
can be run while connected to any database (tried on a throwaway container: it logs `changing version from
2.36 to 2.41` and the connect warning is gone).

1. **Leave it.** Harmless for the one index it has; the warning stays in the log of every `chat_app` connection
   (nothing connects to it).
2. **Refresh the recorded version (smallest fix, no REINDEX needed here).** Sound for `chat_app` only,
   because amcheck showed its one collation-dependent index is consistent under 2.41 (above). Do **not**
   copy this for another database without running the amcheck on it first: a refresh without a REINDEX hides
   a stale index permanently.
   ```bash
   docker exec genos-pg psql -U postgres -d postgres -c "ALTER DATABASE chat_app REFRESH COLLATION VERSION"
   ```
   Verify nothing is left:
   ```bash
   docker exec genos-pg psql -U postgres -Atc "SELECT datname FROM pg_database WHERE datcollversion IS DISTINCT FROM pg_database_collation_actual_version(oid) AND datname <> 'template0'"
   ```
   (empty output = no mismatch). If you want to rebuild anyway first, `docker exec genos-pg psql -U postgres -d chat_app
   -c "REINDEX DATABASE chat_app"` and then the refresh above. `REINDEX` locks `yjs_documents` for a moment.
3. **Back up, then drop.** Only if nobody still runs genos-collab with `PG_DATABASE=chat_app` (its README and defaults say `origin` since #31):
   ```bash
   docker exec genos-pg pg_dump -U postgres -Fc chat_app > ~/chat_app-2026-11-16.dump \
     && docker exec -i genos-pg pg_restore -l < ~/chat_app-2026-11-16.dump | grep -c yjs_documents   # 2+ = readable
   docker exec genos-pg psql -U postgres -c "DROP DATABASE chat_app"
   ```
   Restore with `pg_restore -U postgres -d <new db> ~/chat_app-2026-11-16.dump`.

## Checking index integrity without touching the shared database

Do **not** `pg_dump` and restore to check indexes: a restore rebuilds every index under the new glibc, so any
check on it passes. Copy the data directory instead (read-only mount, own container, own port, remove after):

```bash
docker volume create v1637
docker run --rm -v docker_db-store:/src:ro -v v1637:/dst postgres:15 sh -c 'cp -a /src/. /dst/ && rm -f /dst/postmaster.pid'
docker run -d --name pg1637 --memory 1g -p 15497:5432 -v v1637:/var/lib/postgresql/data postgres:15
for d in chat_app origin; do
  docker exec pg1637 psql -U postgres -d $d -c "CREATE EXTENSION amcheck" \
    -c "SELECT i.indexrelid::regclass, bt_index_check(i.indexrelid, true) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
        JOIN pg_am am ON am.oid=c.relam WHERE am.amname='btree' AND i.indisvalid AND c.relpersistence <> 't'"
done            # an ERROR line names a corrupt index; none = consistent
docker rm -f pg1637; docker volume rm v1637
```

A copy of a live data directory is crash-consistent, not atomic: do it while the databases you check are idle
(`genos-pg` need not stop; `chat_app` and `origin` were idle). Postgres replays WAL on the copy's first start,
which is why it logs "not properly shut down". If amcheck reports an error on a database that was busy, take the
copy again before believing it. The volume name assumes compose runs from `docker/` under the default project. This is how the table above was measured: 123 `chat_app` and 807 `origin`
btree indexes (system catalogs included), no error.

## The image tag

`postgres:15` floats: a `docker pull` or a fresh machine gets whatever Debian the tag points at that day, and a
Debian jump changes glibc under an existing volume. `docker/docker-compose.yml` pins the OS flavour
(`postgres:15-trixie`, Debian 13, glibc 2.41, the one the volume's other databases already use); minor
versions of Postgres 15 still float, which does not change collations. A plain `postgres:15.x` tag would not
pin glibc. Bump the pin on purpose, and when the OS changes run the amcheck above and
`ALTER DATABASE ... REFRESH COLLATION VERSION` (plus `REINDEX DATABASE` where it flagged) for **`template1`
first**, or test-database creation fails. `genos-pg`'s `template1` is 2.41 today; a volume on another machine
that still has a 2.36 `template1` needs that refresh before it uses this image. GitHub Actions service
containers (`postgres:15` in genos-api's workflows) start from an empty cluster in every job, so they never
carry an old version; they float independently of this pin.

## Postgres 18 (MIP-2964)

The dev stack moved from `postgres:15-trixie` to `postgres:18-trixie` to match production. A data directory written
by 15 does not open under 18, so the `db-store` volume is created fresh (the 18 image also mounts at
`/var/lib/postgresql`, not `.../data`). A fresh volume is initialised on Debian 13, so the 2.36/2.41 mismatch
described above does not exist on it. The commands in this file that name `postgres:15` describe the old volume.
