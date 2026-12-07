#!/bin/sh
# Scratch API for load tests (MIP-632). NEVER production: everything here is local.
#
#   loadtest/stack.sh up      start the scratch API (http://127.0.0.1:18890) with its own Postgres
#   loadtest/stack.sh seed    create the users/team/project/tasks/channel + out/seed.json
#                             (LOADTEST_USERS=50 LOADTEST_TASKS=300 LOADTEST_CHANNELS=1 LOADTEST_CHANNEL_MEMBERS=10
#                             LOADTEST_MESSAGES=0: a production-like set is 100 / 3000 / 20 / 10 / 200)
#   loadtest/stack.sh down    remove the API and its Postgres, drop its index and Redis database
#   loadtest/stack.sh logs [n] [container]
#   loadtest/stack.sh delay <ms>   add <ms> of ONE-WAY delay on the stack's loopback (DB round trip = 2 x ms): production's
#                             database is another service, about 16 ms a query (MIP-904), against about 0.5 ms here.
#                             Apply it AFTER `seed` (the seed makes thousands of queries). `delay 0` removes it.
#   loadtest/stack.sh stats   CPU / memory of the stack's containers (a snapshot)
#
# What it starts, and why it differs from `docker compose up`:
# * gunicorn with the production server settings (gthread, WEB_CONCURRENCY workers, GUNICORN_THREADS threads,
#   and the app's own hooks, `apis/gunicorn_conf.py`, as the Dockerfile loads them).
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
# * ACCESS_TOKEN_LIFETIME_MINUTES=480 (LOADTEST_TOKEN_MINUTES: use 1800 for a soak of 12 h, MIP-2945), so one seeded token lasts a whole run (the only deviation from
#   production settings that changes behaviour; sign-in itself is still tested for real).
# * DEBUG: the dev OpenSearch is plain http without a login, which settings.py refuses once DEBUG is off,
#   so the default runs with DJANGO_DEBUG=true (Django then keeps every query in memory: a small overhead,
#   measured in genos-docs operations/LOAD_TESTING.md). LOADTEST_PROD_MODE=1 runs with DEBUG off and placeholder
#   OpenSearch TLS settings that pass the boot check: every endpoint except search then behaves as in
#   production (search fails fast: run the scenarios with LOADTEST_SEARCH_WEIGHT=0).
#
# PRODUCTION SIZE (MIP-2736). The API container is capped at what Railway gives backend-django
# (LOADTEST_API_CPUS=1 since 2026-12-01, LOADTEST_API_MEM=1g) and recycles a worker every 300-400 requests like the
# Dockerfile (GUNICORN_MAX_REQUESTS=300, GUNICORN_MAX_REQUESTS_JITTER=100). Set LOADTEST_API_CPUS=0 or
# LOADTEST_API_MEM=0 for an uncapped container (the MIP-632 baseline was uncapped, on a 31-core host, so
# its numbers are NOT what production would do). WEB_CONCURRENCY / GUNICORN_THREADS pick the layout
# (1x8 is production; try 2x4 or 2x8).
#
# REALTIME (LOADTEST_REALTIME=1): also starts genos-sockets and genos-collab next to the API, each in
# the same network namespace (so they reach the API and Postgres on 127.0.0.1, as the API reaches them),
# capped like production (0.5 vCPU, 500 MB), with the API's pushes to them switched on and their
# per-user / per-IP connection limits lifted (a load generator is one IP). Ports: sockets
# LOADTEST_SOCKETS_PORT (18889), collab LOADTEST_COLLAB_PORT (18891). Needs the docker-sockets image
# (`docker compose build sockets`) and node:22-slim.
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
SOCKETS_PORT="${LOADTEST_SOCKETS_PORT:-18889}"
COLLAB_PORT="${LOADTEST_COLLAB_PORT:-18891}"
SOCKETS_NAME="${LOADTEST_SOCKETS_CONTAINER:-genos-loadtest-sockets}"
COLLAB_NAME="${LOADTEST_COLLAB_CONTAINER:-genos-loadtest-collab}"
SOCKETS_IMAGE="${LOADTEST_SOCKETS_IMAGE:-docker-sockets:latest}"
SOCKETS_SRC="${SOCKETS_SRC:-$HERE/../../genos-sockets}"
COLLAB_SRC="${COLLAB_SRC:-$HERE/../../genos-collab}"
SOCKETS_SECRET="loadtest-sockets-internal-secret-not-for-production"
COLLAB_SECRET="loadtest-collab-internal-secret-not-for-production"
JWT_KEY="loadtest-scratch-jwt-key-not-for-production"
NAME="${LOADTEST_CONTAINER:-genos-loadtest-api}"
PG_NAME="${LOADTEST_PG_CONTAINER:-genos-loadtest-pg}"
NET="${DT_NETWORK:-docker_default}"
IMAGE="${DT_IMAGE:-docker-api:latest}"
OUT="${LOADTEST_OUT:-$HERE/out}"
SYNC="$DOCKER_DIR/dev-sync-deps.sh"

[ -f "$DOCKER_DIR/test.env" ] || "$DOCKER_DIR/make-test-env.sh"

# `docker run` limits for a container: "--cpus N --memory M", or nothing when 0 (uncapped).
limits() { # cpus mem
  l=""
  [ "$1" = "0" ] || l="$l --cpus $1"
  [ "$2" = "0" ] || l="$l --memory $2 --memory-swap $2"
  echo "$l"
}
# Optional core pinning (MIP-636): "--cpuset-cpus LIST" when the variable is set, so the services under test and the
# load generator do not share cores with each other or with other work on the host.
cpuset() { [ -z "$1" ] || echo "--cpuset-cpus $1"; }
API_LIMITS="$(limits "${LOADTEST_API_CPUS:-1}" "${LOADTEST_API_MEM:-1g}") $(cpuset "${LOADTEST_API_CPUSET:-}")"
RT_LIMITS="$(limits "${LOADTEST_RT_CPUS:-0.5}" "${LOADTEST_RT_MEM:-500m}")"
SOCKETS_LIMITS="$RT_LIMITS $(cpuset "${LOADTEST_SOCKETS_CPUSET:-}")"
COLLAB_LIMITS="$RT_LIMITS $(cpuset "${LOADTEST_COLLAB_CPUSET:-}")"
PG_LIMITS="$(cpuset "${LOADTEST_PG_CPUSET:-}")"
if [ -n "${LOADTEST_REALTIME:-}" ]; then
  RT_ENV="-e SOCKETS_INTERNAL_URL=http://127.0.0.1:$SOCKETS_PORT -e SOCKETS_INTERNAL_SECRET=$SOCKETS_SECRET \
    -e COLLAB_INTERNAL_URL=http://127.0.0.1:$COLLAB_PORT -e COLLAB_INTERNAL_SECRET=$COLLAB_SECRET"
  RT_PORTS="-p 127.0.0.1:$SOCKETS_PORT:$SOCKETS_PORT -p 127.0.0.1:$COLLAB_PORT:$COLLAB_PORT"
else
  RT_ENV="-e SOCKETS_INTERNAL_URL= -e SOCKETS_INTERNAL_SECRET="
  RT_PORTS=""
fi

if [ -n "${LOADTEST_PROD_MODE:-}" ]; then
  MODE_ENV="-e DJANGO_DEBUG=false -e OPENSEARCH_USE_SSL=true -e OPENSEARCH_USERNAME=loadtest -e OPENSEARCH_PASSWORD=loadtest"
else
  MODE_ENV="-e DJANGO_DEBUG=true"
fi

# Every api container gets the same environment (word-split on purpose; no value has a space).
ENVARGS="--env-file $DOCKER_DIR/test.env \
  -e DJANGO_SETTINGS_MODULE=apis.settings $MODE_ENV \
  -e DJANGO_SECRET_KEY=loadtest-scratch-secret-key-not-for-production \
  -e JWT_SECRET_KEY=$JWT_KEY \
  -e ALLOWED_HOSTS=localhost,127.0.0.1,$PG_NAME \
  -e DATABASE_URL=postgres://postgres:postgres@127.0.0.1:5432/loadtest \
  -e REDIS_URL=redis://redis:6379/7 \
  -e OPENSEARCH_HOST=opensearch -e OPENSEARCH_INDEX=loadtest_chunks \
  -e CORS_ALLOWED_ORIGINS=http://loadtest.invalid -e ACCESS_TOKEN_LIFETIME_MINUTES=${LOADTEST_TOKEN_MINUTES:-480} \
  $RT_ENV -e PYTHONDONTWRITEBYTECODE=1 ${LOADTEST_API_EXTRA_ENV:-}"

case "${1:-}" in
  up)
    # LOADTEST_SKIP_COMPOSE=1: redis and opensearch are already reachable under those names on $NET (your own).
    [ -n "${LOADTEST_SKIP_COMPOSE:-}" ] || (cd "$DOCKER_DIR" && docker compose up -d --wait redis opensearch >&2)
    docker rm -f "$NAME" "$PG_NAME" "$SOCKETS_NAME" "$COLLAB_NAME" >/dev/null 2>&1 || true
    # shellcheck disable=SC2086
    docker run -d --name "$PG_NAME" --network "$NET" $PG_LIMITS -p "127.0.0.1:$PORT:$PORT" $RT_PORTS \
      --tmpfs /var/lib/postgresql/data:size=2g -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=loadtest \
      postgres:15-trixie postgres -c listen_addresses=127.0.0.1 -c fsync=off \
      -c synchronous_commit=off -c full_page_writes=off -c max_connections=200 >/dev/null
    i=0
    until docker exec "$PG_NAME" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do
      i=$((i + 1)); [ "$i" -lt 30 ] || { echo "stack.sh: postgres did not come up" >&2; exit 1; }
      sleep 1
    done
    # shellcheck disable=SC2086
    docker run -d --name "$NAME" --network "container:$PG_NAME" $API_LIMITS --log-opt max-size="${LOADTEST_LOG_MAX_SIZE:-50m}" --log-opt max-file="${LOADTEST_LOG_MAX_FILE:-40}" -v "$API_SRC":/app \
      -v "$SYNC":/usr/local/bin/dev-sync-deps.sh:ro -w /app $ENVARGS -e PORT="$PORT" \
      -e WEB_CONCURRENCY="${WEB_CONCURRENCY:-1}" -e GUNICORN_THREADS="${GUNICORN_THREADS:-8}" \
      -e GUNICORN_MAX_REQUESTS="${GUNICORN_MAX_REQUESTS:-300}" \
      -e GUNICORN_MAX_REQUESTS_JITTER="${GUNICORN_MAX_REQUESTS_JITTER:-100}" \
      "$IMAGE" sh -c "\
        /usr/local/bin/dev-sync-deps.sh && python manage.py migrate --noinput && \
        (python manage.py opensearch_setup || true) && \
        exec gunicorn apis.wsgi:application --config python:apis.gunicorn_conf --bind 0.0.0.0:$PORT --workers \$WEB_CONCURRENCY \
        --worker-class gthread --threads \$GUNICORN_THREADS --worker-tmp-dir /dev/shm --timeout 60 \
        --graceful-timeout 30 --keep-alive 0 --preload --max-requests \$GUNICORN_MAX_REQUESTS \
        --max-requests-jitter \$GUNICORN_MAX_REQUESTS_JITTER" >/dev/null
    echo "waiting for http://127.0.0.1:$PORT/api/v2/health/ ..." >&2
    i=0
    until curl -fsS "http://127.0.0.1:$PORT/api/v2/health/" >/dev/null 2>&1; do
      i=$((i + 1)); [ "$i" -lt 240 ] || { docker logs --tail 40 "$NAME" >&2; echo "stack.sh: api did not come up" >&2; exit 1; }
      sleep 2
    done
    if [ -n "${LOADTEST_REALTIME:-}" ]; then
      # genos-sockets: the production start command (`python app.py`), the API's address on loopback,
      # connection limits lifted (0), capped like production.
      # shellcheck disable=SC2086
      docker run -d --name "$SOCKETS_NAME" --network "container:$PG_NAME" $SOCKETS_LIMITS -v "$SOCKETS_SRC":/app \
        -v "$SYNC":/usr/local/bin/dev-sync-deps.sh:ro -w /app -e PORT="$SOCKETS_PORT" \
        -e DJANGO_BASEURL="http://127.0.0.1:$PORT/api/v2" -e FLASK_SECRET_KEY=loadtest-flask-secret \
        -e CORS_ORIGINS="http://loadtest.invalid,http://$PG_NAME:$SOCKETS_PORT,http://127.0.0.1:$SOCKETS_PORT" \
        -e SOCKETS_INTERNAL_SECRET="$SOCKETS_SECRET" \
        -e SOCKETS_MAX_CONNECTIONS_PER_USER=0 -e SOCKETS_MAX_CONNECTIONS_PER_IP=0 -e PYTHONDONTWRITEBYTECODE=1 \
        "$SOCKETS_IMAGE" sh -c "/usr/local/bin/dev-sync-deps.sh && exec python app.py" >/dev/null
      # genos-collab: Postgres is the scratch one (loopback, no TLS); the JWT secret is the API's value
      # under collab's own name.
      # shellcheck disable=SC2086
      docker run -d --name "$COLLAB_NAME" --network "container:$PG_NAME" $COLLAB_LIMITS -v "$COLLAB_SRC":/src:ro \
        -w /app -e PORT="$COLLAB_PORT" -e JWT_SECRET="$JWT_KEY" -e DJANGO_BASE_URL="http://127.0.0.1:$PORT/api/v2" \
        -e COLLAB_INTERNAL_SECRET="$COLLAB_SECRET" -e PG_HOST=127.0.0.1 -e PG_SSLMODE=disable -e PG_PORT=5432 \
        -e PG_DATABASE=loadtest -e PG_USER=postgres -e PG_PASSWORD=postgres -e COLLAB_CONNECTS_PER_MINUTE=0 \
        node:22-slim sh -c "cp -r /src/. /app/ && npm install --no-audit --no-fund >&2 && exec node server.js" >/dev/null
      i=0
      until curl -fsS "http://127.0.0.1:$SOCKETS_PORT/health" >/dev/null 2>&1; do
        i=$((i + 1)); [ "$i" -lt 120 ] || { docker logs --tail 30 "$SOCKETS_NAME" >&2; echo "stack.sh: sockets did not come up" >&2; exit 1; }
        sleep 2
      done
      i=0
      until curl -s -o /dev/null "http://127.0.0.1:$COLLAB_PORT/" 2>/dev/null; do
        i=$((i + 1)); [ "$i" -lt 120 ] || { docker logs --tail 30 "$COLLAB_NAME" >&2; echo "stack.sh: collab did not come up" >&2; exit 1; }
        sleep 2
      done
      echo "realtime: sockets http://127.0.0.1:$SOCKETS_PORT, collab ws://127.0.0.1:$COLLAB_PORT (from $NET: http://$PG_NAME:$SOCKETS_PORT, ws://$PG_NAME:$COLLAB_PORT)"
    fi
    echo "up: http://127.0.0.1:$PORT (containers $NAME + $PG_NAME; from containers on $NET: http://$PG_NAME:$PORT)"
    ;;
  seed)
    mkdir -p "$OUT"
    # shellcheck disable=SC2086
    docker run --rm --network "container:$PG_NAME" -v "$API_SRC":/app -v "$SYNC":/usr/local/bin/dev-sync-deps.sh:ro \
      -v "$HERE":/loadtest:ro -v "$OUT":/out -w /app $ENVARGS -e DJANGO_DEBUG=true -e OPENSEARCH_USE_SSL=false -e OPENSEARCH_USERNAME= -e OPENSEARCH_PASSWORD= -e LOADTEST_SEED_OUT=/out/seed.json \
      -e LOADTEST_USERS="${LOADTEST_USERS:-50}" -e LOADTEST_TASKS="${LOADTEST_TASKS:-300}" \
      -e LOADTEST_CHANNELS="${LOADTEST_CHANNELS:-1}" -e LOADTEST_CHANNEL_MEMBERS="${LOADTEST_CHANNEL_MEMBERS:-10}" \
      -e LOADTEST_MESSAGES="${LOADTEST_MESSAGES:-0}" -e LOADTEST_SEED_VECTORS="${LOADTEST_SEED_VECTORS:-}" \
      -e LOADTEST_SEARCH_DOCS="${LOADTEST_SEARCH_DOCS:-0}" "$IMAGE" \
      sh -c "/usr/local/bin/dev-sync-deps.sh >&2 && python manage.py shell -c \"exec(open('/loadtest/seed.py').read())\""
    ;;
  down)
    docker rm -f "$NAME" "$PG_NAME" "$SOCKETS_NAME" "$COLLAB_NAME" >/dev/null 2>&1 || true
    docker exec "${LOADTEST_OPENSEARCH_CONTAINER:-genos-opensearch}" curl -s -X DELETE "localhost:9200/loadtest_chunks" >/dev/null 2>&1 || true
    docker exec "${LOADTEST_REDIS_CONTAINER:-genos-redis}" redis-cli -n 7 flushdb >/dev/null 2>&1 || true
    echo "down"
    ;;
  logs) docker logs --tail "${2:-100}" "${3:-$NAME}" ;;
  delay)
    # One tc rule on the loopback of the shared network namespace: the API reaches Postgres (and sockets and
    # collab reach the API) on 127.0.0.1, so every one of those hops waits. Redis and OpenSearch are other
    # containers and are not delayed. Needs NET_ADMIN, so it runs in a throwaway container.
    ms="${2:?usage: stack.sh delay <ms>}"
    if [ "$ms" = "0" ]; then
      docker run --rm --net "container:$PG_NAME" --cap-add NET_ADMIN alpine:3.20 sh -c 'apk add -q iproute2 >/dev/null && tc qdisc del dev lo root 2>/dev/null; true'
      echo "delay removed"
    else
      docker run --rm --net "container:$PG_NAME" --cap-add NET_ADMIN alpine:3.20 sh -c "apk add -q iproute2 >/dev/null && tc qdisc del dev lo root 2>/dev/null; tc qdisc add dev lo root netem delay ${ms}ms"
      echo "loopback delay ${ms} ms one way (a database query now costs about $((ms * 2)) ms more)"
    fi
    ;;
  stats) docker stats --no-stream "$NAME" "$SOCKETS_NAME" "$COLLAB_NAME" "$PG_NAME" 2>/dev/null ;;
  *) sed -n '2,/^set -e/{/^set -e/!p;}' "$0"; exit 2 ;;
esac
