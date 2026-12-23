# LIVE MODE. Placeholders only: MIP-3455 reads the live objects and fills them
# in, in the shape of ../test/values.tf. Empty, this folder manages nothing.

locals {
  livemode = true

  # core, pro, max, credit_packs
  products = {}

  # <plan>_<currency>, <plan>_<currency>_legacy, pack_<size>_<currency>
  prices = {}

  # { id, privacy_policy_url, terms_of_service_url, plans }
  portal = null

  # { id, url, enabled_events, api_version, description }
  # The API handles checkout.session.completed,
  # checkout.session.async_payment_succeeded and
  # customer.subscription.created / updated / deleted.
  webhook = null

  tax_registrations = {}
}
