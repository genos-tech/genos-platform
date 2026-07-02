# Dev image for the Python services (genos-api / genos-sockets).
#
# Used only by docker-compose.local.yml. The build context is the TARGET repo
# (so we install that repo's own locked deps); the live source is bind-mounted
# over /app at runtime for hot reload. Deps install to SYSTEM python — NOT a
# venv — so the source mount can't shadow them (the prod images use an in-repo
# .venv, which a mount over /app would hide).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# build-essential + libpq-dev: compile psycopg2 / gevent wheels on slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --upgrade pip pipenv

WORKDIR /app

# Only the manifests — installs the repo's locked runtime deps to system python.
# Source itself arrives via the bind mount in docker-compose.local.yml.
COPY Pipfile Pipfile.lock ./
RUN pipenv install --system --deploy
