#!/bin/sh
# Run the Locust scenarios headless against the local scratch stack (MIP-632). Never production.
#
#   loadtest/run.sh <name> <users> <spawn-rate/s> <duration>      e.g.  loadtest/run.sh baseline 20 5 3m
#
# Writes out/<name>_stats.csv (p50/p95/p99 per endpoint), out/<name>_stats_history.csv (one row per 2 s: users,
# req/s, percentiles: where throughput stops growing), out/<name>_failures.csv, out/<name>.html.
# Start the stack first: `loadtest/stack.sh up && loadtest/stack.sh seed`.
# Env: LOADTEST_HOST (default http://genos-loadtest-pg:18890, the scratch API as seen from the compose
# network), LOADTEST_SEARCH_WEIGHT (0 turns search off, needed with LOADTEST_PROD_MODE=1).
# locustfile.py refuses any host that is not a local scratch one.
#
# Which users run (MIP-2736), by class name: LOADTEST_CLASSES (default "Member SignIn", the MIP-632 mix).
#   Member       single endpoints: task list, open a task, post a message, keyword search
#   PageOpen     a person opening the app: the ~45-60 requests of a real page load, six at a time, one JOURNEY
#                row with the time until the last one returned (LOADTEST_ROUTE=tasks|chat,
#                LOADTEST_OPEN_EVERY_S=20 per user)
#   IdleTab      a tab left open: heartbeat, /changes/, runtime-config at the real periods
#   TokenRenewal what an open tab re-runs on each renewal (LOADTEST_RENEW_EVERY_S=60 here; 1800 in life)
#   SignIn       real sign-ins, paced under the throttle
#   RealBoot     a page load as the web app sends it today (bootstrap first): realboot.py has its knobs
# Shape: LOADTEST_SHAPE=Spike (LOADTEST_BASE, _SPIKE_USERS, _SPIKE_AT, _SPIKE_RAMP, _SPIKE_HOLD, _SPIKE_AFTER)
# or Soak (LOADTEST_SOAK_USERS, _SOAK_RAMP, with a long duration, e.g. 4h); then <users>/<rate> are ignored.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 4 ] || { sed -n '2,/^set -e/{/^set -e/!p;}' "$0"; exit 2; }
NAME="$1"; USERS="$2"; RATE="$3"; TIME="$4"
NET="${DT_NETWORK:-docker_default}"
HOST="${LOADTEST_HOST:-http://${LOADTEST_PG_CONTAINER:-genos-loadtest-pg}:${LOADTEST_PORT:-18890}}"
OUT="${LOADTEST_OUT:-$HERE/out}"  # where seed.json is read and results are written (stack.sh seed writes there too)
[ -f "$OUT/seed.json" ] || { echo "run.sh: no out/seed.json, run stack.sh seed first" >&2; exit 1; }
# MIP-2945: refuse to start when a seeded token expires before the planned end of the run (the 12 h soak of
# 2026-12-05 turned into a 401 test after 8 h). Needs the planned duration in seconds: 90s, 30m, 12h, 1h30m.
SECS=$(printf '%s' "$TIME" | awk '{ s=0; t=$0; while (match(t, /^[0-9]+[hms]/)) { n=substr(t,1,RLENGTH-1)+0; u=substr(t,RLENGTH,1); s+= n*(u=="h"?3600:(u=="m"?60:1)); t=substr(t,RLENGTH+1) } print s }')
if [ "${LOADTEST_SKIP_TOKEN_CHECK:-}" != 1 ] && [ "${SECS:-0}" -gt 0 ]; then
  python3 -I "$HERE/check_tokens.py" "$OUT/seed.json" "$SECS" || exit 1
fi
docker image inspect genos-loadtest-locust:2.47.0-ws1 >/dev/null 2>&1 \
  || docker build -q -t genos-loadtest-locust:2.47.0-ws1 "$HERE" >&2
FILES=/loadtest/locustfile.py
if [ -n "${LOADTEST_SHAPE:-}" ]; then
  case "$LOADTEST_SHAPE" in
    Spike) FILES="/loadtest/locustfile.py,/loadtest/shape_spike.py" ;;
    Soak) FILES="/loadtest/locustfile.py,/loadtest/shape_soak.py" ;;
    *) echo "run.sh: LOADTEST_SHAPE must be Spike or Soak" >&2; exit 2 ;;
  esac
fi
# Every LOADTEST_* variable reaches the Locust container (the user classes read their own knobs).
ENVS=$(env | sed -n 's/^\(LOADTEST_[A-Z0-9_]*\)=.*/-e \1/p' | tr '\n' ' ')
# LOADTEST_GEN_CPUSET pins the load generator to its own cores (MIP-636); LOADTEST_GEN_PROCESSES > 1 runs Locust
# with that many worker processes (one core each), for thousands of websocket users. Fan-out timing
# ("send -> a listener") only counts listeners in the sender's process, so keep it at 1 for that.
PIN=""; [ -z "${LOADTEST_GEN_CPUSET:-}" ] || PIN="--cpuset-cpus $LOADTEST_GEN_CPUSET"
# LOADTEST_RESET_STATS=1: Locust drops what it measured while spawning (connect bursts) and reports steady state.
RESET=""; [ -z "${LOADTEST_RESET_STATS:-}" ] || RESET="--reset-stats"
PROCS=""; [ "${LOADTEST_GEN_PROCESSES:-1}" = "1" ] || PROCS="--processes $LOADTEST_GEN_PROCESSES"
# shellcheck disable=SC2086
docker run --rm --network "$NET" $PIN ${LOADTEST_GEN_NAME:+--name $LOADTEST_GEN_NAME} -v "$HERE":/loadtest -v "$OUT":/out -e LOADTEST_SEED=/out/seed.json -e LOADTEST_SEARCH_WEIGHT="${LOADTEST_SEARCH_WEIGHT:-2}" \
  -e LOADTEST_SOCKETS_URL="${LOADTEST_SOCKETS_URL:-http://${LOADTEST_PG_CONTAINER:-genos-loadtest-pg}:${LOADTEST_SOCKETS_PORT:-18889}}" \
  $ENVS genos-loadtest-locust:2.47.0-ws1 -f "$FILES" --headless --host "$HOST" $PROCS $RESET \
  -u "$USERS" -r "$RATE" -t "$TIME" --csv "/out/$NAME" --csv-full-history --html "/out/$NAME.html" \
  --only-summary ${LOADTEST_CLASSES:-Member SignIn}
