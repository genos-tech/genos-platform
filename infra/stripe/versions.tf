terraform {
  # 1.11: the provider has write-only arguments (stripe_price.transfer_lookup_key).
  required_version = ">= 1.11.0"

  required_providers {
    stripe = {
      source  = "stripe/stripe"
      version = "0.4.0"
    }
  }

  # Local state OUTSIDE the repo, until the shared encrypted backend is decided:
  #   terraform init -backend-config="path=$HOME/.local/state/genos-stripe/test.tfstate"
  backend "local" {}
}
