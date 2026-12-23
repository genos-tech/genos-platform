# Same file in envs/test and envs/live. Ties every object in values.tf to the
# existing Stripe object, so a plan with an empty state imports and never
# creates. Once the objects are in the state these blocks do nothing.

import {
  for_each = { for k, v in local.products : k => v.id if try(v.id, null) != null }
  to       = module.billing.stripe_product.this[each.key]
  id       = each.value
}

import {
  for_each = { for k, v in local.prices : k => v.id if try(v.id, null) != null }
  to       = module.billing.stripe_price.this[each.key]
  id       = each.value
}

import {
  for_each = local.portal == null ? [] : [for id in [try(local.portal.id, null)] : id if id != null]
  to       = module.billing.stripe_billing_portal_configuration.default[0]
  id       = each.value
}

import {
  for_each = local.webhook == null ? [] : [local.webhook.id]
  to       = module.billing.stripe_webhook_endpoint.billing[0]
  id       = each.value
}

import {
  for_each = { for k, v in local.tax_registrations : k => v.id }
  to       = module.billing.stripe_tax_registration.this[each.key]
  id       = each.value
}
