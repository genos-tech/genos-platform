#!/bin/sh
# Renders docker/test.env: the compose `api` environment WITHOUT any paid credential (MIP-1466).
#
# Why: the dev stack's compose env carries the real model/billing keys. A test container built from
# it would make a BILLED call the moment a test forgot to stub one. This writes the same
# environment (database, redis, opensearch, secrets for local signing) with every credential
# removed and the dev-only AI flags dropped (they make some tests behave differently from CI),
# and puts a placeholder in the key variables so code that checks "is a key set" still works.
# SOCKETS_INTERNAL_URL/_SECRET are dropped too (MIP-1723): the api's push to sockets is a no-op when
# the URL is empty, which is what CI runs (its workflows set neither), so a test that expects "nothing
# is pushed" must see the same here. With the compose value set, such a test passed in CI and failed
# under dt.sh, and a test that forgot to mock `requests.post` would call the live dev sockets container.
# A test that wants the push says so with `override_settings(SOCKETS_INTERNAL_URL=..., ..._SECRET=...)`.
# GEMINI_MODEL is dropped as well (MIP-2490): a developer's .env pins whatever model they last used, CI
# sets none, and tests of the configured default (catalog prices, cost) then failed only under dt.sh.
# `apis/settings_test.py` in genos-api refuses a `manage.py test` run if a real key is present.
#
# Usage: ./make-test-env.sh        (writes docker/test.env, which is gitignored)
set -e
cd "$(dirname "$0")"
docker compose config api --format json | python3 -c '
import json, sys
env = json.load(sys.stdin)["services"]["api"].get("environment", {}) or {}
drop_prefix = ("AI_", "COLLAB_", "STRIPE_", "WEBPUSH_VAPID_PRIVATE")
drop_exact = {
    "CLAUDE_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "COHERE_API_KEY", "TAVILY_API_KEY",
    "GIPHY_API_KEY", "RESEND_API_KEY", "GEMINI_SERVICE_ACCOUNT_FILE", "GEMINI_PROJECT",
    "GOOGLE_OAUTH_CLIENT_SECRET", "GITHUB_OAUTH_CLIENT_SECRET", "CLAUDE_MODEL",
    "EMBEDDING_PROVIDER", "GEMINI_USE_VERTEX", "SOCKETS_INTERNAL_URL", "SOCKETS_INTERNAL_SECRET",
    "GEMINI_MODEL",
}
for key in sorted(env):
    if key in drop_exact or key.startswith(drop_prefix):
        continue
    print(f"{key}={env[key]}")
print("GEMINI_USE_VERTEX=false")
for key in ("CLAUDE_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
    print(f"{key}=NO-KEY-TESTS-MUST-NOT-CALL-LLMS")
' > test.env
echo "wrote $(pwd)/test.env ($(wc -l < test.env | tr -d ' ') variables, no paid credentials)"
