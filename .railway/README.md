# `.railway/`: the four web services, as code (MIP-862)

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
  from the live state. Omitting a domain would remove it.
- Variables are all `preserve()`: existing values are kept and no secret is in
  source. Rotating a secret is still done in Railway. A variable you **add** to
  one of these services must also be listed here, or `plan` refuses.
- Builders are kept as each toml says (**NIXPACKS** for sockets, collab and the
  frontend, a **Dockerfile** for the api), not switched to Railpack.

## The first apply: read this before running it

```bash
cd .railway && npm ci --ignore-scripts && cd ..     # pinned SDK, railway@3.16.0
railway config plan                                  # read-only
```

`plan` will **refuse for `backend-django` and `backend-flask`** with
`already managed by /railway.toml`. That is expected: IaC will not manage a
service that still reads a config file, so those two need a cutover first. It is
**not** an error in the file. `backend-collab` and `frontend` plan cleanly
(0 to add, 4 to change, 0 to destroy; the changes are exactly their toml values).

### Collab and frontend (no cutover needed)

**`railway config apply` on this file does NOT work yet**: it declares all four
services, so it fails with `already managed by /railway.toml` until
`backend-django` and `backend-flask` are cut over. To apply just these two now,
make a throwaway copy of `railway.ts` that keeps only `backendCollab` and
`frontend`, and do not commit it:

- delete the `genosApi` and `backendDjangoVolume` consts and the `backendDjango`
  and `backendFlask` services (in #50 that is lines 29 to 57);
- change the last line to `return project("genos", { resources: [backendCollab, frontend] });`;
- drop `volume` from the `railway/iac` import (it is then unused).

Save it as `.railway/railway.collab-frontend.tmp.ts`, then from the repo root:

```bash
railway config plan  --file .railway/railway.collab-frontend.tmp.ts   # expect 0 add, 4 change, 0 destroy
railway config apply --file .railway/railway.collab-frontend.tmp.ts
rm .railway/railway.collab-frontend.tmp.ts
```

The stored values equal the toml values, so nothing changes in behaviour yet,
and nothing breaks on 2026-12-01. Once both cutovers below are done, the full
file applies and this copy is no longer needed.

### backend-django and backend-flask

These are the user-facing services. Do them **one at a time, at a quiet moment**.
The risk is a deploy landing between the two steps and building with defaults
(for the api that means Railpack instead of its Dockerfile), so run the two
commands together and do not merge anything to that repo meanwhile:

```bash
railway config migrate cutover --service backend-django --yes \
  && railway config plan                      # READ IT
```

Stop and run `railway config migrate undo --yes` if the plan shows **anything
other than** `build.builder`, `build.dockerfilePath`, `deploy.healthcheck*`,
`deploy.restartPolicyType`, `deploy.startCommand` moving from null to the toml
value. In particular, any line mentioning a **domain**, a **volume**, a
**replica** count or a **variable** means stop. Then:

```bash
railway config apply --yes
```

The apply redeploys the service (about 30 to 40 seconds of 502s for the api).
Check `curl https://api.genosai.dev/api/v2/health/` and the deployment status.
Repeat for `backend-flask` (check `https://app.genosai.dev/health`).

Not rehearsed: the plan for these two could not be produced without the cutover
(it has no dry run), so the domain and volume-mount lines for them are written
from the exported live state but unverified.

## After 2026-12-01

Re-check that all four still deploy and pass their healthchecks, then delete the
four `railway.toml` files (each in its own repo).
