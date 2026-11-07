# MCP OAuth probe (MIP-1076)

A throwaway server that pretends to be an OAuth-protected MCP server, approves every
client, and writes down exactly what **claude.ai, Claude Desktop and ChatGPT** send when
they connect. Genos's real OAuth server (MIP-1075) is then built for what clients really do.

- Python 3.9+, standard library only. No Genos code, no Genos data, no database.
- **It lives here, not in `genos-api`, on purpose:** genos-api's Dockerfile does `COPY . .`
  with no `.dockerignore`, so anything under it would ship in the production image.
- Research behind it, and what only this run can answer: [`RESEARCH.md`](RESEARCH.md).
- Tests: `python3 -m unittest test_probe` from this folder (59 tests, loopback only).

## ⚠️ Read this before you expose it

While the tunnel is up, **anyone who knows the URL can connect**: the probe approves every
sign-in and issues tokens. That is harmless because it serves only two tools that echo text
and touches nothing of yours, but:

1. Run it for the test only. Press Ctrl-C when you are done.
2. It binds `127.0.0.1`; only the tunnel reaches it.
3. It refuses any `redirect_uri` that is not Claude's or ChatGPT's published one or a loopback
   address, **even if the client registered it**, so it cannot be used to bounce people to another
   site. If a client uses a different redirect (a desktop deep link, say), the attempt is still
   logged with a note, and you can re-run with `--allow-any-redirect` to see the rest of the flow:
   that flag makes it an open redirector, so use it only for that one run.
4. The log is redacted (tokens, codes, verifiers, secrets, cookies and `Authorization` show the
   first 6 characters and their length, or only the length when short). It still contains
   IP addresses, including yours for the browser step. It contains no Genos data.

## What you need

- A terminal, and a tunnel tool. **Neither is installed on this machine yet.**
  - Cloudflare (no account needed, recommended): `brew install cloudflared`
  - ngrok (needs a free account and token): `brew install ngrok/ngrok/ngrok`, then
    `ngrok config add-authtoken <your token>`. ngrok's free plan may put an interstitial page in
    front of browser requests, which can interrupt the sign-in step. Prefer Cloudflare.
- Accounts: claude.ai (any plan; Free allows one custom connector, a Team or Enterprise **Owner**
  adds it for the organisation), and ChatGPT. Which ChatGPT plan matters (see the table).

## Run it (about 15 minutes for the first pass)

**Terminal 1: the probe.**

```bash
cd genos-platform/tools/mcp_oauth_probe
python3 probe.py --fetch-cimd
```

It prints the log file path and waits. Leave it running.

**Terminal 2: the tunnel.**

```bash
cloudflared tunnel --url http://localhost:8765
# or: ngrok http 8765
```

Copy the `https://….trycloudflare.com` (or ngrok) address it prints. Your **server URL** is that
address plus `/mcp`, for example `https://random-words.trycloudflare.com/mcp`.
Check it: opening `https://random-words.trycloudflare.com/` in a browser should say
"MCP OAuth probe (MIP-1076) is running."

**The tunnel address changes every time you start the tunnel,** so remove and re-add the
connector after each restart (Claude does not let you edit a connector's authentication).

### 1. claude.ai (web)

1. claude.ai → **Customize → Connectors → Add custom connector**
   (Team/Enterprise Owner: **Organization settings → Connectors → Add → Custom → Web**).
2. Name: `probe`. Server URL: the `…/mcp` address. Authentication: **Sign in now**.
3. OAuth client: choose **Use Claude's published identity** (that is CIMD). Add.
4. **Connect.** A browser tab opens and closes by itself (the probe approves without a screen).
5. Start a chat, switch the `probe` connector on, and ask: *"Call probe_echo with the text hello, then probe_write with the text world."*
6. **Wait 3 minutes** (the probe's tokens last 120 s so a refresh must happen), then ask:
   *"Call probe_echo again with the text again."* If it works, the client refreshed its token.
7. Remove the connector. Ctrl-C the probe (it prints and saves a summary). Note the summary file path.

### 2. Claude Desktop

Same account, so the connector appears under **Customize → Connectors** in Claude Desktop (if it
does not, add it from Desktop the same way). Ask the same two questions from Desktop. To keep
the runs apart, **stop and restart the probe** (Terminal 1) between clients and add the connector
again for each. Each run writes its own log and summary.

### 3. ChatGPT

1. chatgpt.com → **Plugins** → **+** → **Add custom MCP server**.
2. Name `probe`, Server URL the `…/mcp` address.
3. Authentication: **OAuth**. If the page lets you choose a registration method, choose **CIMD** first.
4. Acknowledge the risk warning → **Create as a plugin** → **Install**.
5. In a chat, enable it and ask: *"Call probe_echo with the text hello, then probe_write with the text world."*
6. **Note what ChatGPT does with `probe_write`** (runs, asks to confirm, or refuses). It is deliberately
   *not* marked read-only, so this shows whether your plan lets write tools run. Per OpenAI's help
   centre (as I could read it), Pro is read/fetch only, Business and Enterprise/Edu can write,
   Plus is not addressed.
7. Wait 3 minutes, ask again (the refresh check). Remove the plugin. Ctrl-C the probe.

### Second pass (only if the first pass left questions)

Each flag changes what the probe offers; restart it with the flag and repeat the client's steps.

| Flag | Answers |
| --- | --- |
| `--no-dcr` | Does the client manage with CIMD alone? |
| `--no-cimd` | Does it manage with DCR alone? (Claude: choose **Register automatically**) |
| `--like-genos` | What does the client ask for when the metadata is exactly Genos's (auth method `none` only, the three `mcp:*` scopes, no CIMD, no `openid-configuration`)? Use it for the run that predicts how the real server will be called. |
| `--no-resource-metadata-header` | Does it still find the metadata through the well-known paths when the 401 has no `resource_metadata`? |

Optional bonus, since you use it: **Claude Code**: `claude mcp add --transport http probe https://…/mcp`, then `/mcp` → authenticate.

## Send me the result

Everything is on your disk, redacted. Tell me the two paths the probe printed (they look like
`genos-platform/tools/mcp_oauth_probe/logs/probe-20261106-143012.jsonl` and `….summary.json`)
and which client each run was, and I will read them and fill in the table. You do not need to
paste anything.

Or fill the table yourself from the summary file (the field to read is in the right-hand column):

| | claude.ai (web) | Claude Desktop | ChatGPT | Read it in the summary |
| --- | --- | --- | --- | --- |
| Registration method used | | | | `registration_methods_seen`, `authorize_requests[].client_known_as` |
| Redirect URI | | | | `redirect_uris_seen` |
| `Origin` | | | | `origins` (and `headers.origin` per line in the log) |
| User-Agent | | | | `user_agents` |
| `resource` sent on authorize? token? exact value | | | | `authorize_requests[].resource`, `token_requests[].resource` |
| Followed `resource_metadata` on the 401? | | | | `protected_resource_metadata_requests_in_order` (the `/mcp` path form = followed the header; root only = fell back) |
| AS metadata URLs tried, in order | | | | `as_metadata_requests_in_order` |
| Refresh token used? | | | | `refresh_token_used` (and `refresh_reuse_attempts`) |
| Token endpoint client auth | | | | `token_auth_methods_seen`, `token_requests[].client_auth_method` |
| Token request `Content-Type` | | | | `token_requests[].content_type` |
| Scopes requested / `offline_access`? | | | | `authorize_requests[].scope` |
| PKCE method | | | | `authorize_requests[].code_challenge_method` |
| MCP protocol version | | | | `mcp_protocol_versions_seen` (`header:` = the HTTP header, `initialize:` = the handshake) |
| Token audience matched our URL? | | | | `audience_checks[].matches` |
| Tools called (and was `probe_write` allowed?) | | | | `tools_called` |
| Notes on anything odd | | | | `notes` on each log line, e.g. a missing `code_challenge` |

## What the probe offers

| Path | |
| --- | --- |
| `POST /mcp` | MCP: `initialize`, `tools/list` (`probe_echo` read-only, `probe_write` not), `tools/call`. `401` + `WWW-Authenticate: Bearer resource_metadata="…/.well-known/oauth-protected-resource/mcp", scope="read write"` until a valid bearer token |
| `GET /.well-known/oauth-protected-resource[/mcp]` | RFC 9728 |
| `GET /.well-known/oauth-authorization-server[/…]`, `/.well-known/openid-configuration[/…]`, `/mcp/.well-known/openid-configuration` | RFC 8414 / OIDC discovery, with `code_challenge_methods_supported: ["S256"]`, `client_id_metadata_document_supported: true`, `authorization_response_iss_parameter_supported: true`, `registration_endpoint` |
| `POST /register` | DCR: records and accepts any registration |
| `GET /authorize` | logs, then approves (302 with `code`, `state`, `iss`); with `--fetch-cimd` it fetches a CIMD client's document (SSRF-guarded, https only, public addresses only, no redirects, 64 KB) |
| `POST /token` | `authorization_code` (PKCE S256 checked, code single-use) and `refresh_token` (rotating; a reused refresh token is refused and counted); opaque tokens; access tokens last `--access-ttl` seconds (default 120) |
| `POST /revoke` | RFC 7009 |
| `GET /_probe/summary` | the summary, answered **only** to a request that did not come through the tunnel |

Every request is one JSON line in the log, to the console and to `logs/probe-<time>.jsonl`
(this folder's `logs/` is git-ignored).

## After the run

- Remove the connector/plugin in each client.
- Stop the probe and the tunnel.
- Keep the logs until MIP-1076 is closed; they hold the evidence the OAuth server is built from.
