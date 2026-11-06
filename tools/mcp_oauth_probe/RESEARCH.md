# MIP-1076 desk research: how clients connect to an OAuth-protected MCP server

Read 2026-11-06. Every finding is labeled:

- **DOCUMENTED**: read directly on the primary source (URL given).
- **REPORTED**: a blog, forum post, or a search tool's summary of a page I could not open myself.
- **UNKNOWN**: not stated anywhere I could read. Only a live run of the probe answers it.

Nothing here has been run against a real client yet. That is the point of the probe.

## 1. The MCP authorization spec, 2025-11-25 and 2026-07-28

Sources: [2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization),
[2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization),
[2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog). Both read in full.

| Topic | What the spec says | Label |
| --- | --- | --- |
| Protected resource metadata (RFC 9728) | Server MUST implement it, and MUST either answer 401 with `WWW-Authenticate: Bearer resource_metadata="…"` or serve the well-known URI. Clients MUST support both and, without the header, MUST probe `/.well-known/oauth-protected-resource/<mcp path>` then `/.well-known/oauth-protected-resource`. The header became **optional** in 2025-11-25 (SEP-985). | DOCUMENTED |
| AS discovery | Client MUST try, for an issuer without a path: `/.well-known/oauth-authorization-server`, then `/.well-known/openid-configuration`. With a path: three ordered forms (RFC 8414 path insertion, OIDC path insertion, OIDC path appending). | DOCUMENTED |
| Client registration priority | Pre-registered, then **CIMD** (if the AS advertises `client_id_metadata_document_supported`), then **DCR** (if `registration_endpoint`), then prompt the user. | DOCUMENTED |
| CIMD | SHOULD, for clients and servers. `client_id` is an https URL **with a path**; the document MUST contain `client_id`, `client_name`, `redirect_uris`; the AS MUST check `client_id` equals the URL and the redirect URI is in the document, and SHOULD follow the SSRF guidance. | DOCUMENTED |
| DCR | 2025-11-25: MAY, "for backwards compatibility". **2026-07-28: "deprecated and retained for backwards compatibility"**. So the earlier conflicting search results are both right, for different revisions. | DOCUMENTED |
| PKCE | Clients MUST use S256 and MUST refuse to proceed when `code_challenge_methods_supported` is absent from the AS metadata. | DOCUMENTED |
| `resource` (RFC 8707) | Clients MUST send it on **both** the authorization and token requests, whether or not the AS supports it; the canonical MCP server URI. The MCP server MUST validate the token was issued for it. | DOCUMENTED |
| Refresh | AS MUST rotate refresh tokens for public clients. 2026-07-28: client MAY add `offline_access` to the scope when the AS lists it in `scopes_supported`; servers SHOULD NOT put it in their own challenge; clients MUST NOT assume a refresh token is issued. | DOCUMENTED |
| Redirects | Exact match against registered values; HTTPS or localhost only. | DOCUMENTED |
| Scope errors | 403 + `WWW-Authenticate: Bearer error="insufficient_scope", scope="…", resource_metadata="…"`. 2026-07-28: client computes the union of previous and challenged scopes. | DOCUMENTED |
| **New in 2026-07-28** | RFC 9207 `iss`: client records the issuer before redirecting and MUST compare a present `iss` to it; an AS that sends `iss` MUST advertise `authorization_response_iss_parameter_supported: true`; if advertised and absent, client MUST reject. A future revision is expected to make `iss` a MUST. | DOCUMENTED |

**What this means for Genos:** both eras are in play, so the OAuth server must serve the `resource_metadata` header AND the well-known fallback, CIMD AND DCR, an exact `resource` audience check, rotating refresh tokens, and `iss` on every authorization response (including errors).

## 2. Claude (claude.ai web, Claude Desktop, mobile, Cowork, Claude Code)

Sources: [Authentication for connectors](https://claude.com/docs/connectors/building/authentication),
[Add a connector that isn't in the directory](https://claude.com/docs/connectors/custom/remote-mcp). Both read in full.

| Question | Finding | Label |
| --- | --- | --- |
| Registration methods | `oauth_dcr` and `oauth_cimd`, both supported by default; also Anthropic-held client credentials and user-entered ones. | DOCUMENTED |
| DCR or CIMD when both are offered | Claude "normally" uses CIMD **only when** the AS metadata advertises `client_id_metadata_document_supported: true` **and** `"none"` in `token_endpoint_auth_methods_supported`; otherwise it falls back to DCR. In the add-connector dialog the user picks: "Use Claude's published identity" (CIMD, recommended), "Register automatically" (DCR), or "Use your own OAuth client". | DOCUMENTED |
| Redirect URI | Web, Desktop, mobile and Cowork share **one** fixed callback: `https://claude.ai/api/mcp/auth_callback`. Claude Code uses a loopback redirect on a changing port; its CIMD declares both `http://localhost/callback` and `http://127.0.0.1/callback`, so match both ignoring the port. | DOCUMENTED |
| PKCE | `S256` on every authorization request. | DOCUMENTED |
| 401 handling | A `401` is **required** to start sign-in; a `WWW-Authenticate` header on a `200` is ignored. With `resource_metadata`, Claude follows it (any HTTPS location). Without it, Claude probes `/.well-known/oauth-protected-resource/<path>` then the root. | DOCUMENTED |
| Metadata details | The document's `resource` must equal the MCP URL **exactly as the user typed it**. Only the **first** entry of `authorization_servers` is used. | DOCUMENTED |
| Scopes and refresh | Uses the challenge's `scope`, else `scopes_supported`; **appends `offline_access` when the AS lists it**. Refreshes reactively on a 401 and proactively up to 5 minutes before expiry. Wants `invalid_grant` on a dead refresh token, and **rotation for public clients**. | DOCUMENTED |
| Token endpoint | Must accept `application/x-www-form-urlencoded`. DCR (`/register`) is JSON. Discovery, registration and token endpoints get **10 s**, refresh **30 s**. | DOCUMENTED |
| Egress | Anthropic's traffic comes from `160.79.104.0/21`. | DOCUMENTED |
| Unsupported | `client_credentials` (machine to machine). Authentication settings of a custom connector cannot be edited: remove and re-add. | DOCUMENTED |
| Who can add one | Free (one connector), Pro, Max, Ultra, Team, Enterprise. On Team/Enterprise an Owner adds it (or an Enterprise custom role). Path: Customize > Connectors > Add custom connector (Team/Enterprise: Organization settings > Connectors > Add > Custom > Web). | DOCUMENTED |
| Does it send `resource`? | The spec says it MUST. Anthropic's page implies it (a Microsoft Entra note says the token request fails with `AADSTS9010010` unless the MCP URL is registered as an Application ID URI, which only happens if `resource` is sent). It never says so directly. | UNKNOWN: probe answers it |
| User-Agent, `Origin`, protocol version header | Not stated. | UNKNOWN |
| Does Desktop behave like the web app? | Documented as sharing the callback and infrastructure; its own headers are not stated. | UNKNOWN |

## 3. ChatGPT

Sources: [Authentication (plugins)](https://developers.openai.com/plugins/build/auth),
[Add custom MCP server](https://developers.openai.com/api/docs/guides/custom-mcp-server),
[Build an MCP server](https://developers.openai.com/plugins/build/mcp-server). Read in full.
The help-center article ([Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461-developer-mode-and-mcp-apps-in-chatgpt))
returned **403** to me, so everything from it below is REPORTED, as relayed by a search tool.

| Question | Finding | Label |
| --- | --- | --- |
| Registration | **CIMD preferred**: stable document `https://chatgpt.com/oauth/client.json`, or `https://chatgpt.com/oauth/{callback_id}/client.json` when issuer-identification is not met. **DCR** supported (registers once per connection). Predefined clients listed, no details. The plugin builder can choose DCR even when CIMD is available. | DOCUMENTED |
| Redirect URI | Stable `https://chatgpt.com/connector_platform_oauth_redirect` **when the server meets issuer-identification requirements**; otherwise `https://chatgpt.com/connector/oauth/{callback_id}`. | DOCUMENTED |
| Issuer identification | Set `authorization_response_iss_parameter_supported: true` **only if every authorization response, errors included, returns an `iss` exactly equal to the metadata `issuer`**, and the same string is in `authorization_servers`. | DOCUMENTED |
| PKCE | Authorization code + S256; unsupported if `code_challenge_methods_supported` is missing or lacks S256. | DOCUMENTED |
| `resource` | Sent on **both** authorization and token requests; the AS should copy it into the token's `aud`. | DOCUMENTED |
| Token endpoint auth | CIMD: `none` or `private_key_jwt` (prefers the legacy singular `token_endpoint_auth_method` if present). Others: `none`, `client_secret_post`, `client_secret_basic`. Machine-to-machine grants not supported. | DOCUMENTED |
| Scopes | Uses `scopes_supported` to describe permissions; requests OIDC scopes (`openid`, `email`, `profile`) by default **if advertised**. | DOCUMENTED |
| Refresh / `offline_access` | The auth page says only that tokens "can expire or rotate normally". The help center, as relayed, advises requesting `offline_access` or users may have to re-authenticate. | DOCUMENTED (page is silent) / REPORTED |
| Client identity | An OpenAI-managed **mTLS client certificate** (SAN `mtls.prod.connectors.openai.com`); egress IP ranges published on a separate page. | DOCUMENTED |
| Transport | Streamable HTTP (SSE also named on the add-server page). Server `instructions`: keep the first 512 characters self-contained. | DOCUMENTED |
| Tool annotations | A tool without `readOnlyHint` is treated as a **write** action and asks for confirmation by default. | DOCUMENTED |
| Where to add one | chatgpt.com/plugins > **+** > Add custom MCP server > name, URL (or a Secure MCP Tunnel) > authentication > risk warning > Create as a plugin > Install. "Developer mode" is **no longer a separate toggle** in this flow. | DOCUMENTED (page) |
| Which plans | Business and Enterprise/Edu: custom MCP servers with read **and write**. **Pro: read/fetch only.** Plus: not addressed. Older forum posts say Pro and Plus need Developer Mode and conflict with each other. | REPORTED |
| User-Agent, `Origin`, MCP protocol version | Not stated. The docs link only the 2025-06-18 lifecycle page. | UNKNOWN |
| 401 without `resource_metadata` | The page says return the header "so ChatGPT can find the metadata URL even if it hasn't seen it before". Whether it also falls back to the well-known path is not stated. | UNKNOWN |
| Does it validate `iss`? | Implied by the redirect rule above; not stated. | UNKNOWN |

## 4. What only a live run can answer

These are exactly the columns of the table in the README. The probe records each.

1. Registration method actually used when **both** CIMD and DCR are offered (Claude's UI offers a choice; ChatGPT's builder does).
2. The redirect URI each client sends, for each surface (claude.ai, Desktop, ChatGPT).
3. `Origin`, `User-Agent`, `MCP-Protocol-Version` and the `initialize` version each client uses.
4. Whether `resource` is sent, on authorize and on token, and its exact value (trailing slash or not).
5. Whether the client follows `resource_metadata`, or goes straight to the well-known paths, and in which order it tries the AS metadata URLs.
6. Whether it falls back to the well-known paths when the 401 has **no** `resource_metadata` (`--no-resource-metadata-header`).
7. Whether and when it uses the refresh token (the probe's access tokens last 120 s so this happens in the test).
8. Token-endpoint client authentication used (`none`, `private_key_jwt`, ...) and the `Content-Type`.
9. Whether it validates `iss`.
10. Whether a ChatGPT Pro/Plus account can run a write tool (`probe_write` is deliberately not marked read-only).
11. Which scopes it requests, and whether it asks for `offline_access`.

## 5. The library question

**Recommendation: `django-oauth-toolkit` (DOT) 3.4.1, pinned, with the settings listed below. Do not hand-roll.** DOT *can* do everything we need, but most of its security-relevant behaviour is **opt-in** (see point 4): "supported" is not "on".

Current state of genos-api (read on `main`):

- Django `5.2.18`, DRF `3.18.3`, `djangorestframework-simplejwt 5.5.1`, Python 3.11. No OAuth library installed.
- The public API and MCP accept **API keys only**: `PublicApiView.authentication_classes = [JWTAuthentication, ApiKeyAuthentication]`, but `HasApiKey` requires `isinstance(request.auth, ApiKey)`, so a session JWT is refused. `McpView` reads `request.auth.scope` and `.allow_destructive`, and `PublicApiThrottle` keys on the `ApiKey` id. SimpleJWT is the app's own session login, not a client credential.
- API keys store **only a SHA-256 hash**, so a database dump yields no usable credential.
- Consequence: an OAuth token needs a **third credential type that satisfies the same interface** (scope, destructive opt-in, id for throttling, team). That is MIP-1078 whatever library is chosen.

| Need | django-oauth-toolkit 3.4.1 | Authlib 1.9.5 | Hand-rolled |
| --- | --- | --- | --- |
| PKCE S256 | Yes, required by default (`PKCE_REQUIRED=True`) | Yes (`rfc7636`) | Write and test it |
| RFC 8414 AS metadata, RFC 9728 resource metadata | Both, in the default URLconf; `resource_metadata` in `WWW-Authenticate` is **opt-in** via `OAuth2ProtectedResourceAuthentication` | 8414 and 9728 modules | Write both |
| DCR (RFC 7591/7592) | Yes (`DCR_ENABLED`), flagged `registration_source="dcr"` | `rfc7591`/`rfc7592` | Write it |
| CIMD **with an SSRF-guarded fetch** | Yes (`CIMD_ENABLED`, off by default). Fetcher `oauth2_provider.authorization_server.cimd.SafeMetadataFetcher` (replaceable via `CIMD_METADATA_FETCHER`, documented rules a replacement must keep), 5 s timeout, 16 KiB cap, cache bounds, failure back-off, a concurrent-fetch cap, and an optional host allowlist (`CIMD_ALLOWED_HOSTS`). Handles ChatGPT's published document (`private_key_jwt` + `none`) | **No CIMD module** | Write it **and** the SSRF guard (the probe's tested guard is a start) |
| RFC 8707 audience binding | Yes: `resource` stored on grant and token, `aud` in introspection, validated on bearer use. **Default is prefix matching**: set an exact validator | **No RFC 8707 module** | Write it |
| Rotating refresh tokens + reuse detection | `ROTATE_REFRESH_TOKEN` on by default; reuse detection (revokes the whole family) is `REFRESH_TOKEN_REUSE_PROTECTION`, **off by default** | Build it on the grants | Write it |
| Revocation (RFC 7009) | Yes (`/revoke_token/`) | `rfc7009` | Write it |
| RFC 9207 `iss` | Added to every authorization response including errors and advertised in metadata, **only when `COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS = True`** (default `False`) | `rfc9207` | Write it |
| Token storage at rest | **Cleartext by default**; `COMPLIANT_BCP_RFC9700_TOKEN_STORAGE=True` stores only a hash (incompatible with the refresh grace period, which must stay 0) | You define the models | Your choice |
| Models, migrations, admin | Provided (`Application`, `Grant`, `AccessToken`, `RefreshToken`, swappable) | You write them | You write them |
| Django 5.2 / Python 3.11 | Yes / yes (`requires-python >=3.11`) | Yes | n/a |
| Maintenance | 3.4.0 (2026-07-24) added the MCP features, 3.4.1 on 2026-08-21: young | 1.9.x, released this week | Ours |

Why DOT: it is the only one that ships **every** item we need, including the two that are easiest to get wrong and most damaging if wrong (an SSRF-safe CIMD fetch, and RFC 8707 audience binding); hand-rolling means writing and owning the OAuth security surface ourselves. Authlib is a good toolkit but has no CIMD and no RFC 8707, so we would still write the two risky parts.

What DOT does **not** do for us, so the plan still has to cover it (these are already tasks):

1. **Consent is custom either way.** DOT's `AuthorizationView` assumes a Django session login. Genos is an SPA with JWT. We expose a JWT-authenticated consent endpoint (team picker, scope, destructive opt-in) that drives the same oauthlib machinery, and a React page (MIP-1079).
2. **Team choice per grant** (one connection per person, several teams, a default): an `McpConnection` row linked to the grant and token, via DOT's swappable models. Settle the exact shape in MIP-1077.
3. **A credential adapter** so a DOT token satisfies `HasApiKey`/`HasRequiredScope`/throttling/`via` (MIP-1078).
4. **Settings to set deliberately, because DOT's defaults are the permissive ones** (verified in `oauth2_provider/settings.py`): `DCR_ENABLED=True` and `CIMD_ENABLED=True` (both default `False`); `COMPLIANT_BCP_RFC9700_TOKEN_STORAGE=True` (hash tokens like our API keys; default cleartext) with `REFRESH_TOKEN_GRACE_PERIOD_SECONDS=0`; `REFRESH_TOKEN_REUSE_PROTECTION=True`; `COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS=True` (ChatGPT's stable redirect needs `iss`); `COMPLIANT_BCP_RFC9700_PKCE_METHOD=True` (S256 only in metadata); a finite `REFRESH_TOKEN_EXPIRE_SECONDS`; `ALLOWED_REDIRECT_URI_SCHEMES=["https"]` plus `ALLOW_LOCALHOST_LOOPBACK=True` for Claude Code's `localhost` redirect; an exact-match resource validator; `OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED` including `"none"` (Claude only picks CIMD when `none` is advertised) and `private_key_jwt` (ChatGPT); and `offline_access` in `scopes_supported`. **A decision for Ken:** accept any https CIMD client (open, the spec's default) or restrict with `CIMD_ALLOWED_HOSTS` to Claude's and ChatGPT's hosts (safer, but a new MCP client cannot connect until we add it).
5. **Verify on our deployment, not from docs**: that `iss` is emitted exactly equal to the issuer (ChatGPT's stable redirect depends on it), that the authorization endpoint behind our proxy advertises https URLs, and DOT's behaviour with a swapped Application model.
6. **New dependency in a pinned, `pip-audit`ed Pipfile**: DOT (BSD) needs `oauthlib >= 3.3.0` and `jwcrypto >= 1.5.0` (both new to us), plus `django`, `requests` and `urllib3`, which we already have. Pin them and add them to the security-floor review like the others.

## 6. Residual unknowns that change the build

- Whether Claude and ChatGPT really send `resource` as documented, and its exact string (affects the audience validator).
- Which registration each picks when both are offered (affects whether we need DCR at all, given DCR is deprecated in 2026-07-28 but Claude's UI still offers it).
- Whether either requires the `resource_metadata` header (affects whether the 401 must be produced by the MCP view or by the DRF authenticator).
- ChatGPT plan limits (affects who can use Genos from ChatGPT).
