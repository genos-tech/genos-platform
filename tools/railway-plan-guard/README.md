# Railway plan guard

- `check.mjs`: run before every apply (see [`.railway/README.md`](../../.railway/README.md)).
- `ci.mjs`: what [`railway-plan.yml`](../../.github/workflows/railway-plan.yml) runs (MIP-3452).

Neither one ever applies. `check.mjs .railway/data.ts` always refuses: that file is
[plan only](../../.railway/README.md).

## Results

One `RESULT <repo>: <state>` line per file, followed by the change summaries. Variable values are
never printed.

| state | meaning | pull request | manual / daily run |
| --- | --- | --- | --- |
| `clean` | live matches the file | green | green |
| `changes` | the plan would change something | green | **red** (drift) |
| `destructive` | a delete, a backup change, or a change Railway marks destructive | **red** | **red** |
| `failed` | no plan could be made | **red** | **red** |
| `not-checked` | no token: nothing was planned | green with a warning | **red** |

`genos-platform-data` is `.railway/data.ts` (the databases). Any change listed there means the live
service and the file differ: fix the one that is wrong, never with an apply.

A pull request also plans genos-api's `main`, so a destructive drift there turns it red too: the
`RESULT` lines say which file. A branch behind `main` can show changes that are not its own.

## The token (Ken)

1. Open the `genos` project on [railway.com](https://railway.com/dashboard), then
   **Settings → Tokens** (the project's settings, not the account's).
2. Name it `github-plan`, choose the environment **production**, create it and copy it.
3. In [genos-platform's Actions secrets](https://github.com/genos-tech/genos-platform/settings/secrets/actions),
   **New repository secret**, name `RAILWAY_PLAN_TOKEN`, paste, **Add secret**.

Railway lists [no read-only token](https://docs.railway.com/integrations/api): this one can also
deploy to and change production. So:

- it is stored only in genos-platform (private), never in genos-api (public);
- it is a **repository** secret, because
  [environment secrets are public-repo only on GitHub Free](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments);
- **anyone who can push a branch here can reach it**, by editing the workflow or the files it
  runs. Fork pull requests get no secret. The job also runs genos-api `main`'s `railway.ts`.

To revoke, delete it on the same Railway page.

## The daily run

A Claude scheduled task, not a cron trigger:

```bash
gh workflow run railway-plan.yml -R genos-tech/genos-platform --ref main
```

It takes about a minute of the private repo's included Actions minutes per run.
