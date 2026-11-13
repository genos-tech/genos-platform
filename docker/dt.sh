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
# * Needs the dev stack's pg/redis/opensearch up:  docker compose up -d pg redis opensearch
#   and the api image built once (`docker compose build api`).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 3 ] || { sed -n 2,12p "$0"; exit 2; }
WT="$1"; SUF="$2"; shift 2
[ -f "$HERE/test.env" ] || "$HERE/make-test-env.sh"
exec docker run --rm --network "${DT_NETWORK:-docker_default}" -v "$WT":/app -w /app \
  --env-file "$HERE/test.env" \
  -e DJANGO_SETTINGS_MODULE=apis.settings_test -e DJANGO_TEST_DB_NAME="test_origin_$SUF" \
  -e PYTHONDONTWRITEBYTECODE=1 "${DT_IMAGE:-docker-api:latest}" sh -c "$*"
