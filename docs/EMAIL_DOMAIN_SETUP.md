# Custom Email Domain Setup

How to graduate from Resend's shared `onboarding@resend.dev` test sender to a
real `From:` address on a domain you own, so password-reset and other
transactional emails can reach **any** user (not just the inbox you signed up
to Resend with).

Provider-agnostic where possible; provider-specific recipes for Resend,
SendGrid, Mailgun, and AWS SES at the bottom.

---

## 0. Current state of the codebase

Production sends email via [django-anymail][anymail] with the Resend
backend, configured in [`backend_django/apis/settings.py`](../backend_django/apis/settings.py).
Switching to a different provider is a three-variable change on Railway —
the application code in [`backend_django/origin/services/email.py`](../backend_django/origin/services/email.py)
doesn't care which provider sends the message.

Today's env vars on the `backend-django` service:

```
EMAIL_BACKEND=anymail.backends.resend.EmailBackend
RESEND_API_KEY=re_xxx
DEFAULT_FROM_EMAIL=Genos Support <onboarding@resend.dev>
FRONTEND_BASE_URL=https://genos.up.railway.app
```

`onboarding@resend.dev` is Resend's shared test sender. It works without
any domain setup, but Resend will only deliver mail to the address you
signed up with — useful for self-testing, useless for real users.

---

## 1. The four steps, end to end

| # | Step                                  | Where           | Time     |
| - | ------------------------------------- | --------------- | -------- |
| 1 | Own a domain                          | Registrar       | ~5 min   |
| 2 | Add a sender domain in your provider  | Provider UI     | ~2 min   |
| 3 | Paste DNS records into your DNS host  | DNS console     | ~5 min   |
| 4 | Update Railway env vars               | Railway         | ~1 min   |

You **don't** need to switch DNS hosts, change anything about your existing
site, or buy any add-ons. Email DNS records (SPF / DKIM / DMARC) live
alongside the A / CNAME records that point your domain at Railway — they
don't conflict.

---

## 2. Step 1 — Have a domain

If you already own a domain you want to send from (`genos.app`,
`mycompany.com`, etc.), skip to step 2.

If not, buy one:

| Registrar       | Pricing        | Notes                                          |
| --------------- | -------------- | ---------------------------------------------- |
| **Cloudflare**  | At-cost (~$10) | Cheapest; built-in DNS UI is the simplest      |
| Porkbun         | ~$10–12        | Clean UX, good support                         |
| Namecheap       | ~$12–15        | Mainstream, frequent sales                     |
| Google/Squarespace | ~$12        | Migrated to Squarespace from Google Domains    |

Pick a `.com`/`.app`/`.dev` if available — some email providers and
spam filters score newer TLDs (`.xyz`, `.click`) lower.

The DNS host is wherever you bought the domain by default. You can move
DNS to Cloudflare later if you prefer their UI, but it's not required.

---

## 3. Step 2 — Add a sender domain in your provider

You'll do this in whichever email provider you're using. Walkthroughs
for each are in §6. For Resend specifically:

1. https://resend.com → **Domains** → **Add Domain**
2. Type the domain (e.g. `genos.app`)
3. Choose region (closest to your users)
4. Resend shows you a table of 3 DNS records to add. Keep this tab open.

The records vary slightly by provider but conceptually:

- **SPF** (1 TXT record) — lists which servers may send mail "as" your domain
- **DKIM** (1–3 TXT or CNAME records) — public key used to sign every outgoing message
- **DMARC** (1 TXT record) — policy for receivers when SPF/DKIM fail

§7 has a one-paragraph explainer of each if you want the background. You
don't need to understand them to set them up — copy what the provider
gives you.

---

## 4. Step 3 — Add the DNS records

Open your DNS host's control panel. The UI varies by host but the
underlying records are identical.

### Which DNS host are you on?

If unsure, run:

```bash
dig +short NS yourdomain.com
```

The output (`alice.ns.cloudflare.com`, `dns1.registrar-servers.com`,
etc.) tells you who hosts your DNS.

### Common DNS hosts

#### Cloudflare

1. dash.cloudflare.com → your domain → **DNS** → **Records** → **Add record**
2. For each row your provider gave you:
   - **Type**: TXT (or CNAME if specified)
   - **Name**: exactly what the provider shows (`send`, `resend._domainkey`,
     `_dmarc`). Cloudflare will display it as `send.yourdomain.com` —
     that's correct, don't type the full thing.
   - **Content**: paste the value from the provider, **without** the
     surrounding quotes if Cloudflare adds them automatically
   - **Proxy status**: DNS only (the gray cloud, not orange). Email
     records must NOT be proxied through Cloudflare.
   - **TTL**: Auto

#### Namecheap

1. ap.www.namecheap.com → **Domain List** → **Manage** → **Advanced DNS**
2. **Add New Record** for each:
   - **Type**: TXT Record
   - **Host**: just the prefix (`send`, `resend._domainkey`, `_dmarc`),
     not the full domain. Use `@` if the provider asked for the bare
     domain.
   - **Value**: paste the value
   - **TTL**: Automatic

#### Squarespace / former Google Domains

1. domains.google.com (redirects to Squarespace) → **DNS** → **Custom records**
2. **Add record** per row

#### Route 53 (AWS)

1. console.aws.amazon.com/route53 → **Hosted zones** → your domain → **Create record**
2. Routing policy: Simple. Type: TXT. Value in double quotes.

#### Porkbun

1. porkbun.com → **Domain Management** → your domain → **DNS Records**
2. Type: TXT. Host: the prefix only.

### Common mistakes

- **Including the domain in the "Name" field** — most UIs append the
  domain themselves. If the provider says name = `send`, do NOT type
  `send.yourdomain.com`. You'll end up with a record at
  `send.yourdomain.com.yourdomain.com`, and verification will fail
  silently.
- **Cloudflare proxy on** — orange cloud breaks email records. They
  must be DNS-only (gray cloud).
- **Quotes around the value** — some UIs add quotes automatically,
  others want them included. If verification fails, try the other way.
- **Multiple SPF records** — you can only have ONE `v=spf1` TXT record
  at the apex. If you already have one (e.g. for Google Workspace),
  merge the `include:` directives instead of adding a second record:
  ```
  v=spf1 include:_spf.google.com include:amazonses.com ~all
  ```

---

## 5. Step 4 — Verify in provider, then update Railway

### Verify

Back in your provider's UI, click **Verify**. Propagation usually takes
1–10 minutes, sometimes up to 30 min. You can watch it from a terminal:

```bash
dig +short TXT send.yourdomain.com
dig +short TXT resend._domainkey.yourdomain.com
dig +short TXT _dmarc.yourdomain.com
```

If those return the expected values but the provider still shows
"pending," wait another 5 min — providers cache.

### Update Railway env vars

On Railway, on the `backend-django` service → **Variables**:

```
DEFAULT_FROM_EMAIL=Genos Support <noreply@yourdomain.com>
```

That's the only change. Everything else (`EMAIL_BACKEND`,
`RESEND_API_KEY`) stays as it is.

Redeploy the service. Test the password-reset flow from a brand-new
address that you didn't use to sign up to Resend — it should now
arrive.

---

## 6. Provider-specific walkthroughs

The codebase ships with Resend wired up. To swap providers, see §6.5
for the env-var-only swap. Or buy the cheapest one.

### 6.1 Resend (current)

- Sign up: https://resend.com (free, no credit card)
- Free tier: **3 000 emails/month**, 100/day
- Domains: https://resend.com/domains → **Add Domain**
- DNS records: usually 3 TXT records (SPF, DKIM, DMARC)
- API keys: https://resend.com/api-keys → "Sending access" scope
- Railway env vars:
  ```
  EMAIL_BACKEND=anymail.backends.resend.EmailBackend
  RESEND_API_KEY=re_xxx
  DEFAULT_FROM_EMAIL=Genos Support <noreply@yourdomain.com>
  ```
- Dashboards: per-message logs, bounces, opens — all built in
- Strengths: dead-simple onboarding, modern UI, generous free tier
- Weaknesses: newer (founded 2023); deliverability is good but less
  history than SendGrid

### 6.2 SendGrid

- Sign up: https://signup.sendgrid.com
- Free tier: **100 emails/day** forever
- Domains: Settings → Sender Authentication → **Authenticate Your Domain**
- DNS records: usually 3 CNAME records (SendGrid's "Automated Security"
  flow) + 1 DMARC TXT record
- API keys: Settings → API Keys → "Restricted Access" → enable "Mail Send"
- Railway env vars:
  ```
  EMAIL_BACKEND=anymail.backends.sendgrid.EmailBackend
  SENDGRID_API_KEY=SG.xxx
  DEFAULT_FROM_EMAIL=Genos Support <noreply@yourdomain.com>
  ```
- Strengths: established (Twilio-owned), high deliverability
- Weaknesses: heavier UI, requires more verification hoops, free tier
  is small (100/day vs Resend's 3 000/month)

### 6.3 Mailgun

- Sign up: https://signup.mailgun.com (credit card required, even for free)
- Free tier: **5 000 emails for first 3 months**, then pay-as-you-go ($1/1000)
- Domains: Sending → **Add new domain**
- DNS records: 2 TXT + 2 MX + 1 CNAME (more than Resend/SendGrid)
- Note: pick the **US** or **EU** region carefully — domains can't
  be moved between regions after creation
- Railway env vars:
  ```
  EMAIL_BACKEND=anymail.backends.mailgun.EmailBackend
  MAILGUN_API_KEY=key-xxx
  MAILGUN_SENDER_DOMAIN=yourdomain.com
  DEFAULT_FROM_EMAIL=Genos Support <noreply@yourdomain.com>
  ```
- Strengths: cheap at scale, granular routing rules
- Weaknesses: harder onboarding, more DNS records to add

### 6.4 AWS SES

- Sign up: standard AWS account
- Pricing: **$0.10 per 1 000 emails**. Cheapest at scale.
- Domains: SES console → Verified identities → Create identity → Domain
- DNS records: 3 CNAME (DKIM) + 1 TXT (custom MAIL FROM) + 1 TXT (DMARC)
- IAM: create an IAM user with `AmazonSESFullAccess` (or scoped down)
- **Sandbox catch**: new SES accounts start in sandbox mode — can only
  send to verified addresses. Request production access via SES
  console → Account dashboard → Request production access. Approval
  takes 24h.
- Railway env vars:
  ```
  EMAIL_BACKEND=anymail.backends.amazon_ses.EmailBackend
  ANYMAIL_AMAZON_SES_CLIENT_PARAMS='{"aws_access_key_id":"AKIA...","aws_secret_access_key":"...","region_name":"us-east-1"}'
  DEFAULT_FROM_EMAIL=Genos Support <noreply@yourdomain.com>
  ```
  (or use IAM role / instance metadata in production)
- Strengths: cheapest, very high deliverability
- Weaknesses: sandbox approval delay, AWS IAM complexity

### 6.5 Switching providers later

Because `send_templated_email()` in
[`backend_django/origin/services/email.py`](../backend_django/origin/services/email.py)
goes through Django's standard `EmailMultiAlternatives`, swapping
providers is purely a config change:

1. Install the right anymail extra in
   [`backend_django/Dockerfile`](../backend_django/Dockerfile)
   (`'django-anymail[sendgrid]'`, `[mailgun]`, `[amazon_ses]`, etc.)
2. Change `EMAIL_BACKEND` on Railway to the new anymail backend path
3. Set the provider-specific API key env var
4. Redeploy

No code changes. No template changes. No call-site changes.

---

## 7. Background: what SPF / DKIM / DMARC actually do

Skip this section if you just want to ship.

### SPF — "who's allowed to send for me"

A TXT record at the domain root that lists which IPs / providers may
send mail "from" your domain:

```
v=spf1 include:amazonses.com ~all
```

Receivers (Gmail, Outlook) look up your SPF record, check the IP that
delivered the message, and reject if it's not authorized.

### DKIM — "this message hasn't been tampered with"

Resend (or whatever provider) signs every outgoing message with a
private key. They publish the matching public key as a TXT record
under your domain:

```
resend._domainkey  IN TXT  "v=DKIM1; p=MIGfMA0GCSqGSIb3DQEBAQUA..."
```

Receivers verify the signature. If the message body or headers were
modified in transit, the signature fails and the mail is rejected
or spam-flagged.

### DMARC — "what to do when SPF or DKIM fails"

Your policy:

```
_dmarc  IN TXT  "v=DMARC1; p=none;"
```

- `p=none` — don't enforce; just report (safe default while you
  set up)
- `p=quarantine` — put failing messages in spam
- `p=reject` — drop them entirely

Resend defaults to `p=none`. Once you've been sending cleanly for a
month, you can tighten to `p=quarantine` or `p=reject`.

### Why all three matter

Gmail and Yahoo made SPF + DKIM **mandatory** in early 2024 for
senders sending > 5 000 messages/day, and strongly recommended for
everyone else. Without them, mail from your domain will land in spam
or be rejected outright — regardless of which provider you use.

---

## 8. Troubleshooting

| Symptom                                             | Likely cause                                    |
| --------------------------------------------------- | ----------------------------------------------- |
| Verification stuck on "pending" 30+ min             | DNS record has wrong "Name" (extra `.domain`)   |
| Verification works, emails still don't arrive       | `DEFAULT_FROM_EMAIL` still points at old domain |
| Verification works, emails in spam                  | DMARC `p=none` + new domain reputation — normal for first week |
| `dig` shows record but provider says "missing"      | DNS host serving cached old "doesn't exist" answer — wait |
| Multiple SPF records error                          | Pre-existing SPF (Google Workspace etc.) — merge `include:` directives |
| Provider sends `SMTPAuthenticationError` in logs    | API key revoked, wrong scope, or copy-paste lost the prefix |

To check what receivers see:

```bash
# Send a test, then inspect the headers in the receiving inbox.
# Look for:
#   Authentication-Results: ... spf=pass ... dkim=pass ... dmarc=pass
```

If all three say `pass`, you're set.

---

[anymail]: https://anymail.dev/
