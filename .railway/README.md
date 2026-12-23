# `.railway/`: the four web services, as code (MIP-862)

`railway.ts` is applied. `data.ts` (databases and OpenSearch) is [plan only](#datats-postgres-redis-and-opensearch-plan-only-mip-3451).

Railway deprecated Config as Code: existing `railway.toml` files **stop being
read on 2026-12-01**. For `backend-django`, `backend-flask`, `backend-collab`
and `frontend`, what Railway *stores* is only the default (Railpack, no
commands, no healthcheck); the real build, start command, healthcheck and
restart policy exist only in each repo's `railway.toml`. `railway.ts` stores
them on the services. The cron services are the sibling file in genos-api
(`.railway/railway.ts`, partial `crons`, MIP-857).

## What this file owns

- A **named partial** (`export const partial = "web"`): it owns only the four
  services it declares and cannot delete anything else. Keep that line.
- It copies each service's **domain, replicas, resource limits and volume mount**
  from the live state.
- **Leaving a domain out does not remove it** (MIP-3458). `plan` compares no custom domains and
  `apply` sends no removal, so a deleted `domains:` line shows as no change: remove a domain in the
  dashboard, then delete its line. A listed domain that is not live fails the plan; add it in the
  dashboard first. Read in the CLI's source, not tried with an apply
  ([`diff_networking`](https://github.com/railwayapp/cli/blob/v5.91.2/src/iac/change_set.rs),
  the version CI installs; 5.71.0 is the same).
- A variable that is a reference in Railway is written as the same text,
  `"${{backend-django.RAILWAY_PUBLIC_DOMAIN}}"` (MIP-3450), so `plan` shows a change if either side
  moves. Every plain or sealed value is `preserve()`: the existing value is kept and no secret is in
  source. `tools/railway-env-allowlist` fails on a secret that is neither. Rotating a secret is done with [`tools/rotate`](../tools/rotate/README.md). A variable you **add** to
  one of these services must also be listed here, or `plan` refuses.
- Builders are what production uses (MIP-2635): a **Dockerfile** for the api,
  sockets and collab (bases pinned by digest in each repo) and **NIXPACKS** for
  the frontend (base pinned in genos-frontend `nixpacks.toml`). Not Railpack.

## The first apply: read this before running it

```bash
cd .railway && npm ci --ignore-scripts && cd ..     # pinned SDK, see package.json
railway config plan                                  # read-only
```

**"requires Railway CLI 5.42.1 or newer" with a new CLI** is not about the
version. The SDK (still in 3.26.0) runs `$_ --version`, and under a
wrapper such as `timeout` that is the wrapper. `cli-path.mjs`, imported first by
`railway.ts`, drops such a `$_` so the SDK uses `railway` from `PATH` (MIP-2503).
Run it from the repo root: inside `.railway/` the CLI loads the SDK before
`railway.ts`, and a wrapped command still fails there.

**Status: applied 2026-11-02.** All four services are stored in IaC and healthy.
Collab and frontend were applied first (from a temporary copy); then
`backend-django`, then `backend-flask`, each with `railway config migrate cutover
--service X --yes`, a read of `railway config plan`, and `railway config apply`.
`restartPolicyType` is not declared: production stores null for all four services (an
`ON_FAILURE` value never stuck, MIP-2958), so the full-file `railway config plan` is clean.

**A variable set by hand (`railway variables --set`) must also be declared in `railway.ts`**, or
the next `apply` deletes it (MIP-2958: two switches and the draining time were missed for a day).
Run `node tools/railway-plan-guard/check.mjs` before any apply: it fails on any variable delete.

## Volume backups (MIP-2769): check before every apply

"0 to destroy" does not cover settings. Until 2026-12-05 a plan from `main` held
`backend-django volumeAttachments.backend-django-volume.backupSchedules
(["DAILY","WEEKLY"] -> null)`: an apply would have switched off the uploads
volume's backups (turned on in MIP-1976).

The mount in `railway.ts` therefore names them, with Railway's documented option
(MIP-3450): `{ ...backendDjangoVolume, backupSchedules: ["DAILY", "WEEKLY"] }`. Keep it.
Railway's docs say that leaving it out keeps the existing schedules, but a plan without it
(SDK 3.26.0, CLI 5.71.0, 2026-12-23) still showed `(["DAILY","WEEKLY"] → null)` and "0 to destroy".
A schedule changed in the dashboard must be copied here.

```bash
node tools/railway-plan-guard/check.mjs   # read-only; exit 1 = do not apply
```

It fails on any delete or backup change. CI cannot plan (no Railway login), so its
test only checks that the option is still in `railway.ts`. To raise with Railway: count
a removed backup schedule as destructive in `plan`.

## Never apply a trimmed copy of this file

The partial `web` removes every service it omits. Before the cutovers a copy
listing only collab and frontend was safe, because the other two were still owned
by `railway.toml`. **Now it is not**: a django-only copy planned
`Delete service frontend` and `Delete service backend-collab`, and a copy without
`backend-django` should be assumed to delete it (not tested). Always plan and apply the full `railway.ts`, and read the plan for any
`Delete` line before applying.

## Adding a fifth web service

Add it to `railway.ts` with a reference or `preserve()` for every variable, and plan. A service
created after 2026-08-28 cannot use Config as Code at all, so IaC is the only route.
If an existing service must be moved off a `railway.toml`, cut it over first
(`railway config migrate cutover --service X --yes`; undo with `migrate undo --yes`),
then plan and apply straight away, because until the apply Railway holds only default
build settings for it. Do not paste `# comments` after commands into zsh.

## After 2026-12-01

Re-check that all four still deploy and pass their healthchecks, then delete the
four `railway.toml` files (each in its own repo).

## `data.ts`: Postgres, Redis and OpenSearch, plan only (MIP-3451)

`data.ts` (partial `data`) describes the three services that hold data. **Never apply it.** It is
there for a rebuild after a disaster, and so the daily run reports drift.

```bash
railway config plan --file .railway/data.ts      # repo root, Railway CLI 5.91.2 or newer
```

An older CLI fails with `Unknown field "volume"` (5.71.0 does). Update it with
`npm install -g @railway/cli@5.91.2`.

**Why never.** Tried on a scratch project on 2026-12-23 (CLI 5.71.0 and 5.91.2):

| | the plan says |
| --- | --- |
| never applied, same as live | no difference |
| never applied, a value differs | the difference |
| never applied, a service left out | no difference: it owns nothing |
| another partial applied again | the databases, volumes and backups did not change |
| **applied once with a change**, then a service left out | **`Delete service`** |

So one apply is enough to make a later omission dangerous. Two things stop it: `plan-only.mjs` makes
the file fail for `apply` and for `plan --out`, and `tools/railway-plan-guard/check.mjs .railway/data.ts`
always says no. If it was applied anyway, `railway config partials list` shows a partial `data`;
`railway config partials release data` gives the ownership back and changes no resource. Ask Ken first.

**What this plan does not see.** "No difference" does not cover these:

- **The variables of Postgres and Redis**: neither listed here nor reported.
- **The exact image of Postgres and Redis**: only the kind and the major version (`postgres:18` and
  `postgres-ssl:18` count as the same).
- **Where their volumes are mounted.**
- A limit, start command, private address or backup schedule that `data.ts` **leaves out** for
  Postgres or Redis. So keep every one written down. Redis has no backups (2026-12-23): one added in the
  dashboard is not reported.

For OpenSearch, the mount, the watch path, backups, and any variable added or removed are compared; a
`preserve()`d variable's changed value is not.

A setting changed on purpose in the dashboard must be copied into `data.ts`, or the daily run stays red.

## Plan on pull requests (MIP-3452)

A pull request here that touches `.railway/` runs `railway-plan`: it plans `railway.ts`,
`data.ts` and genos-api's `main` file, lists the changes, and is red on a delete or a backup change. It never
applies. genos-api pull requests get no plan. Details, the token and the daily run:
[`tools/railway-plan-guard`](../tools/railway-plan-guard/README.md).
