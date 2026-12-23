# TEST MODE (acct_1TtyczFU6pkueo5H). Stripe object ids are not secrets.

locals {
  livemode = false

  products = {
    core = {
      id       = "prod_UwoKAd2JK4qDBI"
      name     = "Genos Core"
      tax_code = "txcd_10103001"
    }
    pro = {
      id          = "prod_Uts4OIeDKvAepY"
      name        = "Genos Pro"
      description = "Genos Pro plan — higher AI usage limits, unlimited message history, larger uploads."
    }
    max = {
      id          = "prod_Uts4madlHRdsID"
      name        = "Genos Max"
      description = "Genos Max plan — maximum AI usage limits, unlimited message history, largest uploads."
      tax_code    = "txcd_10103001"
    }
    credit_packs = {
      id          = "prod_V03fNceHunzXOu"
      name        = "AI credit packs"
      description = "One-off AI credit top-ups for Genos"
    }
  }

  prices = {
    core_jpy       = { id = "price_1TwuiBFU6pkueo5HYVYXitlx", product = "core", currency = "jpy", unit_amount = 1200, interval = "month" }
    core_usd       = { id = "price_1TxQ3RFU6pkueo5HldxwBOOS", product = "core", currency = "usd", unit_amount = 1000, interval = "month" }
    pro_jpy        = { id = "price_1TwuhsFU6pkueo5HWiooZkrq", product = "pro", currency = "jpy", unit_amount = 2500, interval = "month" }
    pro_usd        = { id = "price_1TxQ3lFU6pkueo5HxZ69jmv3", product = "pro", currency = "usd", unit_amount = 2000, interval = "month" }
    max_jpy        = { id = "price_1TwuhcFU6pkueo5HrUwgjD1X", product = "max", currency = "jpy", unit_amount = 4900, interval = "month" }
    max_usd        = { id = "price_1TxQ44FU6pkueo5HBGrleuRm", product = "max", currency = "usd", unit_amount = 4000, interval = "month" }
    pro_jpy_legacy = { id = "price_1Tu4KSFU6pkueo5H6wsofjSw", product = "pro", currency = "jpy", unit_amount = 1200, interval = "month" }
    max_jpy_legacy = { id = "price_1Tu4KSFU6pkueo5H0jw9J9kz", product = "max", currency = "jpy", unit_amount = 2500, interval = "month" }
    pack_10_jpy    = { id = "price_1U03YoFU6pkueo5HpvOpfl8h", product = "credit_packs", currency = "jpy", unit_amount = 750, nickname = "pack_10 jpy" }
    pack_50_jpy    = { id = "price_1U03YnFU6pkueo5HJAg3ortb", product = "credit_packs", currency = "jpy", unit_amount = 3000, nickname = "pack_50 jpy" }
    pack_100_jpy   = { id = "price_1U03YnFU6pkueo5HVdRYkq1Q", product = "credit_packs", currency = "jpy", unit_amount = 4500, nickname = "pack_100 jpy" }
    pack_10_usd    = { id = "price_1U03YmFU6pkueo5HKZ5SQHHG", product = "credit_packs", currency = "usd", unit_amount = 500, nickname = "pack_10 usd" }
    pack_50_usd    = { id = "price_1U03YlFU6pkueo5H8qDwUt6c", product = "credit_packs", currency = "usd", unit_amount = 2000, nickname = "pack_50 usd" }
    pack_100_usd   = { id = "price_1U03YlFU6pkueo5HZH2GijqA", product = "credit_packs", currency = "usd", unit_amount = 3000, nickname = "pack_100 usd" }
  }

  portal = {
    id                   = "bpc_1Tu4PnFU6pkueo5HDhvSRV11" # the account default
    privacy_policy_url   = "https://genosai.dev/privacy"
    terms_of_service_url = "https://genosai.dev/legal"
    plans = [
      { product = "core", prices = ["core_jpy", "core_usd"] },
      { product = "pro", prices = ["pro_jpy", "pro_usd"] },
      { product = "max", prices = ["max_jpy", "max_usd"] },
    ]
  }

  # Test mode has no endpoint: local work uses `stripe listen`.
  webhook = null

  # None in test mode.
  tax_registrations = {}
}
