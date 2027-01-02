# chatgpt-plugin

The package Genos submits to OpenAI's plugin directory so a Genos member can use
their own workspace from ChatGPT (MIP-1109, under MIP-1108). It is a manifest, an
MCP declaration, the skills staging and a build script. There is no app code and no secret in it.

The submission steps, the test cases in prose, the release notes, the reviewer
sample-data spec and what the reviewer sees on the consent page are in
[`genos-docs/operations/CHATGPT_PLUGIN_REVIEW.md`](https://github.com/genos-tech/genos-docs/blob/main/operations/CHATGPT_PLUGIN_REVIEW.md).
**The test cases and listing text in `plugin.json` are the current ones** (2027-01-02: run against
launch-plan sample data on a local stack). The older cases in that docs page predate the core URL and
the launch-plan seed; the "ChatGPT submission package checked on 2027-01-02" note on MIP-1108 has the
submission steps that match this file.

## Files

| File | What it is |
| --- | --- |
| `plugin.json` | Root manifest, Agent Plugins format. Listing, review cases and release notes sit under `extensions.com.openai`. |
| `mcp.json` | The one remote server (`streamable-http`) and its OAuth declaration under `extensions["com.openai"].auth` in the server entry. |
| `stage_skills.py` | Copies the 15 general skills (the `SKILLS` list) from genos-docs into `skills/`, generates `genos-rules` from the core-rules block, rewrites `/genos:<name>` to "the <name> skill", and fails on Claude-only wording or on a tool that is not on the core endpoint. |
| `overrides/setup/` | The ChatGPT version of `setup` (the Claude one is about Claude's memory files). |
| `build-zip.sh` | Validates both files against the limits in OpenAI's docs, copies the icon in, and writes the ZIP to `dist/` (ignored by git). |

Run it from a checkout where `genos-frontend`, `genos-docs` and `genos-api` are sibling directories
(or give their paths), at the versions that are deployed. The three skill tools must be on the core
endpoint in that genos-api.

```
cd chatgpt-plugin
./build-zip.sh                       # or ./build-zip.sh <frontend> <output dir> <genos-docs> <genos-api>
```

The icon is `genos-frontend/public/icons/icon-512.png` (512 by 512, square, with
transparency). It is copied, not generated or resized, and is not stored in this
repo. `genos-logo.png` was not used: it is 200 by 191, and OpenAI requires a
square icon.

## Before upload

`build-zip.sh` checks that the four listing URLs are exactly `https://genosai.dev`,
`/support`, `/privacy` and `/terms` (not `/legal`). It cannot check that the pages
answer with real content: every path answers HTTP 200 (the frontend's `serve.json`
rewrites every path to `index.html`), so someone has to open each URL.

1. **Terms page: live.** `https://genosai.dev/terms` renders the interim Terms of
   Service v1 in Japanese (operative) and English, checked in a headless browser on
   2026-11-21 at 390 and 1440 px. It is built in genos-frontend (`src/lp/TermsPage.tsx`,
   text in `src/lp/termsContent.ts`) and is on in production through
   `VITE_SHOW_TERMS_PAGE`. Counsel reviews the full terms at the first paying user, so
   the text may change before a listing goes in.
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
  advertising pricing or subscriptions. The listing says "Requires a Genos account." (the wording
  approved on 2026-11-22). Connecting also needs a plan that includes connected apps, which the
  listing does not say; the consent page does.
- **OAuth** uses dynamic client registration (`client.mode` of `dcr`). Genos has
  client metadata documents switched off by default (`MCP_OAUTH_CIMD_ENABLED`, see
  `MCP_OAUTH.md` section 5.6), and OpenAI documents that its CIMD preference falls
  back to DCR, so `dcr` states what will happen. `authorizationUrl`, `tokenUrl` and
  `registrationUrl` are written out although Genos's discovery documents give the same three: OpenAI
  requires them in the file with DCR (`mcp_auth_incomplete` without them, read 2027-01-02).
  `build-zip.sh` fails when one is missing or differs.
- **Scopes.** `baseScopes` is `mcp:read` and `mcp:write` only (2026-11-22). The core server lists its
  delete tools only to a connection that was given the delete permission (`mcp:destructive`); the
  listing does not ask for it. Genos still lists all three in `scopes_supported`.
- **Developer name** (`developerName`, `author.name`) is the publisher's verified name (2026-11-22):
  it has to match the identity verified in OpenAI's portal.
- **`oidcEnabled` is false.** Genos advertises no OpenID scopes and refuses a
  request that names a scope it does not know (`invalid_scope`; MCP_OAUTH.md
  section 6). This keeps ChatGPT from adding `openid`, `email` or `profile`.
- **No `headers`, no `apps`, no `hooks`, no `onboardingSkill`, no `id`.** OpenAI
  rejects non-empty server headers, and ZIPs with `apps` or hooks cannot be
  submitted. `onboardingSkill` is optional and left out.
- **No `skills` field.** A portable package's `skills/` folder is found by itself
  (OpenAI's package and submission pages, read 2026-12-05).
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
