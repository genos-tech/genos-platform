#!/bin/sh
# Bring a Python dev container's dependencies up to the repo's lockfile (MIP-1427).
#
# The api and sockets images install `Pipfile.lock` when they are BUILT, but `docker compose up`
# does not rebuild an image that already exists. After a `git pull` that changes the lock, the
# container kept running the old packages and the api died on import
# (`ModuleNotFoundError: No module named 'oauth2_provider'`) while compose still printed
# "Started" and exited 0. The Node services never had this: they run `npm install` on every start.
#
# This is the same step for Python. It runs at container start (see `command:` in
# docker-compose.yml), compares the lock the container will RUN with the lock the image was built
# from, and installs only when they differ:
#
#   * `/opt/dev-deps.sha256` is written by python-dev.Dockerfile from the files it installed.
#   * An image built before this script existed has no marker, so it is synced once.
#   * A marker is written after a sync, so the next start of the same container is instant.
#
# It is bind-mounted from the repo (not baked in), so it also works on an image that predates it.
# It needs network access only when it has something to install. If the install fails the
# container exits non-zero: a stack that cannot install its dependencies must not start
# half-working.
set -eu

APP="${APP_DIR:-/app}"
MARK="${DEPS_MARKER:-/opt/dev-deps.sha256}"
LOCK="$APP/Pipfile.lock"

[ -f "$LOCK" ] || exit 0

want=$(cat "$LOCK" "$APP/requirements-dev.txt" 2>/dev/null | sha256sum | cut -d' ' -f1)
have=$(cat "$MARK" 2>/dev/null || true)

if [ "$want" = "$have" ]; then
    exit 0
fi

echo "[dev-sync-deps] $LOCK differs from what this image was built with; installing the locked dependencies."
echo "[dev-sync-deps] (rebuild with 'docker compose build api sockets' to bake them in and skip this at start)"
cd "$APP"
pipenv install --system --deploy
if [ -f requirements-dev.txt ]; then
    pip install -r requirements-dev.txt
fi
echo "$want" > "$MARK"
echo "[dev-sync-deps] done."
