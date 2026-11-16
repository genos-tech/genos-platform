#!/bin/sh
# Run a command in a throwaway api container on a git worktree, with NO paid credentials (MIP-1466).
#
#   docker/dt.sh <path-to-genos-api-checkout-or-worktree> <db-suffix> '<shell command>'
#   docker/dt.sh ~/git/genos-split/genos-api mine 'python manage.py test origin.tests.test_foo --noinput'
#
# * The environment is docker/test.env (made by make-test-env.sh on first use): the compose env minus
#   every credential. `settings_test` refuses a test run that has any.
# * Each caller picks its own <db-suffix>: the test database is `test_origin_<suffix>`, so several
#   runs can share one Postgres. Never start two `manage.py test` with the same suffix.
# * If the Postgres server crashed, restarted or was stopped while the command ran (MIP-1633: a backend
#   exited with code 2 mid-suite and ~1,500 test classes then failed with "in recovery mode"), this says
#   so after the run and exits 3 when the command itself had succeeded: the results are not valid,
#   re-run. Set DT_PG to the Postgres container's name if it is not genos-pg. (SIGINT/SIGTERM sent to
#   this script are forwarded to the container, as when it was a plain `exec docker run`.)
# * Where the test database lives (MIP-1639). On a disk-backed Postgres the api suite's TransactionTestCase
#   tests (TRUNCATE of every table after each test, fsync'd) write gigabytes to the Mac SSD; a tmpfs
#   Postgres with durability off writes none (README, "Run the api tests without live credentials"). DT_DB:
#     auto (default)  use the tmpfs Postgres `genos-pg-test` (data in RAM, durability off) if it is running,
#                     otherwise the shared genos-pg exactly as before
#     tmpfs           use genos-pg-test, starting it first (`docker compose --profile test up -d --wait pg-test`)
#     shared          always the shared genos-pg
#   DT_TEST_DATABASE_URL overrides the URL used for genos-pg-test.
# * Needs the dev stack's redis/opensearch up and the api image built once (`docker compose build api`);
#   and pg (`docker compose up -d pg redis opensearch`) unless the tmpfs Postgres is used.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 3 ] || { sed -n 2,26p "$0"; exit 2; }
WT="$1"; SUF="$2"; shift 2
[ -f "$HERE/test.env" ] || "$HERE/make-test-env.sh"
# Which Postgres: the shared one (test.env says `pg`) or the tmpfs one (DATABASE_URL overridden).
USE_TMPFS=
case "${DT_DB:-auto}" in
  shared) ;;
  tmpfs)
    (cd "$HERE" && docker compose --profile test up -d --wait pg-test >&2)
    USE_TMPFS=1 ;;
  auto)
    if [ "$(docker inspect -f '{{.State.Running}}' genos-pg-test 2>/dev/null)" = true ]; then USE_TMPFS=1; fi ;;
  *) echo "dt.sh: DT_DB must be auto, tmpfs or shared (got '$DT_DB')" >&2; exit 2 ;;
esac
DB_URL=
if [ -n "$USE_TMPFS" ]; then
  DB_URL="${DT_TEST_DATABASE_URL:-postgres://postgres:postgres@pg-test:5432/origin}"
  DT_PG="${DT_PG:-genos-pg-test}"
  echo "dt.sh: test database on the tmpfs Postgres genos-pg-test (DT_DB=shared for the shared genos-pg)" >&2
fi
START="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
rc=0
RUN=
trap '[ -n "$RUN" ] && kill -TERM "$RUN" 2>/dev/null' INT TERM
docker run --rm --network "${DT_NETWORK:-docker_default}" -v "$WT":/app -w /app \
  --env-file "$HERE/test.env" ${DB_URL:+-e DATABASE_URL="$DB_URL"} \
  -e DJANGO_SETTINGS_MODULE=apis.settings_test -e DJANGO_TEST_DB_NAME="test_origin_$SUF" \
  -e PYTHONDONTWRITEBYTECODE=1 "${DT_IMAGE:-docker-api:latest}" sh -c "$*" &
RUN=$!
wait "$RUN" || rc=$?
if [ "$rc" -ge 128 ] && kill -0 "$RUN" 2>/dev/null; then wait "$RUN" || rc=$?; fi   # woken by the trap
trap - INT TERM
PG="${DT_PG:-genos-pg}"
if ! PGLOG="$(docker logs --since "$START" "$PG" 2>&1)"; then
  echo "dt.sh: could not read the log of container '$PG' (set DT_PG): a Postgres crash would not have been noticed." >&2
fi
if CRASH="$(printf '%s\n' "$PGLOG" | grep -m1 -E 'terminating any other active server processes|starting PostgreSQL|shutdown request')" && [ -n "$CRASH" ]; then
  {
    echo "dt.sh: POSTGRES CRASHED, RESTARTED OR WAS STOPPED during this run (container $PG, log: ${CRASH%% UTC*} UTC)."
    echo "dt.sh: results after that point are invalid. See: docker logs --since $START $PG | grep -E -B5 -A12 'terminating any other|starting PostgreSQL|shutdown request'"
  } >&2
  [ "$rc" -ne 0 ] || rc=3
fi
exit "$rc"
