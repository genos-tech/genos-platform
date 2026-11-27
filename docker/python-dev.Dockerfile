# Dev image for the Python services (genos-api / genos-sockets).
#
# Used only by docker-compose.yml. The build context is the TARGET repo
# (so we install that repo's own locked deps); the live source is bind-mounted
# over /app at runtime for hot reload. Deps install to SYSTEM python — NOT a
# venv — so the source mount can't shadow them (the prod images use an in-repo
# .venv, which a mount over /app would hide).
# Pinned by digest (MIP-2269); Dependabot (docker) moves the digest only. The Python minor version is
# the one both apps require (`python_version` in their Pipfile) and run in CI and production: with
# another one `pipenv install --deploy` aborts and the image does not build (MIP-2473). Move it here
# together with the apps.
FROM python:3.11-slim@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# build-essential + libpq-dev: compile psycopg2 / gevent wheels on slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Pinned (MIP-727), the same version as both repos' CI and prod images,
# so the dev stack installs the lock the way production does.
RUN pip install pipenv==2026.7.1

WORKDIR /app

# Only the manifests — installs the repo's locked runtime deps to system python.
# Source itself arrives via the bind mount in docker-compose.yml.
COPY Pipfile Pipfile.lock ./
RUN pipenv install --system --deploy

# The test/lint tooling too — this is the DEV image, and running `ruff` or
# `pytest` inside it is the documented workflow (HOW_TO_TEST.md). Without
# this they exist only as an ad-hoc `pip install` that dies with the next
# `docker compose up`, which recreates the container: the tools are there
# all week and then silently gone, mid-task, with `ruff: not found` as the
# only clue. Both python repos carry this file, and it installs ON TOP of
# the locked prod deps rather than into Pipfile.lock, for the reason its
# own header gives — re-locking would re-resolve "*"-pinned prod deps.
# The bracket is not a typo: `requirements-dev.tx[t]` is the standard glob
# trick for an OPTIONAL COPY — a pattern that matches nothing is not an
# error, whereas a literal missing path fails the build. This image is
# shared by both python repos, and a repo that has no dev manifest (or
# excludes it via .dockerignore) must still build.
COPY requirements-dev.tx[t] ./
RUN if [ -f requirements-dev.txt ]; then \
        pip install -r requirements-dev.txt; \
    else \
        echo "no requirements-dev.txt in this build context — skipping dev tooling"; \
    fi

# What this image was built from, so dev-sync-deps.sh (run at container start, see
# docker-compose.yml) can tell when the lock the container will RUN has moved on and install
# the difference. Hashed the same way the script hashes /app; computed here from the files
# this build just installed. Without it, a `git pull` that changes the lock left the old
# packages in place and the api died on import (MIP-1427).
RUN cat Pipfile.lock requirements-dev.txt 2>/dev/null | sha256sum | cut -d' ' -f1 > /opt/dev-deps.sha256
