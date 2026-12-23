# Same file in envs/test and envs/live. What differs is values.tf and
# backend.gcs.tfbackend. The key comes from STRIPE_API_KEY, never from a file.

terraform {
  required_version = ">= 1.11.0"

  required_providers {
    stripe = {
      source  = "stripe/stripe"
      version = "0.4.0"
    }
  }

  # terraform init -backend-config=backend.gcs.tfbackend
  backend "gcs" {}
}

provider "stripe" {}

module "billing" {
  source = "../../modules/billing"

  livemode          = local.livemode
  products          = local.products
  prices            = local.prices
  portal            = local.portal
  webhook           = local.webhook
  tax_registrations = local.tax_registrations
}
