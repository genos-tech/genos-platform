#!/bin/sh
# Run a command in a throwaway api container on a git worktree, with NO paid credentials (MIP-1466).
#
#   docker/dt.sh <path-to-genos-api-checkout-or-worktree> <db-suffix> '<shell command>'
#   docker/dt.sh ~/git/genos-split/genos-api mine 'python manage.py test origin.tests.test_foo --noinput'
#
# * The environment is docker/test.env (made by make-test-env.sh on first use): the compose env minus
#   every credential. `settings_test` refuses a test run that has any.
# * The api's push to genos-sockets is OFF here (SOCKETS_INTERNAL_URL/_SECRET empty, MIP-1723), as in CI: a
#   test that expects "nothing is pushed" must pass in both, and a test that forgot to mock the post must
#   not reach the live dev sockets. This is set after the env file so an older test.env cannot bring it
#   back. A test that wants the push uses `override_settings`.
# * GEMINI_MODEL is UNSET, as in CI (MIP-2490): the code's default model is what tests see. Unset inside
#   the container, after the env file (an older test.env has it), because `-e GEMINI_MODEL=` would set it
#   to an empty string. A run that wants another model exports it in its own command.
# * Each caller picks its own <db-suffix>: the test database is `test_origin_<suffix>`, so several
#   runs can share one Postgres. Never start two `manage.py test` with the same suffix.
# * If the Postgres server crashed, restarted or was stopped while the command ran (MIP-1633: a backend
#   exited with code 2 mid-suite and ~1,500 test classes then failed with "in recovery mode"), this says
#   so after the run and exits 3 when the command itself had succeeded: the results are not valid,
#   re-run. Set DT_PG to the Postgres container's name if it is not genos-pg. (SIGINT/SIGTERM sent to
#   this script are forwarded to the container, as when it was a plain `exec docker run`.)
# * On the tmpfs Postgres, the run's own databases (test_origin_<suffix> and its --parallel copies) are
#   dropped afterwards, so a killed or failed run leaves nothing in RAM (MIP-2649). Not with --keepdb.
#   If that Postgres ran out of disk during the run, this says so: the errors may not be your code's.
# * Where the test database lives (MIP-1639; README, "Keep the test database off the SSD"). DT_DB:
#     auto (default)  use the tmpfs Postgres `genos-pg-test` (data in RAM, durability off, writes nothing to the
#                     SSD) if it is running and healthy, otherwise the shared genos-pg exactly as before
#     tmpfs           use genos-pg-test, starting it first (`docker compose --profile test up -d --wait pg-test`)
#     shared          always the shared genos-pg
# * An image built from another lockfile than the worktree's fails in ways that hide the cause (MIP-2431:
#   `No module named 'PIL'` then "setup_test_environment() was already called"), so the container says so
#   first: it compares the lock with the image's /opt/dev-deps.sha256 (python-dev.Dockerfile writes it, as
#   dev-sync-deps.sh reads it). A warning only: the command still runs.
# * On a Docker Engine that runs directly on Linux (not Docker Desktop, not rootless) the container runs as
#   the caller's uid: there, what a container writes into the worktree would belong to root, and a root-owned
#   folder (.ruff_cache, a media folder) cannot be removed without root. DT_AS_ROOT=1 runs it as root
#   anyway, for a command that has to (`pip install`, `apt-get`). Docker Desktop maps file owners itself.
# * Needs the dev stack's redis/opensearch up and the api image built once (`docker compose build api`);
#   and pg (`docker compose up -d pg redis opensearch`) unless the tmpfs Postgres is used.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 3 ] || { sed -n '2,/^set -e/{/^set -e/!p;}' "$0"; exit 2; }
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
    if [ "$(docker inspect -f '{{.State.Health.Status}}' genos-pg-test 2>/dev/null)" = healthy ]; then USE_TMPFS=1; fi ;;
  *) echo "dt.sh: DT_DB must be auto, tmpfs or shared (got '$DT_DB')" >&2; exit 2 ;;
esac
DB_URL=
if [ -n "$USE_TMPFS" ]; then
  DB_URL="postgres://postgres:postgres@pg-test:5432/origin"
  DT_PG="${DT_PG:-genos-pg-test}"
  echo "dt.sh: test database on the tmpfs Postgres genos-pg-test (DT_DB=shared for the shared genos-pg)" >&2
fi
IMAGE="${DT_IMAGE:-docker-api:latest}"
# Runs in the container, before the command (see the note on lockfiles above).
DEPS_CHECK='if [ -f Pipfile.lock ] && [ "$(cat Pipfile.lock requirements-dev.txt 2>/dev/null | sha256sum | cut -d" " -f1)" != "$(cat /opt/dev-deps.sha256 2>/dev/null)" ]; then
  echo "dt.sh: WARNING: image $DT_IMAGE_NAME was not built from this Pipfile.lock / requirements-dev.txt: imports may fail." >&2
  echo "dt.sh: rebuild it (cd genos-platform/docker && docker compose build api), or set DT_IMAGE to a current one." >&2
fi'
# Run as the caller on a native engine (see the note above). Unquoted below on purpose: several words or none.
AS_CALLER=
if [ -z "${DT_AS_ROOT:-}" ] && [ "$(uname -s)" = Linux ]; then
  ENGINE="$(docker info --format '{{.OperatingSystem}} {{.SecurityOptions}}' 2>/dev/null || true)"
  case "$ENGINE" in
    ''|*'Docker Desktop'*|*name=rootless*|*name=userns*) ;;
    # That uid has no line in the image's /etc/passwd: USER and LOGNAME name it for getpass.getuser().
    *) AS_CALLER="--user $(id -u):$(id -g) -e HOME=/tmp -e USER=dt -e LOGNAME=dt" ;;
  esac
fi
START="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
rc=0
RUN=
trap '[ -n "$RUN" ] && kill -TERM "$RUN" 2>/dev/null' INT TERM
docker run --rm $AS_CALLER --network "${DT_NETWORK:-docker_default}" -v "$WT":/app -w /app \
  --env-file "$HERE/test.env" ${DB_URL:+-e DATABASE_URL="$DB_URL"} \
  -e SOCKETS_INTERNAL_URL= -e SOCKETS_INTERNAL_SECRET= \
  -e DJANGO_SETTINGS_MODULE=apis.settings_test -e DJANGO_TEST_DB_NAME="test_origin_$SUF" \
  -e PYTHONDONTWRITEBYTECODE=1 -e DT_IMAGE_NAME="$IMAGE" "$IMAGE" sh -c "unset GEMINI_MODEL
$DEPS_CHECK
$*" &
RUN=$!
wait "$RUN" || rc=$?
if [ "$rc" -ge 128 ] && kill -0 "$RUN" 2>/dev/null; then wait "$RUN" || rc=$?; fi   # woken by the trap
trap - INT TERM
PG="${DT_PG:-genos-pg}"
# Drop what this run left in RAM. Its own suffix only, and never FORCE: a database still in use (a
# second run with the same suffix, which is not allowed) is left alone.
if [ -n "$USE_TMPFS" ]; then
  case "$* $SUF" in
    *--keepdb*) ;;
    *)
      case "$SUF" in
        *[!A-Za-z0-9_-]*) # not safe inside the pattern below
          echo "dt.sh: leftover databases NOT dropped: the suffix '$SUF' has a character outside A-Za-z0-9_-" >&2 ;;
        *)
          for db in $(docker exec "$PG" psql -U postgres -Atc \
            "select datname from pg_database where datname ~ '^test_origin_${SUF}(_[0-9]+)?\$'" 2>/dev/null); do
            docker exec "$PG" dropdb -U postgres --if-exists "$db" >/dev/null 2>&1 ||
              echo "dt.sh: could not drop the leftover database $db (still in use?)" >&2
          done
          ;;
      esac
      ;;
  esac
fi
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
if printf '%s\n' "$PGLOG" | grep -q 'No space left on device'; then
  {
    echo "dt.sh: THE DATABASE RAN OUT OF DISK SPACE during this run (container $PG): errors such as DiskFull are"
    echo "dt.sh: not your code's. Re-run when fewer suites run. See: docker exec $PG df -h /var/lib/postgresql"
  } >&2
fi
exit "$rc"
