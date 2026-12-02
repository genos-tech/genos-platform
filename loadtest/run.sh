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
# Shape: LOADTEST_SHAPE=Spike (LOADTEST_BASE, _SPIKE_USERS, _SPIKE_AT, _SPIKE_RAMP, _SPIKE_HOLD, _SPIKE_AFTER)
# or Soak (LOADTEST_SOAK_USERS, _SOAK_RAMP, with a long duration, e.g. 4h); then <users>/<rate> are ignored.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 4 ] || { sed -n '2,/^set -e/{/^set -e/!p;}' "$0"; exit 2; }
NAME="$1"; USERS="$2"; RATE="$3"; TIME="$4"
NET="${DT_NETWORK:-docker_default}"
HOST="${LOADTEST_HOST:-http://genos-loadtest-pg:${LOADTEST_PORT:-18890}}"
[ -f "$HERE/out/seed.json" ] || { echo "run.sh: no out/seed.json, run stack.sh seed first" >&2; exit 1; }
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
# shellcheck disable=SC2086
docker run --rm --network "$NET" -v "$HERE":/loadtest -e LOADTEST_SEARCH_WEIGHT="${LOADTEST_SEARCH_WEIGHT:-2}" \
  -e LOADTEST_ROUTE -e LOADTEST_OPEN_EVERY_S -e LOADTEST_RENEW_EVERY_S -e LOADTEST_BASE -e LOADTEST_SPIKE_USERS \
  -e LOADTEST_SPIKE_AT -e LOADTEST_SPIKE_RAMP -e LOADTEST_SPIKE_HOLD -e LOADTEST_SPIKE_AFTER \
  -e LOADTEST_SOAK_USERS -e LOADTEST_SOAK_RAMP -e LOADTEST_SOCKETS_URL -e LOADTEST_SOCKET_SEND_EVERY_S -e LOADTEST_WS_SINCE_S \
  genos-loadtest-locust:2.47.0-ws1 -f "$FILES" --headless --host "$HOST" \
  -u "$USERS" -r "$RATE" -t "$TIME" --csv "/loadtest/out/$NAME" --csv-full-history --html "/loadtest/out/$NAME.html" \
  --only-summary ${LOADTEST_CLASSES:-Member SignIn}
