// Keep this first: it must run before "railway/iac" is evaluated (MIP-2503).
import "./cli-path.mjs";
import { defineRailway, github, preserve, project, service, volume } from "railway/iac";

// The four WEB services (MIP-862). Railway's Config as Code is deprecated
// (`railway.toml` files stop being read on 2027-01-01). These services use none:
// their build and start settings are stored from this file, and the old files
// were removed from the four repos on 2026-12-06 (MIP-2714).
//
// A NAMED PARTIAL, `web`: it owns only the four services it declares. The cron
// services are the partial `crons` in genos-api `.railway/railway.ts`. The
// databases and OpenSearch are only described, in data.ts, which is never applied. An unnamed whole-project file would
// delete every resource it omits.
//
// Variables (MIP-3450): one that is a reference in Railway is written as that reference
// ("${{service.NAME}}", names only). Every plain or sealed value is `preserve()`d: the
// existing value is kept, no secret is written to source, and rotating a secret is still
// done in Railway. A variable set in Railway must also be listed here, or the next `apply` deletes it.
//
// The HUDDLES_*, LIVEKIT_* and VITE_LIVEKIT_URL names are declared before huddles are switched on, so
// an apply cannot delete what is then set by hand. VITE_LIVEKIT_URL is the same address as LIVEKIT_URL.
// The reminder-tick cron (genos-api .railway/railway.ts) refers to backend-django's.
// VITE_DESKTOP_DOWNLOAD (the web app's switch for the Mac download page) is declared the same way:
// it is set by hand when the page goes live. So is VITE_IOS_APP_ID (MIP-4066), set once the iPhone app
// is public. So is REPORT_AND_BLOCK_ENABLED (MIP-3634); every cron that
// runs genos-api code declares it too and needs the same value.
// And TASK_REPEATS_ENABLED (MIP-4105): genos-api's schedule-tick makes the tasks, declares it too and needs
// the same value.
// And TASK_TITLE_HINT_ENABLED (MIP-4098): only the web service reads it.
// And TIDY_REPORT_ENABLED and TIDY_MEANING_MIN_SCORE (MIP-4097): schedule-tick writes the report, declares
// them too and needs the same values.
//
// The JWT_* and DJANGO_SECRET_KEY_FALLBACKS names were declared BEFORE anything sets them
// (MIP-2687): tools/rotate refuses to set a variable this file does not declare, because the next
// `railway config apply` would delete it. JWT_PRIVATE_KEY is on backend-django only: nothing else
// mints a session token.
//
// Domains, replicas and resource limits are copied from the live state. Leaving a
// domain out does not remove it, and `plan` does not show it (.railway/README.md).
//
// Builders are what production really uses (MIP-2635): a Dockerfile for the api, sockets and
// collab, each with its base image pinned by digest in that repo, and NIXPACKS for the frontend
// (its base is pinned in genos-frontend nixpacks.toml). Sockets' and collab's tomls name NIXPACKS,
// but Railway built both from their Dockerfile anyway (deployment records, 2026-11-29).
//
// NOT here, on purpose (MIP-939): the `opensearch` service builds from THIS repo
// (docker/opensearch/Dockerfile), so every merge to `main` here used to redeploy it
// and take search down (about 96 s, measured once), even for a change to this file. Its watch path
// is set on the service itself, outside this file: `watchPatterns: ["/docker/opensearch/**"]`
// (set 2026-11-02 through the API, `serviceInstanceUpdate`; read it with `railway api`,
// query `serviceInstance { watchPatterns }`). OpenSearch is in no APPLIED partial, because
// declaring it here would mean owning its volume and variables in a file where
// omitting something deletes it. data.ts describes it and is never applied (MIP-3451). Patterns are anchored at the repo root.
export const partial = "web";

export default defineRailway(() => {
  const genosApi = github("genos-tech/genos-api", { branch: "main", checkSuites: false });

  // backend-django's uploads volume. It already exists; this only mounts it.
  const backendDjangoVolume = volume("backend-django-volume", { alerts: { usage: { "100": {}, "80": {}, "95": {} } }, allowOnlineResize: true, region: "asia-southeast1-eqsg3a", sizeMB: 5000 });

  // From genos-api/railway.toml (removed 2026-12-06).
  const backendDjango = service("backend-django", {
    source: genosApi,
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    healthcheck: "/api/v2/health/",
    healthcheckTimeout: 300,
    replicas: { "asia-southeast1-eqsg3a": 1 },
    // No overlapSeconds / drainingSeconds here on purpose (MIP-921, MIP-933): this service mounts a
    // volume, and Railway never has two deployments mounted to one volume, so the old container is
    // stopped BEFORE the new one starts and those settings changed nothing (measured 2026-11-02).
    //
    // preDeployCommand (MIP-938): migrate and opensearch_setup run here, BEFORE the swap, instead of
    // inside the deploy gap. A failed migrate stops the deploy and the old container keeps serving;
    // opensearch_setup is tolerated, as OpenSearch being down must not block a deploy. It runs in its
    // own container with no volume, while the OLD code is still live, so a migration that drops or
    // renames a column in use breaks the old container until the swap. Railway sets no time limit by
    // default, and a hung command would hold the deployment, hence the timeout. `sh -c` because
    // Railway's docs don't say the command gets a shell.
    // AGENT_CHANGE_READS, AGENT_TRACK_RECORD (switches, on since 2026-12-06) and
    // RAILWAY_DEPLOYMENT_DRAINING_SECONDS (a Railway platform variable, 120 s, no app code reads it) were set
    // by hand and declared late (MIP-2958): a variable set with `railway variables --set` must be declared in
    // env below, or the next `apply` deletes it. No restartPolicyType on any service: production stores null
    // (the ON_FAILURE lines never stuck), so declaring it only kept a permanent diff in the plan.
    // GUNICORN_THREADS=16 (MIP-2732, 2026-12-05, Ken's go): at production DB latency 8 threads were the limit, not CPU;
    // Postgres had 12 of 500 connections in use. Set in Railway; declared in env below so `apply` keeps it.
    // cpu 1 (MIP-631, 2026-12-01): the API is CPU-bound and one page load fills its 8 threads; on 0.5 vCPU the boot
    // routes took 2-4x longer (wall p50, same queries), measured in production after the change.
    // Two workers on cpu 2 and 2 GB (MIP-3854, 2026-12-25, Ken's go): one Python process ran every request
    // of a page load in turn, so small reads queued behind the slow ones. A second process needs its own
    // memory (about 300 MB, up to about 600 MB). Keep this file in step with the Railway dashboard, or the
    // next apply resets it.
    deploy: { limitOverride: { containers: { cpu: 2, memoryBytes: 2000000000 } }, preDeployCommand: ["sh -c 'python manage.py migrate --noinput && { python manage.py opensearch_setup || echo opensearch_setup failed, search unavailable until OpenSearch is ready; }'"], preDeployTimeoutSeconds: 600 },
    domains: ["api.genosai.dev"],
    // The volume's backups (MIP-1976, MIP-2769, MIP-3450). A schedule added in the dashboard is copied here.
    volumeMounts: { "/app/backend_django/uploads": { ...backendDjangoVolume, backupSchedules: ["DAILY", "WEEKLY"] } },
    env: { AGENT_CALL_LOG: preserve(), AGENT_CHANGE_READS: preserve(), AGENT_CHAT_DELETE_TOOL: preserve(), AGENT_CHAT_WRITE_TOOLS: preserve(), AGENT_CUSTOM_STATUS: preserve(), AGENT_HISTORY_RULES: preserve(), AGENT_EFFORT_LEVELS: preserve(), AGENT_INAPP_WAITING_COMMENTS_TOOL: preserve(), AGENT_LOCAL_TIMES: preserve(), AGENT_QUESTIONS: preserve(), AGENT_TODO_DAYS_AHEAD: preserve(), AGENT_TRACK_RECORD: preserve(), AGENT_TWO_TIER_LOOP: preserve(), AGENT_UNDO_NOTE_IN_MEMORY: preserve(), AI_CEILING_PAUSE: preserve(), AI_CEILING_ROUTE_CHEAPEST: preserve(), AI_COST_METER: preserve(), AI_CREDITS_AUTHORITATIVE: preserve(), AI_CREDITS_SHADOW: preserve(), ALLOWED_HOSTS: "api.genosai.dev,${{RAILWAY_PUBLIC_DOMAIN}}", ANYMAIL_RESEND_SIGNING_SECRET: preserve(), API_PUBLIC_BASE_URL: preserve(), APP_BROWSER_SIGNIN_ENABLED: preserve(), APP_SIGNIN_MAC_RETURN: preserve(), APP_SIGNIN_PHONE_RETURN: preserve(), APNS_KEY_ID: preserve(), APNS_PRIVATE_KEY: preserve(), APNS_TEAM_ID: preserve(), APP_AI_CONSENT_REQUIRED: preserve(), APP_SESSION_ENABLED: preserve(), APPLE_APP_SIGNIN_ENABLED: preserve(), APPLE_SIGNIN_KEY: preserve(), APPLE_SIGNIN_KEY_ID: preserve(), APPLE_WEB_SIGNIN_ENABLED: preserve(), BACKEND_BASE_URL: preserve(), BLIND_INDEX_KEYS: preserve(), CHAT_DRAFTS_ENABLED: preserve(), CLAUDE_API_KEY: preserve(), CLAUDE_MAX_TOKENS: preserve(), CLAUDE_MODEL: preserve(), COLLAB_INTERNAL_SECRET: preserve(), COLLAB_INTERNAL_URL: preserve(), CORS_ALLOWED_ORIGINS: preserve(), CSRF_TRUSTED_ORIGINS: preserve(), DATABASE_URL: "${{Postgres.DATABASE_URL}}", DEFAULT_FROM_EMAIL: preserve(), DJANGO_DEBUG: preserve(), DJANGO_MEDIA_ROOT: preserve(), DJANGO_SECRET_KEY: preserve(), DJANGO_SECRET_KEY_FALLBACKS: preserve(), GENOS_EDGE_ENFORCE: preserve(), GENOS_EDGE_SECRET: preserve(), EMAIL_BACKEND: preserve(), EMAIL_NOTIFICATIONS_ENABLED: preserve(), EMBEDDING_PROVIDER: preserve(), EXTERNAL_CRON_HEARTBEAT_TOKEN: preserve(), FIELD_ENCRYPTION_KEYS: preserve(), FILE_PURGE_MODE: preserve(), FILE_PURGE_TRIGGER_TOKEN: preserve(), FIRST_MONTH_CORE_TRIAL: preserve(), FRONTEND_BASE_URL: preserve(), GEMINI_EXPLICIT_CACHE: preserve(), GEMINI_LOCATION: preserve(), GEMINI_MODEL: preserve(), GEMINI_PROJECT: preserve(), GEMINI_SA_BASE64: preserve(), GEMINI_SERVICE_ACCOUNT_FILE: preserve(), GEMINI_USE_VERTEX: preserve(), GENOS_SKILLS: preserve(), GENOS_SKILLS_PUBLIC: preserve(), GIPHY_API_KEY: preserve(), GITHUB_APP_CLIENT_ID: preserve(), GITHUB_APP_CLIENT_SECRET: preserve(), GITHUB_APP_ENABLED: preserve(), GITHUB_APP_ID: preserve(), GITHUB_APP_PRIVATE_KEY: preserve(), GITHUB_APP_SLUG: preserve(), GITHUB_APP_WEBHOOK_SECRET: preserve(), GITHUB_CONNECT_REPO_SCOPE_REMOVED: preserve(), GITHUB_OAUTH_CLIENT_ID: preserve(), GITHUB_OAUTH_CLIENT_SECRET: preserve(), GOOGLE_OAUTH_CLIENT_ID: preserve(), GOOGLE_OAUTH_CLIENT_SECRET: preserve(), GUNICORN_THREADS: preserve(), HTML_NOTES: preserve(), HTML_NOTE_UPLOAD: preserve(), HUDDLES_ENABLED: preserve(), HUDDLES_END_CALLS_AT_PERCENT: preserve(), HUDDLES_MAX_CALL_HOURS: preserve(), HUDDLES_ONLY_TEAMS: preserve(), HUDDLES_TEAM_MONTHLY_MINUTES: preserve(), HUDDLES_TEAM_MONTHLY_MINUTES_BY_PLAN: preserve(), HUDDLES_TOTAL_MONTHLY_MINUTES: preserve(), HUDDLES_WARN_AT_PERCENT: preserve(), JWT_ACCEPT_HS256: preserve(), JWT_EXTRA_PUBLIC_KEYS: preserve(), JWT_KEY_ID: preserve(), JWT_PRIVATE_KEY: preserve(), JWT_PUBLIC_KEY: preserve(), JWT_SECRET_KEY: preserve(), JWT_SIGNING_ALGORITHM: preserve(), LIVEKIT_API_KEY: preserve(), LIVEKIT_API_SECRET: preserve(), LIVEKIT_URL: preserve(), LLM_LOG_USAGE_METADATA: preserve(), LLM_PROVIDER: preserve(), LOG_FORMAT: preserve(), MCP_CORE_RULES: preserve(), MCP_OAUTH_ENABLED: preserve(), MCP_RESULT_LIMITS: preserve(), MCP_RESULT_LINKS: preserve(), MCP_SESSION_ID_PROBE: preserve(), MCP_TIER_LIMITS_MODE: preserve(), MENTION_GROUP_LINKS_ENABLED: preserve(), MENTION_GROUP_LINKS_TEAMS: preserve(), MIN_APP_VERSION_ANDROID: preserve(), MIN_APP_VERSION_DESKTOP: preserve(), MIN_APP_VERSION_IPHONE: preserve(), OAUTH_REVOKE_ON_DISCONNECT: preserve(), OPENAI_APPS_CHALLENGE: preserve(), OPENAI_EMBEDDING_DIMENSIONS: preserve(), OPENAI_EMBEDDING_MODEL: preserve(), OPENSEARCH_CA_CERT: "${{opensearch.OPENSEARCH_TLS_CA}}", OPENSEARCH_HOST: "${{opensearch.RAILWAY_PRIVATE_DOMAIN}}", OPENSEARCH_INDEX: preserve(), OPENSEARCH_PASSWORD: "${{opensearch.OPENSEARCH_APP_PASSWORD}}", OPENSEARCH_PORT: preserve(), OPENSEARCH_QUERY_DEADLINE_S: preserve(),OPENSEARCH_USERNAME: preserve(), OPENSEARCH_USE_SSL: preserve(), OPS_HEALTH_TOKEN: preserve(), PASSKEYS_ENABLED: preserve(), PASSWORD_BREACH_CHECK: preserve(), CREDENTIAL_AUTOSUSPEND_MODE: preserve(), PUBLIC_API_DAILY_RATE: preserve(), RAG_SESSION_ROLLING_SUMMARY: preserve(), RAILWAY_DEPLOYMENT_DRAINING_SECONDS: preserve(), REDIS_URL: "${{Redis.REDIS_URL}}", REPORT_AI_DASHBOARDS: preserve(), REPORT_AI_SENTENCES: preserve(), REPORT_AND_BLOCK_ENABLED: preserve(), RESEND_API_KEY: preserve(), SECURITY_NEW_ADDRESS_ALERTS: preserve(), SOCKETS_INTERNAL_SECRET: preserve(), SOCKETS_INTERNAL_URL: "https://${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}", STRIPE_CREDIT_PACK_PRICES: preserve(), STRIPE_PRICES_BY_CURRENCY: preserve(), STRIPE_PRICE_CORE: preserve(), STRIPE_PRICE_MAX: preserve(), STRIPE_PRICE_MAX_LEGACY: preserve(), STRIPE_PRICE_PRO: preserve(), STRIPE_PRICE_PRO_LEGACY: preserve(), STRIPE_SECRET_KEY: preserve(), STRIPE_TOS_CONSENT: preserve(), STRIPE_WEBHOOK_SECRET: preserve(), TASK_REPEATS_ENABLED: preserve(), TASK_TITLE_HINT_ENABLED: preserve(), TAVILY_API_KEY: preserve(), TIDY_MEANING_MIN_SCORE: preserve(), TIDY_REPORT_ENABLED: preserve(), TURNSTILE_ENFORCE: preserve(), TURNSTILE_SECRET_KEY: preserve(), VERTEX_EMBEDDING_DIMENSIONS: preserve(), VERTEX_EMBEDDING_MODEL: preserve(), WEB_CONCURRENCY: preserve(), WEBPUSH_MEDIA_BASE_URL: preserve(), WEBPUSH_VAPID_ADMIN_EMAIL: preserve(), WEBPUSH_VAPID_PRIVATE_KEY: preserve(), WEBPUSH_VAPID_PUBLIC_KEY: preserve() },
  });
  // From genos-sockets/railway.toml (removed 2026-12-06).
  const backendFlask = service("backend-flask", {
    source: github("genos-tech/genos-sockets", { branch: "main", checkSuites: false }),
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    start: "python app.py",
    healthcheck: "/health",
    healthcheckTimeout: 30,
    replicas: { "asia-southeast1-eqsg3a": 1 },
    deploy: { limitOverride: { containers: { cpu: 0.5, memoryBytes: 500000000 } } },
    domains: ["app.genosai.dev"],
    env: { CORS_ORIGINS: "https://${{frontend.RAILWAY_PUBLIC_DOMAIN}},https://${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}", DJANGO_BASEURL: "https://${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2", LOG_FORMAT: preserve(), SOCKETS_INTERNAL_SECRET: preserve(), TRUST_CLOUDFLARE_IP: preserve() },
  });
  // From genos-collab/railway.toml (removed 2026-12-06).
  const backendCollab = service("backend-collab", {
    source: github("genos-tech/genos-collab", { branch: "main", checkSuites: false, rootDirectory: "/" }),
    // `buildCommand` is not run by a Dockerfile build; the Dockerfile has the same `npm ci`.
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile", buildCommand: "npm ci --omit=dev --ignore-scripts" },
    start: "node server.js",
    healthcheck: "/",
    healthcheckTimeout: 120,
    replicas: { "asia-southeast1-eqsg3a": 1 },
    deploy: { limitOverride: { containers: { cpu: 0.5, memoryBytes: 500000000 } } },
    env: { COLLAB_INTERNAL_SECRET: preserve(), DJANGO_BASE_URL: "https://${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/api/v2", JWT_ACCEPT_HS256: preserve(), JWT_EXTRA_PUBLIC_KEYS: preserve(), JWT_PUBLIC_KEY: preserve(), LOG_FORMAT: preserve(), PG_DATABASE: "${{Postgres.PGDATABASE}}", PG_HOST: "${{Postgres.PGHOST}}", PG_PASSWORD: preserve(), PG_PORT: "${{Postgres.PGPORT}}", PG_USER: preserve() },
  });
  // From genos-frontend/railway.toml (removed 2026-12-06).
  const frontend = service("frontend", {
    source: github("genos-tech/genos-frontend", { branch: "main", checkSuites: false, rootDirectory: "/" }),
    build: { buildEnvironment: "V3", builder: "NIXPACKS", buildCommand: "npm run build" },
    // `exec` so no shell or npm sits between Railway and the server (MIP-921). The script is
    // genos-frontend's own static server (MIP-1988): `serve -s` behaviour plus per-page head HTML
    // for public routes. Rollback = `exec ./node_modules/.bin/serve -s dist -l $PORT`.
    start: "exec node scripts/serve-spa.mjs dist",
    replicas: { "asia-southeast1-eqsg3a": 1 },
    deploy: { limitOverride: { containers: { cpu: 0.5, memoryBytes: 500000000 } } },
    domains: ["genosai.dev"],
    env: { VITE_API_BASE_URL: preserve(), VITE_API_DJANGO_BASE_URL: preserve(), VITE_COLLAB_URL: "wss://${{backend-collab.RAILWAY_PUBLIC_DOMAIN}}", VITE_DESKTOP_DOWNLOAD: preserve(), VITE_DJANGO_URL: preserve(), VITE_IOS_APP_ID: preserve(), VITE_LIVEKIT_URL: preserve(), VITE_MEDIA_ROOT_DJANGO: "https://${{backend-django.RAILWAY_PUBLIC_DOMAIN}}/media", VITE_POSTHOG_HOST: preserve(), VITE_POSTHOG_KEY: preserve(), VITE_SHOW_TERMS_PAGE: preserve(), VITE_TURNSTILE_SITE_KEY: preserve(), VITE_VAPID_PUBLIC_KEY: preserve(), VITE_WS_BASE_URL: "wss://${{backend-flask.RAILWAY_PUBLIC_DOMAIN}}" },
  });

  return project("genos", { resources: [backendDjango, backendFlask, backendCollab, frontend] });
});
