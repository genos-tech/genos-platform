# `id` is the existing Stripe object to import. Leave it out only for an object
# that does not exist yet: the plan then says "to add".

variable "livemode" {
  description = "Which mode this environment must be in. A plan with the other mode's key fails."
  type        = bool
}

variable "products" {
  type = map(object({
    id          = optional(string)
    name        = string
    description = optional(string)
    tax_code    = optional(string) # null: not set, and NOT checked
  }))
}

variable "prices" {
  type = map(object({
    id           = optional(string)
    product      = string # key in `products`
    currency     = string
    unit_amount  = number
    interval     = optional(string) # null: a one-off price
    nickname     = optional(string)
    tax_behavior = optional(string, "unspecified")
    active       = optional(bool, true)
  }))
}

variable "portal" {
  description = "The customer portal configuration. Null: not managed."
  type = object({
    id                   = optional(string)
    privacy_policy_url   = string
    terms_of_service_url = string
    downgrade_conditions = optional(list(string), ["decreasing_item_amount"]) # list order counts
    plans = list(object({
      product = string       # key in `products`
      prices  = list(string) # keys in `prices`
    }))
  })
}

variable "webhook" {
  description = "Null when the mode has no endpoint. Create it in the dashboard first, then set `id`."
  type = object({
    id             = string
    url            = string
    enabled_events = list(string)
    api_version    = optional(string)
    description    = optional(string)
    status         = optional(string, "enabled")
  })
  default = null
}

variable "tax_registrations" {
  description = "Stripe Tax registrations, by any name. See the resource for the fields."
  type        = any
  default     = {}
}
