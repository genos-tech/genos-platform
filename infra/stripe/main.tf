# Trial of Stripe's official provider: one object of each type we need.
#
# Nothing here is applied. The objects already exist in Stripe; they are read
# into state with `terraform import` (see README.md) and checked with
# `terraform plan`. The key comes from STRIPE_API_KEY, never from a file here.
#
# Most attributes are "optional + computed" in this provider: one that is LEFT
# OUT of the config is not checked at all. So every setting we rely on is
# written out, also where it equals Stripe's default.

provider "stripe" {}

resource "stripe_product" "core" {
  name     = "Genos Core"
  active   = true
  tax_code = "txcd_10103001" # SaaS, business use

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == false
      error_message = "This is a live-mode object. This folder is test mode only."
    }
  }
}

resource "stripe_price" "core_jpy" {
  product      = stripe_product.core.id
  currency     = "jpy"
  unit_amount  = 1200
  active       = true
  tax_behavior = "unspecified"

  recurring {
    interval       = "month"
    interval_count = 1
    usage_type     = "licensed"
  }

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == false
      error_message = "This is a live-mode object. This folder is test mode only."
    }
  }
}

resource "stripe_billing_portal_configuration" "default" {
  active = true

  business_profile = {
    privacy_policy_url   = "https://genosai.dev/privacy"
    terms_of_service_url = "https://genosai.dev/legal"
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
        conditions = [{ type = "decreasing_item_amount" }]
      }

      products = [for p in var.portal_products : {
        product = p.product
        prices  = p.prices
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
      condition     = self.livemode == false
      error_message = "This is a live-mode object. This folder is test mode only."
    }
  }
}

resource "stripe_webhook_endpoint" "billing" {
  count = var.webhook_endpoint_id == null ? 0 : 1

  url = var.webhook_url

  # The events SUBSCRIPTION_TIERS.md section 8 (genos-docs) lists.
  enabled_events = [
    "checkout.session.completed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
  ]

  lifecycle {
    prevent_destroy = true

    postcondition {
      condition     = self.livemode == false
      error_message = "This is a live-mode object. This folder is test mode only."
    }
  }
}
