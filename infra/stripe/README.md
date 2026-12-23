# Stripe in Terraform

The plan products and prices (every currency, the legacy prices, the credit
packs), the customer portal configuration, the webhook endpoint and tax
registrations, with Stripe's official provider
([stripe/stripe](https://github.com/stripe/terraform-provider-stripe), pinned to
0.4.0). Manual setup is described in `SUBSCRIPTION_TIERS.md` section 8
(genos-docs).

```text
modules/billing/   the resources, the same for both modes
envs/test/         test values (values.tf) and test state (backend.gcs.tfbackend)
envs/live/         live values (values.tf) and live state (backend.gcs.tfbackend)
```

`main.tf` and `imports.tf` are identical in both `envs` folders. Change both
together.

**State today (2026-12-23):** both modes are in code and in their buckets, and
both plans say `No changes`. Test: 19 objects in
`genos-tfstate-stripe-test-496413`. Live: 20 objects (4 products, 14 prices, the
portal, the webhook endpoint) in `genos-tfstate-stripe-live-496413`. Neither
mode has a tax registration.

**Never run `terraform apply` or `terraform destroy` without Ken's go.** Every
object in `values.tf` has an `id`, so `imports.tf` imports it: with an empty state
the plan never creates. If a plan says `to add` and you did not add an entry
without an `id` on purpose, stop.

## Plan on pull requests

A pull request that touches this folder shows the plan for test and live, and a destroy or replace
makes it red: [`tools/stripe-plan-guard`](../../tools/stripe-plan-guard/README.md). That page also
has the one-time setup.

## Run a plan

Needs Terraform 1.11 or later (tried with 1.17.3) and, for the bucket, Google
credentials that can use it. The key is read from the environment and never
written here. A key of the wrong mode fails the plan.

```bash
cd infra/stripe/envs/test   # or envs/live
export STRIPE_API_KEY=...   # the mode's key; load it without printing it
terraform init -backend-config=backend.gcs.tfbackend
terraform plan
```

- **Empty state:** `19 to import` in test, `20 to import` in live, and
  `0 to add, 0 to change, 0 to destroy`.
- **After the objects are in the state:** `No changes`. The first apply of an
  import-only plan puts them there; it changes nothing in Stripe, and it needs
  Ken's go like any apply.
- `terraform import` on the command line **does not work here**: it fails with
  `Invalid index`, because the resources use `for_each` with postconditions. Use
  the import blocks.

### Without the bucket

Make `backend_override.tf` in the env folder (git ignores `*_override.tf`), then
`terraform init` without `-backend-config`:

```hcl
terraform {
  backend "local" {
    path = "/a/private/folder/outside/the/repo/test.tfstate"
  }
}
```

## The live key

Plan live with a **restricted key that can only read** Products, Prices, Customer
portal, Webhook Endpoints and Tax. It cannot change Stripe, whatever the plan
says.

## Where live differs from test

Live was written as it was; neither side was changed.

- The live portal also delays a change to a **shorter billing interval** to the
  end of the period (`downgrade_conditions`); test only delays a lower amount.
  All our prices are monthly.
- Live has a webhook endpoint. It does **not** send
  `checkout.session.async_payment_succeeded`, which the API also handles (pack
  checkout is card-only today).
- Test "Genos Pro" has no tax code; every live product has one. Some product
  descriptions and the credit pack price nicknames differ.

## Change something

- **A new price amount is a new price.** Add an entry under a new key and keep
  the old one. Changing `unit_amount` or removing an entry makes the plan fail
  (`prevent_destroy`). Deleting a whole `resource` block is **not** protected.
- **A new object** goes in without an `id`; the plan then says `to add`.
- **A webhook endpoint:** create it in the dashboard, then set `webhook` in
  `values.tf`. One created by Terraform puts its signing secret in the state in
  plain text. An imported one does not.

## Not in code

Not in the provider, or read-only there:

- The account's tax settings (head office, default tax code and behaviour).
- The portal setting `browser_binding` (off).
- A product's default price. It shows in the state and is not managed.
- A webhook endpoint's signing secret, and its status (the module only checks the
  status).

Set by hand and not managed here: API keys, the public business details and
branding, payment methods, customer emails and failed-payment retries. Customers,
subscriptions and invoices never go into Terraform.

Objects in test mode that are left out on purpose:

- Four `MIP-2254 repro ...` products and their USD prices (leftovers of a bug
  reproduction).
- A second `AI credit packs` product, `prod_V03fyAiDRURMMa`, with no price.

## What the plan does not see

- **A setting left out of the config, or set to null, is not checked.** Today in
  test mode that is: the empty product fields (Core has no description, Pro has
  **no tax code**, the credit pack product has none), unit label, statement
  descriptor, URL, marketing features, price nicknames and lookup keys where
  empty, and the portal's headline, default return URL, name and payment method
  configuration.
- **Objects made in the dashboard** that are not in `values.tf`.
- **Prices with several currencies**
  ([issue 64](https://github.com/stripe/terraform-provider-stripe/issues/64)). Ours
  have one currency each; keep it that way.

## Other traps

- **List order counts**, such as the plans in the portal.
- **A webhook endpoint deleted by hand makes the plan fail with a 404**
  ([issue 62](https://github.com/stripe/terraform-provider-stripe/issues/62)). Fix:
  `terraform state rm`, then create or import it again.
- **Tax registrations have never been planned** against a real one: neither mode
  has any. Each entry needs `id`, `country`, `country_options` and `active_from`.
  Tax rates are not used and have no place in the module.

State and plan files are ignored by git. Never commit them, and never a key.
