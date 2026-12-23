terraform {
  # 1.11: the provider has write-only arguments (stripe_price.transfer_lookup_key).
  required_version = ">= 1.11.0"

  required_providers {
    stripe = {
      source  = "stripe/stripe"
      version = "0.4.0"
    }
  }
}
