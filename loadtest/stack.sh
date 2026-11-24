#!/bin/sh
# Scratch API for load tests (MIP-632). NEVER production: everything here is local.
#
#   loadtest/stack.sh up      start the scratch API (http://127.0.0.1:18890) with its own Postgres
#   loadtest/stack.sh seed    create the users/team/project/tasks/channel + out/seed.json
#   loadtest/stack.sh down    remove the API and its Postgres, drop its index and Redis database
#   loadtest/stack.sh logs [n]
#
# What it starts, and why it differs from `docker compose up`:
# * gunicorn with the production server settings (gthread, WEB_CONCURRENCY workers, GUNICORN_THREADS threads).
#   The dev stack's `runserver` is not what production runs, so its numbers mean little.
# * the credential-free environment of docker/test.env: it has no AI key, so a scenario cannot spend
#   AI credits even by mistake.
# * its OWN Postgres container `genos-loadtest-pg` (data in RAM, durability off), its own Redis database
#   (7, so the sign-in throttle counters are not shared with the dev stack) and its own OpenSearch index
#   (loadtest_chunks): the dev stack's data is never touched or polluted.
# * the API container shares the Postgres container's network namespace, so the database host is
#   127.0.0.1: settings.py refuses a plaintext database connection to any other host when DEBUG is off.
#   The Postgres container is on the compose network (reaches redis + opensearch by name) and publishes
#   the API port on 127.0.0.1 only, which also makes the API unreachable from other machines.
# * ACCESS_TOKEN_LIFETIME_MINUTES=480, so one seeded token lasts a whole run (the only deviation from
#   production settings that changes behaviour; sign-in itself is still tested for real).
# * DEBUG: the dev OpenSearch is plain http without a login, which settings.py refuses once DEBUG is off,
#   so the default runs with DJANGO_DEBUG=true (Django then keeps every query in memory: a small overhead,
#   measured in genos-docs operations/LOAD_TESTING.md). LOADTEST_PROD_MODE=1 runs with DEBUG off and placeholder
#   OpenSearch TLS settings that pass the boot check: every endpoint except search then behaves as in
#   production (search fails fast: run the scenarios with LOADTEST_SEARCH_WEIGHT=0).
#
# Needs: docker, the api image (`docker compose build api` in docker/, tag docker-api:latest; an older image
# installs the lockfile at each start, as the dev stack does, which is slower), and the dev stack's redis
# and opensearch (this starts them if they are not running). Env: API_SRC (api checkout, default
# ../../genos-api), WEB_CONCURRENCY (default 1, like production), GUNICORN_THREADS (default 8),
# LOADTEST_PORT (18890), LOADTEST_PROD_MODE.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DOCKER_DIR="$HERE/../docker"
API_SRC="${API_SRC:-$HERE/../../genos-api}"
PORT="${LOADTEST_PORT:-18890}"
NAME="${LOADTEST_CONTAINER:-genos-loadtest-api}"
PG_NAME="${LOADTEST_PG_CONTAINER:-genos-loadtest-pg}"
NET="${DT_NETWORK:-docker_default}"
IMAGE="${DT_IMAGE:-docker-api:latest}"
OUT="${LOADTEST_OUT:-$HERE/out}"
SYNC="$DOCKER_DIR/dev-sync-deps.sh"

[ -f "$DOCKER_DIR/test.env" ] || "$DOCKER_DIR/make-test-env.sh"

if [ -n "${LOADTEST_PROD_MODE:-}" ]; then
  MODE_ENV="-e DJANGO_DEBUG=false -e OPENSEARCH_USE_SSL=true -e OPENSEARCH_USERNAME=loadtest -e OPENSEARCH_PASSWORD=loadtest"
else
  MODE_ENV="-e DJANGO_DEBUG=true"
fi

# Every api container gets the same environment (word-split on purpose; no value has a space).
ENVARGS="--env-file $DOCKER_DIR/test.env \
  -e DJANGO_SETTINGS_MODULE=apis.settings $MODE_ENV \
  -e DJANGO_SECRET_KEY=loadtest-scratch-secret-key-not-for-production \
  -e JWT_SECRET_KEY=loadtest-scratch-jwt-key-not-for-production \
  -e ALLOWED_HOSTS=localhost,127.0.0.1,$PG_NAME \
  -e DATABASE_URL=postgres://postgres:postgres@127.0.0.1:5432/loadtest \
  -e REDIS_URL=redis://redis:6379/7 \
  -e OPENSEARCH_HOST=opensearch -e OPENSEARCH_INDEX=loadtest_chunks \
  -e CORS_ALLOWED_ORIGINS=http://loadtest.invalid -e ACCESS_TOKEN_LIFETIME_MINUTES=480 \
  -e SOCKETS_INTERNAL_URL= -e SOCKETS_INTERNAL_SECRET= -e PYTHONDONTWRITEBYTECODE=1"

case "${1:-}" in
  up)
    (cd "$DOCKER_DIR" && docker compose up -d --wait redis opensearch >&2)
    docker rm -f "$NAME" "$PG_NAME" >/dev/null 2>&1 || true
    docker run -d --name "$PG_NAME" --network "$NET" -p "127.0.0.1:$PORT:$PORT" \
      --tmpfs /var/lib/postgresql/data:size=2g -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=loadtest \
      postgres:15-trixie postgres -c listen_addresses=127.0.0.1 -c fsync=off \
      -c synchronous_commit=off -c full_page_writes=off -c max_connections=200 >/dev/null
    i=0
    until docker exec "$PG_NAME" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do
      i=$((i + 1)); [ "$i" -lt 30 ] || { echo "stack.sh: postgres did not come up" >&2; exit 1; }
      sleep 1
    done
    # shellcheck disable=SC2086
    docker run -d --name "$NAME" --network "container:$PG_NAME" -v "$API_SRC":/app \
      -v "$SYNC":/usr/local/bin/dev-sync-deps.sh:ro -w /app $ENVARGS -e PORT="$PORT" \
      -e WEB_CONCURRENCY="${WEB_CONCURRENCY:-1}" -e GUNICORN_THREADS="${GUNICORN_THREADS:-8}" \
      "$IMAGE" sh -c "\
        /usr/local/bin/dev-sync-deps.sh && python manage.py migrate --noinput && \
        (python manage.py opensearch_setup || true) && \
        exec gunicorn apis.wsgi:application --bind 0.0.0.0:$PORT --workers \$WEB_CONCURRENCY \
        --worker-class gthread --threads \$GUNICORN_THREADS --worker-tmp-dir /dev/shm --timeout 60 \
        --graceful-timeout 30 --keep-alive 0 --preload --max-requests 1000 --max-requests-jitter 100" >/dev/null
    echo "waiting for http://127.0.0.1:$PORT/api/v2/health/ ..." >&2
    i=0
    until curl -fsS "http://127.0.0.1:$PORT/api/v2/health/" >/dev/null 2>&1; do
      i=$((i + 1)); [ "$i" -lt 240 ] || { docker logs --tail 40 "$NAME" >&2; echo "stack.sh: api did not come up" >&2; exit 1; }
      sleep 2
    done
    echo "up: http://127.0.0.1:$PORT (containers $NAME + $PG_NAME; from containers on $NET: http://$PG_NAME:$PORT)"
    ;;
  seed)
    mkdir -p "$OUT"
    # shellcheck disable=SC2086
    docker run --rm --network "container:$PG_NAME" -v "$API_SRC":/app -v "$SYNC":/usr/local/bin/dev-sync-deps.sh:ro \
      -v "$HERE":/loadtest:ro -v "$OUT":/out -w /app $ENVARGS -e DJANGO_DEBUG=true -e OPENSEARCH_USE_SSL=false -e OPENSEARCH_USERNAME= -e OPENSEARCH_PASSWORD= -e LOADTEST_SEED_OUT=/out/seed.json "$IMAGE" \
      sh -c "/usr/local/bin/dev-sync-deps.sh >&2 && python manage.py shell -c \"exec(open('/loadtest/seed.py').read())\""
    ;;
  down)
    docker rm -f "$NAME" "$PG_NAME" >/dev/null 2>&1 || true
    docker exec genos-opensearch curl -s -X DELETE "localhost:9200/loadtest_chunks" >/dev/null 2>&1 || true
    docker exec genos-redis redis-cli -n 7 flushdb >/dev/null 2>&1 || true
    echo "down"
    ;;
  logs) docker logs --tail "${2:-100}" "$NAME" ;;
  *) sed -n '2,/^set -e/{/^set -e/!p;}' "$0"; exit 2 ;;
esac
