# Stripe in Terraform (trial, test mode only)

One product, one price, the customer portal configuration and one webhook
endpoint, described with Stripe's official provider
([stripe/stripe](https://github.com/stripe/terraform-provider-stripe), pinned to
0.4.0). The trial shows whether the provider can hold our setup. The full import
is a later task. Setup by hand is still described in `SUBSCRIPTION_TIERS.md`
section 8 (genos-docs).

**Never run `terraform apply` or `terraform destroy` here.** Only `import` and
`plan`. There is no shared state yet, so an apply from a second checkout would work
from its own, separate state. As a second safety, `imports.tf` ties every resource
to its existing object: with an empty state the plan imports and never creates. If a
plan ever says `to add`, stop. Applying starts only after the state backend exists,
and each apply needs Ken's go.

## Run a plan

Needs Terraform 1.11 or later (tried with 1.17.3). The key must start with
`sk_test_` or `rk_test_`; it is read from the environment and never written here.

```bash
cd infra/stripe
export STRIPE_API_KEY=...   # the test key; load it without printing it
umask 077
mkdir -p ~/.local/state/genos-stripe
terraform init -backend-config="path=$HOME/.local/state/genos-stripe/test.tfstate"
terraform plan
```

- **Empty state:** the plan must say `3 to import, 0 to add, 0 to change, 0 to destroy`.
- **To fill the state without an apply**, import each object (this only reads Stripe):

  ```bash
  terraform import stripe_product.core prod_UwoKAd2JK4qDBI
  terraform import stripe_price.core_jpy price_1TwuiBFU6pkueo5HYVYXitlx
  terraform import stripe_billing_portal_configuration.default bpc_1Tu4PnFU6pkueo5HDhvSRV11
  ```

  After that the plan must say `No changes`.
- **Webhook endpoint:** test mode has none (local work uses `stripe listen`), so it
  is off by default. With one, pass `-var webhook_endpoint_id=we_...` and
  `-var webhook_url=https://...` to every command.

## What to know before changing anything

- **A setting left out of the config is not checked.** Most attributes are
  "optional and computed": without `schedule_at_period_end` in the file, the plan
  says `No changes` whatever Stripe holds. Write out every setting we rely on.
- **Portal settings this version cannot see:** `browser_binding`.
- **A price amount cannot be edited.** Terraform plans a new price and removes the
  old one; `prevent_destroy` stops that. Add a new price resource instead.
- **Prices with several currencies are not tracked**
  ([issue 64](https://github.com/stripe/terraform-provider-stripe/issues/64)). Ours
  have one currency each; keep it that way.
- **List order counts**, such as the plans in the portal.
- **A webhook endpoint deleted by hand makes the plan fail with a 404**
  ([issue 62](https://github.com/stripe/terraform-provider-stripe/issues/62)). Fix:
  `terraform state rm`, then create or import it again.
- **A webhook created by Terraform puts its signing secret in the state in plain
  text.** An imported one does not (Stripe returns it only at creation). So:
  create webhooks in the dashboard, then import them.
- **Webhook events:** `main.tf` lists the four from the runbook. The API also
  handles `checkout.session.async_payment_succeeded`; compare with the live endpoint
  before importing it.
- **Tax:** registrations, tax rates and product tax codes have resources. The
  account's tax settings (head office, default tax code and behaviour) do not and
  stay in the dashboard.

State and plan files are ignored by git. Never commit them, and never a key.
