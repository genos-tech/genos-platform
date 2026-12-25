# Railway plan guard

- `check.mjs`: run before every apply (see [`.railway/README.md`](../../.railway/README.md)).
- `ci.mjs`: what [`railway-plan.yml`](../../.github/workflows/railway-plan.yml) runs (MIP-3452).

Neither one ever applies. `check.mjs .railway/data.ts` always refuses: that file is
[plan only](../../.railway/README.md).

## Results

One `RESULT <repo>: <state>` line per file, followed by the change summaries. Variable values are
never printed.

| state | meaning | run |
| --- | --- | --- |
| `clean` | live matches the file | green |
| `changes` | the plan would change something (drift) | **red** |
| `destructive` | a delete, a backup change, or a change Railway marks destructive | **red** |
| `failed` | no plan could be made | **red** |
| `not-checked` | no token: nothing was planned | **red** |

`genos-platform-data` is `.railway/data.ts` (the databases). Any change listed there means the live
service and the file differ: fix the one that is wrong, never with an apply.

A pull request gets no plan: run `check.mjs` on your machine, as before every apply.

## The token (Ken)

1. Open the `genos` project on [railway.com](https://railway.com/dashboard), then
   **Settings → Tokens** (the project's settings, not the account's).
2. Name it `github-plan`, choose the environment **production**, create it and copy it.
3. In [genos-platform's environments](https://github.com/genos-tech/genos-platform/settings/environments),
   open **railway-plan**, **Add environment secret**, name `RAILWAY_PLAN_TOKEN`, paste, **Add secret**.

Railway lists [no read-only token](https://docs.railway.com/integrations/api): this one can also
deploy to and change production. So:

- it is stored only in genos-platform, never in genos-api;
- it is a secret of the environment `railway-plan`, which only the branch `main` may use
  (MIP-3827), and never a repository secret;
- a change reaches `main` only through a pull request, here and in genos-api, whose
  `railway.ts` the job runs too;
- before this repository becomes private, move the token first:
  [environment secrets are public-repo only on GitHub Free](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments).

To revoke, delete it on the same Railway page.

## The daily run

A Claude scheduled task, not a cron trigger:

```bash
gh workflow run railway-plan.yml -R genos-tech/genos-platform --ref main
```

It takes about a minute of GitHub Actions time per run.
