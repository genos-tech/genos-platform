#!/bin/sh
# Collab (Hocuspocus) load test against the scratch stack (MIP-2736). Never production.
#
#   loadtest/collab.sh --docs 20 --editors 2 --size 10240 --edit-every 2000 --hold 60
#
# Needs `LOADTEST_REALTIME=1 stack.sh up` and `stack.sh seed` first. Runs `collab-load.mjs` in a node:22 container
# on the compose network (npm installs yjs, ws and @hocuspocus/provider into a throwaway folder), and prints the
# collab container's memory before and after, so memory per open document is the difference over the document count.
# The node script refuses any host but the scratch one.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
NET="${DT_NETWORK:-docker_default}"
COLLAB="${LOADTEST_COLLAB_CONTAINER:-genos-loadtest-collab}"
PG_NAME="${LOADTEST_PG_CONTAINER:-genos-loadtest-pg}"
URL="ws://$PG_NAME:${LOADTEST_COLLAB_PORT:-18891}"
OUT="${LOADTEST_OUT:-$HERE/out}"
[ -f "$OUT/seed.json" ] || { echo "collab.sh: no out/seed.json, run stack.sh seed first" >&2; exit 1; }
docker inspect "$COLLAB" >/dev/null 2>&1 || { echo "collab.sh: $COLLAB is not running; start the stack with LOADTEST_REALTIME=1" >&2; exit 1; }
mem() { docker stats --no-stream --format '{{.MemUsage}}' "$COLLAB"; }
echo "collab memory before: $(mem)" >&2
docker run --rm --network "$NET" -v "$HERE":/loadtest:ro -v "$OUT":/out:ro -w /tmp node:22-slim sh -c \
  "mkdir -p /tmp/c && cp /loadtest/collab-load.mjs /tmp/c/ && cd /tmp/c && npm init -y >/dev/null && \
   npm install --no-audit --no-fund yjs@13.6.33 ws@8 @hocuspocus/provider@2.15.3 >/dev/null 2>&1 && \
   node collab-load.mjs --url $URL --seed /out/seed.json $*"
echo "collab memory after:  $(mem)" >&2
