#!/bin/sh
# Run the Locust scenarios headless against the local scratch stack (MIP-632). Never production.
#
#   loadtest/run.sh <name> <users> <spawn-rate/s> <duration>      e.g.  loadtest/run.sh baseline 20 5 3m
#
# Writes out/<name>_stats.csv (p50/p95/p99 per endpoint), out/<name>_failures.csv, out/<name>.html.
# Start the stack first: `loadtest/stack.sh up && loadtest/stack.sh seed`.
# Env: LOADTEST_HOST (default http://genos-loadtest-pg:18890, the scratch API as seen from the compose
# network), LOADTEST_SEARCH_WEIGHT (0 turns search off, needed with LOADTEST_PROD_MODE=1).
# locustfile.py refuses any host that is not a local scratch one.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 4 ] || { sed -n '2,/^set -e/{/^set -e/!p;}' "$0"; exit 2; }
NAME="$1"; USERS="$2"; RATE="$3"; TIME="$4"
NET="${DT_NETWORK:-docker_default}"
HOST="${LOADTEST_HOST:-http://genos-loadtest-pg:${LOADTEST_PORT:-18890}}"
[ -f "$HERE/out/seed.json" ] || { echo "run.sh: no out/seed.json, run stack.sh seed first" >&2; exit 1; }
docker image inspect genos-loadtest-locust:2.47.0 >/dev/null 2>&1 \
  || docker build -q -t genos-loadtest-locust:2.47.0 "$HERE" >&2
docker run --rm --network "$NET" -v "$HERE":/loadtest -e LOADTEST_SEARCH_WEIGHT="${LOADTEST_SEARCH_WEIGHT:-2}" \
  genos-loadtest-locust:2.47.0 -f /loadtest/locustfile.py --headless --host "$HOST" \
  -u "$USERS" -r "$RATE" -t "$TIME" --csv "/loadtest/out/$NAME" --html "/loadtest/out/$NAME.html" \
  --only-summary
