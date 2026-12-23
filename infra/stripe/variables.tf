# Stripe object ids are not secrets. The defaults are the TEST-MODE objects of
# acct_1TtyczFU6pkueo5H; live gets its own values and its own state later.

variable "product_id" {
  description = "Product to manage (test mode: Genos Core)."
  type        = string
  default     = "prod_UwoKAd2JK4qDBI"
}

variable "price_id" {
  description = "Price to manage (test mode: Core, JPY 1,200 a month)."
  type        = string
  default     = "price_1TwuiBFU6pkueo5HYVYXitlx"
}

variable "portal_configuration_id" {
  description = "Customer portal configuration to manage (the account default)."
  type        = string
  default     = "bpc_1Tu4PnFU6pkueo5HDhvSRV11"
}

variable "webhook_endpoint_id" {
  description = "Webhook endpoint to manage. Null when the mode has none (test mode uses `stripe listen`)."
  type        = string
  default     = null
}

variable "webhook_url" {
  description = "URL of the webhook endpoint. Used only when webhook_endpoint_id is set."
  type        = string
  default     = "https://example.com/genos-terraform-trial"
}

variable "portal_products" {
  description = "Plans offered in the portal, in the order Stripe returns them. The order matters: the provider compares lists."
  type = list(object({
    product = string
    prices  = list(string)
  }))
  default = [
    { # Core: JPY, USD
      product = "prod_UwoKAd2JK4qDBI"
      prices  = ["price_1TwuiBFU6pkueo5HYVYXitlx", "price_1TxQ3RFU6pkueo5HldxwBOOS"]
    },
    { # Pro: JPY, USD
      product = "prod_Uts4OIeDKvAepY"
      prices  = ["price_1TwuhsFU6pkueo5HWiooZkrq", "price_1TxQ3lFU6pkueo5HxZ69jmv3"]
    },
    { # Max: JPY, USD
      product = "prod_Uts4madlHRdsID"
      prices  = ["price_1TwuhcFU6pkueo5HrUwgjD1X", "price_1TxQ44FU6pkueo5HBGrleuRm"]
    },
  ]
}
