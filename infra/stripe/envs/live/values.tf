# LIVE MODE (acct_1TtyczFU6pkueo5H). Stripe object ids are not secrets.
# Read from live Stripe on 2026-12-23 and written as it was there.

locals {
  livemode = true

  products = {
    core = {
      id          = "prod_UwnwmpQ39YgWkG"
      name        = "Genos Core"
      description = "Genos Core plan — essential AI usage limits, message history retention, standard uploads."
      tax_code    = "txcd_10103001"
    }
    pro = {
      id          = "prod_UtrGFVPu1EO0Bh"
      name        = "Genos Pro"
      description = "Genos Pro plan — higher AI usage limits, unlimited message history, larger uploads."
      tax_code    = "txcd_10103001"
    }
    max = {
      id          = "prod_UtrH76m3Jrkp2v"
      name        = "Genos Max"
      description = "Genos Max plan — maximum AI usage limits, unlimited message history, largest uploads."
      tax_code    = "txcd_10103001"
    }
    credit_packs = {
      id          = "prod_V03vAWjorae0Ty"
      name        = "AI credit packs"
      description = "One-off AI credit top-up"
      tax_code    = "txcd_10103001"
    }
  }

  prices = {
    core_jpy       = { id = "price_1TwuKhFU6pkueo5HNon6Olys", product = "core", currency = "jpy", unit_amount = 1200, interval = "month" }
    core_usd       = { id = "price_1TxPxCFU6pkueo5Hnz6JrJTZ", product = "core", currency = "usd", unit_amount = 1000, interval = "month" }
    pro_jpy        = { id = "price_1TwuJuFU6pkueo5HMTXj1Mih", product = "pro", currency = "jpy", unit_amount = 2500, interval = "month" }
    pro_usd        = { id = "price_1TxPwoFU6pkueo5HEPr9x5A6", product = "pro", currency = "usd", unit_amount = 2000, interval = "month" }
    max_jpy        = { id = "price_1TwuJ9FU6pkueo5HaSlrcAjK", product = "max", currency = "jpy", unit_amount = 4900, interval = "month" }
    max_usd        = { id = "price_1TxPwDFU6pkueo5Hy3TpFCwn", product = "max", currency = "usd", unit_amount = 4000, interval = "month" }
    pro_jpy_legacy = { id = "price_1Tu3YGFU6pkueo5HJez2EWny", product = "pro", currency = "jpy", unit_amount = 1200, interval = "month" }
    max_jpy_legacy = { id = "price_1Tu3YhFU6pkueo5HZPb69S4r", product = "max", currency = "jpy", unit_amount = 2500, interval = "month" }
    pack_10_jpy    = { id = "price_1U03ocFU6pkueo5HlkBe9pPA", product = "credit_packs", currency = "jpy", unit_amount = 750, nickname = "10 AI Credits JPY" }
    pack_50_jpy    = { id = "price_1U03oEFU6pkueo5Hn6OEwLVw", product = "credit_packs", currency = "jpy", unit_amount = 3000, nickname = "50 AI Credits JPY" }
    pack_100_jpy   = { id = "price_1U03nxFU6pkueo5HUtP5EP6e", product = "credit_packs", currency = "jpy", unit_amount = 4500, nickname = "100 AI Credits JPY" }
    pack_10_usd    = { id = "price_1U03pNFU6pkueo5HNbpKINxC", product = "credit_packs", currency = "usd", unit_amount = 500, nickname = "10 AI Credits USD" }
    pack_50_usd    = { id = "price_1U03p8FU6pkueo5H2FSk9w5E", product = "credit_packs", currency = "usd", unit_amount = 2000, nickname = "50 AI Credits USD" }
    pack_100_usd   = { id = "price_1U03osFU6pkueo5Hwhec6nwK", product = "credit_packs", currency = "usd", unit_amount = 3000, nickname = "100 AI Credits USD" }
  }

  portal = {
    id                   = "bpc_1Tu3hsFU6pkueo5HklJv3gEf" # the account default
    privacy_policy_url   = "https://genosai.dev/privacy"
    terms_of_service_url = "https://genosai.dev/legal"
    # Test mode has only the first of these.
    downgrade_conditions = ["decreasing_item_amount", "shortening_interval"]
    plans = [
      { product = "core", prices = ["core_jpy", "core_usd"] },
      { product = "pro", prices = ["pro_jpy", "pro_usd"] },
      { product = "max", prices = ["max_jpy", "max_usd"] },
    ]
  }

  # Made by hand in the dashboard and imported, so its signing secret is not in
  # the state. The API also handles checkout.session.async_payment_succeeded,
  # which this endpoint does not send; pack checkout is card-only today.
  webhook = {
    id          = "we_1Tu3dRFU6pkueo5HQwEASkVm"
    url         = "https://api.genosai.dev/api/v2/billing/stripe/webhook/"
    api_version = "2026-06-24.dahlia"
    enabled_events = [
      "checkout.session.completed",
      "customer.subscription.created",
      "customer.subscription.updated",
      "customer.subscription.deleted",
    ]
  }

  # None in live mode either.
  tax_registrations = {}
}
