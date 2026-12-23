# Stripe plan guard

`ci.mjs` is what [`stripe-plan.yml`](../../.github/workflows/stripe-plan.yml) runs (MIP-3456): a
`terraform plan` of [`infra/stripe`](../../infra/stripe/README.md) for test and live. It never applies.

Tests: `node --test tools/stripe-plan-guard/ci.test.mjs`.

## Results

One `RESULT stripe-<mode>: <state>` line per mode, then one line per difference: the action, the
resource address and the names of the differing attributes. **Never values**: this repository is
public, and so are its logs.

| state | meaning | pull request | manual / daily run |
| --- | --- | --- | --- |
| `clean` | Stripe matches the code | green | green |
| `changes` | something differs (also: an import, a change made in Stripe) | green with a warning | **red** (drift) |
| `destructive` | a destroy or a replace | **red** | **red** |
| `failed` | no plan: login, key, state or Terraform error | **red** | **red** |
| `not-set-up` | a secret or variable is missing: nothing was checked | green with a warning | **red** |

A green check on a pull request does not mean "no drift": read the `RESULT` lines.

## What it can and cannot do

- Stripe: **restricted** keys with Read only. A key that does not start with `rk_test_` /
  `rk_live_` is refused.
- Google: Workload Identity Federation (no stored key), as an account that can only read the two
  state buckets. So the plan runs with `-lock=false`; a plan made while someone applies can be stale.
- Fork pull requests are skipped. No plan file or state is uploaded.
- Anyone who can push a branch here can use the keys and the Google account, by editing the
  workflow. They can only read.

## Setup (once)

Terraform's [GCS backend page](https://developer.hashicorp.com/terraform/language/backend/gcs)
names only Storage Object Admin. Read access is enough here only because the plan neither locks
nor writes; the first run proves it.

### 1. Google ([Cloud Shell](https://shell.cloud.google.com))

```bash
NUM=$(gcloud storage buckets describe gs://genos-tfstate-stripe-live-496413 --raw --format='value(projectNumber)')
P=$(gcloud projects describe "$NUM" --format='value(projectId)')
SA=stripe-plan@$P.iam.gserviceaccount.com

gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com --project="$P"

gcloud iam service-accounts create stripe-plan --project="$P" --display-name="Stripe plan (read only)"

gcloud iam workload-identity-pools create github --project="$P" --location=global --display-name="GitHub Actions"

# 1286915150 is the id of genos-tech/genos-platform: a name can be reused, an id cannot.
gcloud iam workload-identity-pools providers create-oidc genos-platform \
  --project="$P" --location=global --workload-identity-pool=github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository == 'genos-tech/genos-platform' && assertion.repository_id == '1286915150'"

gcloud iam service-accounts add-iam-policy-binding "$SA" --project="$P" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUM/locations/global/workloadIdentityPools/github/attribute.repository_id/1286915150"

for B in genos-tfstate-stripe-test-496413 genos-tfstate-stripe-live-496413; do
  gcloud storage buckets add-iam-policy-binding "gs://$B" --member="serviceAccount:$SA" --role=roles/storage.objectViewer
done

echo "GCP_STRIPE_PLAN_WIF_PROVIDER=projects/$NUM/locations/global/workloadIdentityPools/github/providers/genos-platform"
echo "GCP_STRIPE_PLAN_SERVICE_ACCOUNT=$SA"
```

If the pool `github` already exists, skip that command. New permissions can take some minutes.

### 2. Stripe: two restricted keys

On the [API keys page](https://dashboard.stripe.com/apikeys), create a restricted key with custom
permissions, named `github-plan`, **Read** on these and nothing else:

- Products
- Prices
- Customer portal
- Webhook Endpoints
- Tax (settings and registrations)

Make one in live mode (`rk_live_…`) and one in the [test mode](https://dashboard.stripe.com/test/apikeys)
that `infra/stripe/envs/test` uses (`rk_test_…`).

### 3. GitHub

On [genos-platform's Actions settings](https://github.com/genos-tech/genos-platform/settings/secrets/actions):

| where | name | value |
| --- | --- | --- |
| Secrets tab | `STRIPE_PLAN_KEY_TEST` | the `rk_test_…` key |
| Secrets tab | `STRIPE_PLAN_KEY_LIVE` | the `rk_live_…` key |
| Variables tab | `GCP_STRIPE_PLAN_WIF_PROVIDER` | the first line the commands printed |
| Variables tab | `GCP_STRIPE_PLAN_SERVICE_ACCOUNT` | the second |

### 4. Prove it

```bash
gh workflow run stripe-plan.yml -R genos-tech/genos-platform --ref main
```

Expect `RESULT stripe-test: clean` and `RESULT stripe-live: clean`. A `Stripe refused the key` line
means a Read permission is missing.

## The daily run

A Claude scheduled task, not a cron trigger: the command in step 4, then read the two `RESULT` lines.
