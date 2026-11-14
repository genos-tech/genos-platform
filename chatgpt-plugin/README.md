# chatgpt-plugin

The package Genos submits to OpenAI's plugin directory so a Genos member can use
their own workspace from ChatGPT (MIP-1109, under MIP-1108). It is a manifest, an
MCP declaration and a build script. There is no app code and no secret in it.

The submission steps, the test cases in prose, the release notes, the reviewer
sample-data spec and what the reviewer sees on the consent page are in
[`genos-docs/operations/CHATGPT_PLUGIN_REVIEW.md`](https://github.com/genos-tech/genos-docs/blob/main/operations/CHATGPT_PLUGIN_REVIEW.md).
**The test cases in `plugin.json` must stay identical to that page.** Change one,
change the other in the same pair of PRs.

## Files

| File | What it is |
| --- | --- |
| `plugin.json` | Root manifest, Agent Plugins format. Listing, review cases and release notes sit under `extensions.com.openai`. |
| `mcp.json` | The one remote server (`streamable-http`) and its OAuth declaration under `extensions["com.openai"].auth` in the server entry. |
| `build-zip.sh` | Validates both files against the limits in OpenAI's docs, copies the icon in, and writes the ZIP to `dist/` (ignored by git). |

Run it from a checkout where `genos-frontend` is a sibling directory:

```
cd chatgpt-plugin
./build-zip.sh                       # or ./build-zip.sh <path to genos-frontend> <output dir>
```

The icon is `genos-frontend/public/icons/icon-512.png` (512 by 512, square, with
transparency). It is copied, not generated or resized, and is not stored in this
repo. `genos-logo.png` was not used: it is 200 by 191, and OpenAI requires a
square icon.

## Not ready to upload yet

The script prints `NOT READY` until the terms page exists (it cannot check: every path answers 200):

1. **`termsOfServiceURL` points at a page that does not exist yet.** (`supportURL` is
   `https://genosai.dev/support`, built in genos-frontend #712 and accepted by Ken
   on 2026-11-07.)
   `https://genosai.dev/terms` answers HTTP 200, but only because the frontend's
   `serve.json` rewrites every path to `index.html`; the app has no `/terms`
   route, so the visitor sees the not-found page. `legal/TERMS_OF_SERVICE_DRAFT.md`
   in genos-docs is a draft marked not for publication before counsel reviews it.
   The URL is kept because that draft names `/terms` as its home. The portal
   fetches these URLs, so publish the page first.
   The page itself is built in genos-frontend (`src/lp/TermsPage.tsx`, text in
   `src/lp/termsContent.ts`) behind the build flag `VITE_SHOW_TERMS_PAGE`, off until
   counsel's text is in. `build-zip.sh` checks that the four listing URLs are exactly
   `https://genosai.dev`, `/support`, `/privacy` and `/terms` (not `/legal`).
2. Prerequisites outside this repo are in the docs page's checklist: the
   domain-verification route (genos-api #636) must be merged and set, OAuth must be
   switched on, and the live ChatGPT check (MIP-1080) must have run.

## What is declared, and why

- **Name and display name** `genos` and `Genos`. OpenAI forbids appending "MCP" or
  "Plugin". `name` satisfies both rules the docs state (lowercase letters, digits
  and single hyphens; ASCII letters, digits, `_` and `-`).
- **Category** `Productivity`, one of the thirteen titles the submission errors
  page lists.
- **Listing copy** does not mention prices or plan names: the guidelines forbid
  advertising pricing or subscriptions. The plan requirement is stated as a
  limitation ("a Genos account whose plan includes connected apps").
- **OAuth** uses dynamic client registration (`client.mode` of `dcr`). Genos has
  client metadata documents switched off by default (`MCP_OAUTH_CIMD_ENABLED`, see
  `MCP_OAUTH.md` section 5.6), and OpenAI documents that its CIMD preference falls
  back to DCR, so `dcr` states what will happen. No endpoint overrides: Genos's
  discovery documents supply authorize, token and registration.
- **Scopes.** `baseScopes` lists the three Genos scopes, so ChatGPT always asks for
  all three. That is deliberate: Genos shows the "Allow deleting" box only when
  `mcp:destructive` was requested, and the member's box starts unticked, so
  asking costs nobody anything. Without it a ChatGPT user could never turn
  deleting on. Whatever ChatGPT really sends decides this; see the list below.
- **`oidcEnabled` is false.** Genos advertises no OpenID scopes and refuses a
  request that names a scope it does not know (`invalid_scope`; MCP_OAUTH.md
  section 6). This keeps ChatGPT from adding `openid`, `email` or `profile`.
- **No `headers`, no `apps`, no `hooks`, no `onboardingSkill`, no `id`.** OpenAI
  rejects non-empty server headers, and ZIPs with `apps` or hooks cannot be
  submitted. The skill is optional and none is written.
- **`demo_recording_url` and `countries` are left out.** Omitting them keeps
  whatever the portal holds. The demo video is recorded later (Ken) and its URL
  goes into the portal, or into `plugin.json` before the ZIP is built.
- **Credentials are never in the package.** The ZIP rejects reviewer credentials and
  reviewer instructions; they go in the portal's Review details form.

## Unverified

Read on OpenAI's own pages on 2026-11-07 (the submission, package, guidelines,
reference and submission-errors pages and the two JSON Schemas on
agent-plugins.org) unless listed here. These are not confirmed and no live
connection has been made:

- **`extensions` inside a server entry.** OpenAI's package guide puts the auth
  object there. The published `mcp.schema.json` (Agent Plugins 1.0.0) gives a
  streamable-http server only `type`, `url` and `headers`, with additional
  properties refused. A validator run strictly against the declared `$schema`
  would reject this file. The docs' example is followed; whether the portal
  accepts it is only known on upload.
- **What ChatGPT sends.** Whether it honors `baseScopes` and `oidcEnabled`, which
  scopes arrive (including `offline_access` and the OpenID ones), and the redirect
  and registration it uses. Genos refuses a scope it does not know. This is
  MIP-1080.
- **Negative cases.** The docs list `description` and `prompt` as the fields of a
  negative case. The expected refusal is written into `description` because no
  other field is documented for it.
- **`tools_triggered`** is documented as a string. The documented examples are
  comma-separated names; the fifth positive case uses a sentence. Whether the review
  tooling parses it is unknown.
- **Annotation justifications.** The guidelines say they are no longer required;
  the submission-errors page still lists `justification_required`. Where the
  justification would be entered is not documented.
- **A write confirmation.** Whether and how ChatGPT asks before running a tool whose
  `readOnlyHint` is false. The review cases say "after any confirmation".
- **Whether the connection that scans the server sees every tool.** Genos lists
  tools by what the connection was allowed (reads only, or with changes, or with
  deleting). New tools stay unavailable until approved, per the docs. See the docs
  page checklist.
- **Whether a Free-plan member can reach the consent page's plan notice** from
  ChatGPT at all, and how ChatGPT shows Genos's refusal.
