#!/bin/sh
# Compare gunicorn layouts (workers x threads) on the production-sized scratch stack (MIP-2732). Local only.
#
#   loadtest/layouts.sh <label> <workers> <threads> [delay_ms] [max_requests] [users] [rate] [duration]
#
# Brings the stack up with that layout (stack.sh down/up/seed), optionally adds a one-way loopback delay, runs
# the PageOpen ramp, and samples the API container while it runs. Writes out/<label>_* :
#   <label>_stats*.csv   Locust (run.sh),  <label>_docker.log  CPU % and memory every 5 s,
#   <label>_rss.log      resident memory of each gunicorn process every 5 s (kB), <label>_recycles.txt  worker boots.
# Env as for stack.sh (API_SRC, SOCKETS_SRC, COLLAB_SRC, LOADTEST_API_CPUS ...). Defaults here: production mode,
# realtime on, the MIP-633 seed. Run ONE layout at a time: two heavy runs together crashed the host before.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
LABEL="${1:?label}"; WORKERS="${2:?workers}"; THREADS="${3:?threads}"
DELAY="${4:-0}"; MAXREQ="${5:-300}"; USERS="${6:-80}"; RATE="${7:-0.4}"; TIME="${8:-270s}"
export LOADTEST_REALTIME="${LOADTEST_REALTIME:-1}" LOADTEST_PROD_MODE="${LOADTEST_PROD_MODE:-1}"
export LOADTEST_SEARCH_WEIGHT=0 LOADTEST_CLASSES="${LOADTEST_CLASSES:-PageOpen}" LOADTEST_OPEN_EVERY_S="${LOADTEST_OPEN_EVERY_S:-20}"
export LOADTEST_USERS="${LOADTEST_USERS:-100}" LOADTEST_TASKS="${LOADTEST_TASKS:-3000}" LOADTEST_CHANNELS="${LOADTEST_CHANNELS:-60}"
export LOADTEST_CHANNEL_MEMBERS="${LOADTEST_CHANNEL_MEMBERS:-20}" LOADTEST_MESSAGES="${LOADTEST_MESSAGES:-100}"
export WEB_CONCURRENCY="$WORKERS" GUNICORN_THREADS="$THREADS" GUNICORN_MAX_REQUESTS="$MAXREQ"
NAME="${LOADTEST_CONTAINER:-genos-loadtest-api}"
OUT="${LOADTEST_OUT:-$HERE/out}"

"$HERE/stack.sh" down >/dev/null
"$HERE/stack.sh" up >/dev/null
"$HERE/stack.sh" seed >/dev/null 2>&1
[ "$DELAY" = "0" ] || "$HERE/stack.sh" delay "$DELAY"
# warm the code paths once, so the first import cost is not in the ramp
LOADTEST_CLASSES=PageOpen "$HERE/run.sh" "${LABEL}_warm" 2 2 10s >/dev/null 2>&1 || true

rss() { # one line per gunicorn process: epoch pid rss_kB
  docker exec "$NAME" sh -c 'for p in /proc/[0-9]*; do
      if grep -q gunicorn "$p/cmdline" 2>/dev/null; then
        printf "%s %s %s\n" "$(date +%s)" "${p#/proc/}" "$(awk "/VmRSS/{print \$2}" "$p/status")"
      fi
    done' 2>/dev/null
}
: > "$OUT/${LABEL}_docker.log"; : > "$OUT/${LABEL}_rss.log"
(
  while [ ! -f "$OUT/${LABEL}.done" ]; do
    printf "%s " "$(date +%s)" >> "$OUT/${LABEL}_docker.log"
    docker stats --no-stream --format '{{.CPUPerc}} {{.MemUsage}}' "$NAME" >> "$OUT/${LABEL}_docker.log" 2>/dev/null || echo >> "$OUT/${LABEL}_docker.log"
    rss >> "$OUT/${LABEL}_rss.log"
    sleep 3
  done
) &
SAMPLER=$!
rm -f "$OUT/${LABEL}.done"
"$HERE/run.sh" "$LABEL" "$USERS" "$RATE" "$TIME" >/dev/null 2>&1 || echo "layouts.sh: run.sh exited non-zero" >&2
touch "$OUT/${LABEL}.done"
wait "$SAMPLER" 2>/dev/null || true
rm -f "$OUT/${LABEL}.done"
docker logs "$NAME" 2>&1 | grep -c 'Booting worker' > "$OUT/${LABEL}_recycles.txt" || true
docker logs "$NAME" 2>&1 | grep -E 'Booting worker|Autorestarting|Worker exiting|WORKER TIMEOUT|CRITICAL' | tail -60 > "$OUT/${LABEL}_workerlog.txt" || true
echo "layouts.sh: $LABEL done (workers=$WORKERS threads=$THREADS delay=${DELAY}ms max_requests=$MAXREQ users=$USERS)"
