# Genos billing objects in Stripe. The same module serves test and live; the
# values and the state are per environment (../../envs).
#
# Most attributes are "optional + computed" in this provider: one that is LEFT
# OUT of the config (or null) is not checked at all. So every setting we rely on
# is written out, also where it equals Stripe's default.

resource "stripe_product" "this" {
  for_each = var.products

  name        = each.value.name
  active      = true
  description = each.value.description
  tax_code    = each.value.tax_code
  metadata    = {}

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == var.livemode
      error_message = "This object is in the wrong Stripe mode for this environment."
    }
  }
}

resource "stripe_price" "this" {
  for_each = var.prices

  product        = stripe_product.this[each.value.product].id
  currency       = each.value.currency
  unit_amount    = each.value.unit_amount
  nickname       = each.value.nickname
  tax_behavior   = each.value.tax_behavior
  active         = each.value.active
  billing_scheme = "per_unit"
  metadata       = {}

  dynamic "recurring" {
    for_each = each.value.interval == null ? [] : [each.value.interval]
    content {
      interval       = recurring.value
      interval_count = 1
      usage_type     = "licensed"
    }
  }

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == var.livemode
      error_message = "This object is in the wrong Stripe mode for this environment."
    }
  }
}

resource "stripe_billing_portal_configuration" "default" {
  count = var.portal == null ? 0 : 1

  active   = true
  metadata = {}

  business_profile = {
    privacy_policy_url   = var.portal.privacy_policy_url
    terms_of_service_url = var.portal.terms_of_service_url
  }

  features = {
    customer_update = {
      enabled         = true
      allowed_updates = ["name", "email", "address", "phone"]
    }

    invoice_history       = { enabled = true }
    payment_method_update = { enabled = true }

    # Access lasts until the end of the paid period.
    subscription_cancel = {
      enabled            = true
      mode               = "at_period_end"
      proration_behavior = "none"
      cancellation_reason = {
        enabled = true
        options = ["too_expensive", "switched_service", "unused", "other"]
      }
    }

    subscription_pause = { enabled = false }

    subscription_update = {
      enabled                 = true
      billing_cycle_anchor    = "unchanged"
      default_allowed_updates = ["price"]
      proration_behavior      = "always_invoice" # an upgrade is charged now
      trial_update_behavior   = "end_trial"

      # A downgrade waits for the end of the paid period.
      schedule_at_period_end = {
        conditions = [for c in var.portal.downgrade_conditions : { type = c }]
      }

      # List order counts: keep the order Stripe returns.
      products = [for plan in var.portal.plans : {
        product = stripe_product.this[plan.product].id
        prices  = [for key in plan.prices : stripe_price.this[key].id]
        adjustable_quantity = {
          enabled = true
          minimum = 1
        }
      }]
    }
  }

  login_page = { enabled = false }

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == var.livemode
      error_message = "This object is in the wrong Stripe mode for this environment."
    }
  }
}

resource "stripe_webhook_endpoint" "billing" {
  count = var.webhook == null ? 0 : 1

  url            = var.webhook.url
  enabled_events = var.webhook.enabled_events
  api_version    = var.webhook.api_version
  description    = var.webhook.description
  metadata       = {}

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == var.livemode
      error_message = "This object is in the wrong Stripe mode for this environment."
    }

    postcondition {
      condition     = self.status == var.webhook.status
      error_message = "The webhook endpoint is not in the expected status (the provider cannot set it)."
    }
  }
}

# Never planned against a real object yet: neither mode has one (live read
# 2026-12-23).
resource "stripe_tax_registration" "this" {
  for_each = var.tax_registrations

  country         = each.value.country
  country_options = each.value.country_options
  active_from     = each.value.active_from

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == var.livemode
      error_message = "This object is in the wrong Stripe mode for this environment."
    }
  }
}
