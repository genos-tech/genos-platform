#!/bin/sh
# Reconnect cost and reconnect storms on the production-sized scratch stack (MIP-2734). Local only.
#
#   loadtest/storm.sh <tag>
#
# Brings the stack up with sockets + collab (`LOADTEST_REALTIME=1`), seeds it (100 users, 100 chats of 20 members:
# about 20 chats a person), adds a 16 ms database round trip, then runs the `WebSocketUser` class with a `since`
# (a RECONNECT, nothing missed) for: one tab, and 50 / 100 / 200 tabs arriving within about 5 s. For each it
# writes, under /tmp/storm_<tag>/, the API's `perf.request` lines (what the reconnects cost the API), the API
# container's CPU samples and the sockets log; Locust's tables (connect time and failures per namespace) are in
# out/<tag>_<run>_stats.csv. Compare two code versions by running it twice with different API_SRC / SOCKETS_SRC.
# Env as for stack.sh (API_SRC, SOCKETS_SRC, COLLAB_SRC). One run at a time: two heavy runs crashed the host.
set -e
TAG="${1:?usage: storm.sh <tag>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
export LOADTEST_REALTIME=1 LOADTEST_PROD_MODE=1 LOADTEST_SEARCH_WEIGHT=0 WEB_CONCURRENCY=1 GUNICORN_THREADS="${GUNICORN_THREADS:-8}"
export LOADTEST_USERS=100 LOADTEST_TASKS=3000 LOADTEST_CHANNELS=100 LOADTEST_CHANNEL_MEMBERS=20 LOADTEST_MESSAGES=100
export LOADTEST_CLASSES=WebSocketUser LOADTEST_WS_SINCE_S="${LOADTEST_WS_SINCE_S:-0}"
OUT="/tmp/storm_$TAG"; mkdir -p "$OUT"
cd "$HERE"
./stack.sh down >/dev/null; ./stack.sh up >/dev/null 2>&1; ./stack.sh seed >/dev/null 2>&1; ./stack.sh delay 8 >/dev/null
window() { # label users spawn-rate duration
  L=$1
  T0=$(date -u +%Y-%m-%dT%H:%M:%S)
  ( while [ ! -f "$OUT/$L.done" ]; do docker stats --no-stream --format '{{.CPUPerc}}' genos-loadtest-api >> "$OUT/$L.cpu" 2>/dev/null; sleep 2; done ) &
  S=$!
  rm -f "$OUT/$L.done"
  ./run.sh "${TAG}_$L" "$2" "$3" "$4" >/dev/null 2>&1 || echo "storm.sh: run.sh $L exited non-zero" >&2
  touch "$OUT/$L.done"; wait "$S" 2>/dev/null || true; rm -f "$OUT/$L.done"
  docker logs --since "${T0}Z" genos-loadtest-api 2>&1 | grep 'perf.request' > "$OUT/$L.api.log" || true
  docker logs --since "${T0}Z" genos-loadtest-sockets 2>&1 | tail -400 > "$OUT/$L.sockets.log" || true
}
window warm 1 1 15s
window single 1 1 20s
window storm50 50 10 40s
window storm100 100 20 45s
window storm200 200 40 60s
./stack.sh down >/dev/null
echo "storm.sh: $TAG done, see $OUT and out/${TAG}_*_stats.csv"
