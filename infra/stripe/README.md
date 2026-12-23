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
envs/live/         live values: empty placeholders until MIP-3455
```

`main.tf` and `imports.tf` are identical in both `envs` folders. Change both
together.

**State today:** test mode is in `genos-tfstate-stripe-test-496413` (moved there on
2026-12-23; the plan against it says `No changes`).
`genos-tfstate-stripe-live-496413` exists and is empty: live values and the live
state come with MIP-3455.

**Never run `terraform apply` or `terraform destroy` without Ken's go.** Every
object in `values.tf` has an `id`, so `imports.tf` imports it: with an empty state
the plan never creates. If a plan says `to add` and you did not add an entry
without an `id` on purpose, stop.

## Run a plan

Needs Terraform 1.11 or later (tried with 1.17.3) and, for the bucket, Google
credentials that can use it. The key is read from the environment and never
written here. A key of the wrong mode fails the plan.

```bash
cd infra/stripe/envs/test
export STRIPE_API_KEY=...   # sk_test_ or rk_test_; load it without printing it
terraform init -backend-config=backend.gcs.tfbackend
terraform plan
```

- **Empty state:** `19 to import, 0 to add, 0 to change, 0 to destroy`.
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
- **Tax registrations have never been planned** against a real one: test mode has
  none. Each entry needs `id`, `country`, `country_options` and `active_from`.
  Tax rates are not used and have no place in the module.

State and plan files are ignored by git. Never commit them, and never a key.
