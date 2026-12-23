# Which existing Stripe object each resource stands for. With an empty state,
# `terraform plan` reads them and must say "N to import, 0 to add, 0 to change,
# 0 to destroy". Once they are in the state these blocks do nothing.

import {
  to = stripe_product.core
  id = var.product_id
}

import {
  to = stripe_price.core_jpy
  id = var.price_id
}

import {
  to = stripe_billing_portal_configuration.default
  id = var.portal_configuration_id
}

import {
  for_each = var.webhook_endpoint_id == null ? [] : [var.webhook_endpoint_id]
  to       = stripe_webhook_endpoint.billing[0]
  id       = each.value
}
