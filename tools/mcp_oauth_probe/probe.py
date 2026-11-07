#!/usr/bin/env python3
"""MCP OAuth probe (MIP-1076): record what claude.ai, Claude Desktop and ChatGPT
really send when they connect to a remote MCP server that needs OAuth.

THROWAWAY. Python standard library only, no Genos code, no Genos data, nothing is
imported by the app and nothing here ships in an image. It is a stand-in MCP server and
OAuth authorization server that approves everything and writes down what each client does,
so Genos's real OAuth server (Phase 2) is built for what clients send, not for what blog
posts say they send.

What it serves
    /mcp                                       MCP (initialize, tools/list, tools/call);
                                               401 + WWW-Authenticate until a bearer token
    /.well-known/oauth-protected-resource[/..] RFC 9728
    /.well-known/oauth-authorization-server    RFC 8414 (and path variants)
    /.well-known/openid-configuration          OIDC discovery (and path variants)
    /register                                  RFC 7591 DCR: records and accepts anything
    /authorize                                 logs, then approves without a screen
    /token                                     authorization_code (PKCE S256 checked) and
                                               refresh_token (rotating); opaque tokens
    /revoke                                    RFC 7009
    /_probe/summary                            what was observed, for the table (local only)

Every request is one JSON line, to stdout and to a file, with secrets REDACTED (see
`redact_obj`): `Authorization`, cookies, tokens, codes, verifiers, secrets and assertions
show their first 6 characters and their length, and nothing at all if they are short.

Read README.md before exposing it: it approves every client, so run it for the test only.
Python 3.9 or newer.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit

# --------------------------------------------------------------------------- #
# Redaction                                                                    #
# --------------------------------------------------------------------------- #

# A key is sensitive if it CONTAINS one of these, unless it is one of the names below that
# merely mention "token" (they carry a method name, not a credential).
_SENSITIVE_SUBSTRINGS = (
    "authorization",
    "cookie",
    "token",
    "secret",
    "assertion",
    "password",
    "passwd",
    "verifier",
    "api-key",
    "api_key",
    "apikey",
    "x-auth",
    "credential",
    "session",
    "signature",
    "bearer",
)
_SENSITIVE_EXACT = {"code", "key", "sig", "jwt"}
_NOT_SECRET = {
    "token_type",
    "token_type_hint",
    "token_endpoint",
    "token_endpoint_auth_method",
    "token_endpoint_auth_methods_supported",
    "client_assertion_type",
    "client_secret_expires_at",
}
_JWT_SHAPE = re.compile(r"^[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*$")
# Short secrets show nothing but their length: six characters of an eight-character
# secret is most of it.
_MIN_LENGTH_TO_SHOW_PREFIX = 13
_MAX_LOGGED_STRING = 600


def is_sensitive_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    k = key.strip().lower()
    if k in _NOT_SECRET:
        return False
    return k in _SENSITIVE_EXACT or any(s in k for s in _SENSITIVE_SUBSTRINGS)


def mask(value: Any) -> str:
    """First six characters and the length; only the length when it is short."""
    text = value if isinstance(value, str) else str(value)
    n = len(text)
    if n < _MIN_LENGTH_TO_SHOW_PREFIX:
        return f"[redacted:{n}]"
    return f"{text[:6]}…[{n}]"


def _mask_authorization(value: str) -> str:
    """`Bearer abcdef…`: keep the scheme (it is what we are here to see), mask the rest."""
    scheme, _, rest = value.strip().partition(" ")
    if not rest:
        return mask(value)
    return f"{scheme} {mask(rest.strip())}"


def redact_obj(obj: Any, key: Optional[str] = None, force: bool = False) -> Any:
    """`obj` with every secret masked, found by key name or, for a JWT, by shape.

    `force` masks every leaf: under a sensitive key even a nested object is a credential."""
    sensitive = force or is_sensitive_key(key)
    if isinstance(obj, dict):
        return {k: redact_obj(v, k, sensitive) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v, key, sensitive) for v in obj]
    if isinstance(obj, str):
        if sensitive:
            if isinstance(key, str) and key.strip().lower() == "authorization":
                return _mask_authorization(obj)
            return mask(obj)
        if _JWT_SHAPE.match(obj):
            return mask(obj)
        return obj if len(obj) <= _MAX_LOGGED_STRING else obj[:_MAX_LOGGED_STRING] + f"…[{len(obj)}]"
    if sensitive and obj is not None and not isinstance(obj, bool):
        return mask(obj)
    return obj


def redacted_target(path: str, query_pairs: list[tuple[str, str]]) -> str:
    """The request target as it was sent, with the query's secrets masked."""
    if not query_pairs:
        return path
    return path + "?" + urlencode([(k, redact_obj(v, k)) for k, v in query_pairs], safe="[]:…")


# --------------------------------------------------------------------------- #
# SSRF guard for fetching a client's metadata document (CIMD)                  #
# --------------------------------------------------------------------------- #


# The scopes genos-api advertises, in the order it lists them.
GENOS_SCOPES = ["mcp:destructive", "mcp:read", "mcp:write"]

class UnsafeURL(Exception):
    """A URL this probe will not fetch, with the reason."""


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public_address(addr: Any) -> bool:
    """True only for an address on the public internet.

    Refuses private, loopback, link-local (including the cloud metadata address
    169.254.169.254), carrier-grade NAT 100.64.0.0/10, unspecified, multicast, reserved and
    documentation ranges, and looks THROUGH the IPv6 forms that carry an IPv4 address inside
    (IPv4-mapped, 6to4, Teredo, NAT64) so `::ffff:127.0.0.1` is not a way round."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_address(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            return is_public_address(ip.sixtofour) and _v6_global(ip)
        if ip.teredo is not None:
            server, client = ip.teredo
            return is_public_address(server) and is_public_address(client) and _v6_global(ip)
        if ip in _NAT64:
            return is_public_address(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        return _v6_global(ip)
    return ip.is_global and not ip.is_multicast


def _v6_global(ip: ipaddress.IPv6Address) -> bool:
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not ip.is_unspecified


def resolve_host(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURL(f"cannot resolve {host!r}: {exc}") from exc
    seen: list[str] = []
    for info in infos:
        addr = info[4][0]
        if addr not in seen:
            seen.append(addr)
    return seen


def check_metadata_url(
    url: Any, resolver: Callable[[str], list[str]] = resolve_host
) -> tuple[str, int, str, list[str]]:
    """Validate a client_id URL before anything connects to it.

    Returns `(host, port, path_and_query, addresses)`, every address already checked public.
    The spec (draft-ietf-oauth-client-id-metadata-document) requires https and a path; this
    adds the rest of what stops the fetch being turned on the server's own network."""
    if not isinstance(url, str) or not url or len(url) > 2048:
        raise UnsafeURL("not a usable URL")
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise UnsafeURL("only https is fetched")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURL("a URL with credentials in it is refused")
    if parts.fragment:
        raise UnsafeURL("a fragment is not allowed")
    host = parts.hostname
    if not host:
        raise UnsafeURL("no host")
    if parts.path in ("", "/"):
        raise UnsafeURL("the client_id URL must have a path")
    try:
        port = parts.port or 443
    except ValueError:
        raise UnsafeURL("bad port")
    if port != 443:
        raise UnsafeURL("only port 443 is fetched")
    if host.lower() == "localhost" or host.lower().endswith((".localhost", ".local", ".internal")):
        raise UnsafeURL("a local host name is refused")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        addresses = resolver(host)
    else:
        addresses = [str(literal)]
    if not addresses:
        raise UnsafeURL(f"{host!r} resolved to nothing")
    bad = [a for a in addresses if not is_public_address(a)]
    if bad:
        # Any one non-public address is enough: a name that answers with both a public and a
        # private address is how a DNS rebinding attack is staged.
        raise UnsafeURL(f"{host!r} resolves to a non-public address ({bad[0]})")
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    return host, port, path, addresses


def _https_get_pinned(host: str, port: int, path: str, ip: str, timeout: float, max_bytes: int):
    """GET over TLS to an address that was ALREADY checked, verifying the certificate for the
    host name. Connecting to the checked address, not to a fresh lookup, is what defeats a DNS
    answer that changes between the check and the connect."""
    context = ssl.create_default_context()
    sock = socket.create_connection((ip, port), timeout=timeout)
    try:
        tls = context.wrap_socket(sock, server_hostname=host)
    except Exception:
        sock.close()
        raise
    conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=context)
    conn.sock = tls
    try:
        conn.request(
            "GET",
            path,
            headers={"Host": host, "Accept": "application/json", "User-Agent": "mcp-oauth-probe/1"},
        )
        response = conn.getresponse()
        body = response.read(max_bytes + 1)
        return response.status, {k.lower(): v for k, v in response.getheaders()}, body
    finally:
        conn.close()


def fetch_client_metadata(
    url: str,
    *,
    resolver: Callable[[str], list[str]] = resolve_host,
    opener: Optional[Callable[..., Any]] = None,
    timeout: float = 5.0,
    max_bytes: int = 65536,
) -> dict[str, Any]:
    """Fetch and validate a CIMD document: https only, public addresses only, no redirects,
    bounded size, JSON, and `client_id` equal to the URL it came from."""
    host, port, path, addresses = check_metadata_url(url, resolver)
    status, _headers, body = (opener or _https_get_pinned)(host, port, path, addresses[0], timeout, max_bytes)
    if 300 <= status < 400:
        raise UnsafeURL("a redirect is not followed")
    if status != 200:
        raise UnsafeURL(f"the document answered {status}")
    if len(body) > max_bytes:
        raise UnsafeURL("the document is too large")
    try:
        document = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise UnsafeURL("the document is not JSON")
    if not isinstance(document, dict):
        raise UnsafeURL("the document is not a JSON object")
    if document.get("client_id") != url:
        raise UnsafeURL("the document's client_id is not the URL it was fetched from")
    return document


# --------------------------------------------------------------------------- #
# PKCE                                                                         #
# --------------------------------------------------------------------------- #


def pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


# --------------------------------------------------------------------------- #
# State and observations                                                       #
# --------------------------------------------------------------------------- #

PROTOCOL_VERSIONS = ("2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26")
# Claude's and ChatGPT's published redirect URIs, and Claude Code's loopback. Anything else is
# refused (and logged) unless --allow-any-redirect, even if the client registered it: the probe
# is reachable from the internet while the tunnel is up, and approving any redirect would make
# it an open redirector.
KNOWN_REDIRECTS = (
    "https://claude.ai/api/mcp/auth_callback",
    "https://chatgpt.com/connector_platform_oauth_redirect",
)
KNOWN_REDIRECT_PREFIXES = ("https://chatgpt.com/connector/oauth/",)
_FORWARDING_HEADERS = ("x-forwarded-for", "cf-connecting-ip", "cf-ray", "x-forwarded-host", "forwarded")


def _loopback_redirect(uri: str) -> bool:
    parts = urlsplit(uri)
    return parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")


class Probe:
    def __init__(self, args: argparse.Namespace, log_path: Optional[str] = None) -> None:
        self.args = args
        self.lock = threading.Lock()
        self.log_path = log_path
        self._log_file = open(log_path, "a", encoding="utf-8") if log_path else None
        self.dcr_clients: dict[str, dict[str, Any]] = {}
        self.cimd_documents: dict[str, dict[str, Any]] = {}
        self.codes: dict[str, dict[str, Any]] = {}
        self.access: dict[str, dict[str, Any]] = {}
        self.refresh: dict[str, dict[str, Any]] = {}
        self.used_refresh: set[str] = set()
        self.obs: dict[str, Any] = {
            "requests": 0,
            "paths": {},
            "user_agents": {},
            "origins": set(),
            "registration": [],
            "client_ids": set(),
            "redirect_uris": set(),
            "authorize": [],
            "token": [],
            "refresh_used": 0,
            "refresh_reuse_attempts": 0,
            "protected_resource_requests": [],
            "as_metadata_requests": [],
            "mcp_protocol_versions": set(),
            "mcp_methods": [],
            "tools_called": [],
            "audience_checks": [],
            "mcp_401s": 0,
            "mcp_authorized_calls": 0,
            "token_auth_methods": set(),
            "revoked": 0,
        }

    # -- logging --

    def log(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, sort_keys=False)
        with self.lock:
            if not self.args.quiet:
                print(line, flush=True)
            if self._log_file:
                self._log_file.write(line + "\n")
                self._log_file.flush()

    def close(self) -> None:
        if self._log_file:
            self._log_file.close()

    # -- observations (always under the lock) --

    def seen(self, request_path: str, user_agent: str, origin: Optional[str]) -> None:
        with self.lock:
            self.obs["requests"] += 1
            self.obs["paths"][request_path] = self.obs["paths"].get(request_path, 0) + 1
            if user_agent:
                self.obs["user_agents"][user_agent] = self.obs["user_agents"].get(user_agent, 0) + 1
            if origin:
                self.obs["origins"].add(origin)

    def note(self, key: str, value: Any) -> None:
        with self.lock:
            container = self.obs[key]
            if isinstance(container, list):
                container.append(value)
            elif isinstance(container, set):
                container.add(value)

    def bump(self, key: str) -> None:
        with self.lock:
            self.obs[key] += 1

    def registration_method(self, client_id: Optional[str]) -> str:
        if not client_id:
            return "none"
        if client_id in self.dcr_clients:
            return "DCR"
        if client_id.startswith("https://"):
            return "CIMD"
        return "pre-registered or unknown"

    def summary(self) -> dict[str, Any]:
        with self.lock:
            o = self.obs
            return {
                "requests": o["requests"],
                "registration_methods_seen": sorted({r["method"] for r in o["registration"]}),
                "registrations": o["registration"],
                "client_ids": sorted(o["client_ids"]),
                "redirect_uris_seen": sorted(o["redirect_uris"]),
                "authorize_requests": o["authorize"],
                "token_requests": o["token"],
                "token_auth_methods_seen": sorted(o["token_auth_methods"]),
                "refresh_token_used": o["refresh_used"],
                "refresh_reuse_attempts": o["refresh_reuse_attempts"],
                "protected_resource_metadata_requests_in_order": o["protected_resource_requests"],
                "as_metadata_requests_in_order": o["as_metadata_requests"],
                "mcp_401s_sent": o["mcp_401s"],
                "mcp_calls_with_a_valid_token": o["mcp_authorized_calls"],
                "mcp_protocol_versions_seen": sorted(o["mcp_protocol_versions"]),
                "mcp_methods_in_order": o["mcp_methods"],
                "tools_called": o["tools_called"],
                "audience_checks": o["audience_checks"],
                "user_agents": dict(o["user_agents"]),
                "origins": sorted(o["origins"]),
                "paths": dict(o["paths"]),
                "revocations": o["revoked"],
            }


# --------------------------------------------------------------------------- #
# The server                                                                   #
# --------------------------------------------------------------------------- #

JSON = "application/json"
MAX_BODY = 65536


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mcp-oauth-probe"
    sys_version = ""

    @property
    def probe(self) -> Probe:
        return self.server.probe  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        pass

    # -- plumbing --

    def _origin_base(self) -> str:
        if self.probe.args.base_url:
            return self.probe.args.base_url.rstrip("/")
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "localhost"
        proto = self.headers.get("X-Forwarded-Proto")
        if not proto:
            proto = "http" if host.startswith(("localhost", "127.0.0.1", "[::1]")) else "https"
        return f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}"

    def _read_body(self) -> tuple[bytes, Optional[str]]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            return b"", "body too large"
        return (self.rfile.read(length) if length > 0 else b""), None

    def _is_local_request(self) -> bool:
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        return not any(self.headers.get(h) for h in _FORWARDING_HEADERS)

    def _handle(self) -> None:
        started = time.time()
        split = urlsplit(self.path)
        path = split.path or "/"
        query_pairs = parse_qsl(split.query, keep_blank_values=True)
        query: dict[str, Any] = {}
        for k, v in query_pairs:
            query[k] = v if k not in query else ([query[k]] if not isinstance(query[k], list) else query[k]) + [v]
        raw, too_big = self._read_body()
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()

        body: Any = None
        body_kind = "empty"
        if raw:
            text = raw.decode("utf-8", "replace")
            if content_type == "application/x-www-form-urlencoded":
                body_kind = "form"
                body = {}
                for k, v in parse_qsl(text, keep_blank_values=True):
                    body[k] = v if k not in body else ([body[k]] if not isinstance(body[k], list) else body[k]) + [v]
            else:
                try:
                    body = json.loads(text)
                    body_kind = "json"
                except ValueError:
                    body_kind = "raw"
                    body = text[:200]

        notes: list[str] = []
        if too_big:
            notes.append(too_big)
        user_agent = self.headers.get("User-Agent") or ""
        origin = self.headers.get("Origin")
        self.probe.seen(path, user_agent, origin)

        ctx = {
            "path": path,
            "query": query,
            "query_pairs": query_pairs,
            "body": body,
            "body_kind": body_kind,
            "content_type": content_type,
            "notes": notes,
        }
        try:
            status, headers, payload = self._route(ctx)
        except Exception as exc:  # noqa: BLE001 - a probe must answer, and say what broke
            notes.append(f"probe error: {type(exc).__name__}: {exc}")
            status, headers, payload = 500, {}, {"error": "probe_error"}

        self._send(status, headers, payload)

        request_headers = {k.lower(): v for k, v in self.headers.items()}
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "client_ip": self.client_address[0],
            "method": self.command,
            "path": path,
            "target": redacted_target(path, query_pairs),
            "headers": redact_obj(request_headers),
            "query": redact_obj(query),
            "body_kind": body_kind,
            "body": redact_obj(body) if body is not None else None,
            "status": status,
            "ms": round((time.time() - started) * 1000),
        }
        for name in ("www-authenticate", "location"):
            if name in headers or name.title() in headers:
                value = headers.get(name) or headers.get(name.title())
                if name == "location":
                    loc = urlsplit(value)
                    value = redacted_target(
                        f"{loc.scheme}://{loc.netloc}{loc.path}", parse_qsl(loc.query, keep_blank_values=True)
                    )
                record[f"response_{name.replace('-', '_')}"] = value
        if isinstance(payload, dict) and payload.get("__shape"):
            record["response_shape"] = payload["__shape"]
        if notes:
            record["notes"] = notes
        self.probe.log(record)

    def _send(self, status: int, headers: dict[str, str], payload: Any) -> None:
        if isinstance(payload, dict) and "__shape" in payload:
            payload = {k: v for k, v in payload.items() if k != "__shape"}
        if payload is None:
            data = b""
        elif isinstance(payload, bytes):
            data = payload
        elif isinstance(payload, str):
            data = payload.encode("utf-8")
        else:
            data = _json_bytes(payload)
        self.send_response(status)
        ctype = headers.pop("Content-Type", None) or (JSON if not isinstance(payload, (bytes, str)) else "text/plain; charset=utf-8")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type, mcp-protocol-version, mcp-session-id")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Expose-Headers", "www-authenticate")
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_DELETE = do_PUT = do_PATCH = do_HEAD = do_OPTIONS = lambda self: self._handle()  # noqa: E731

    # -- routing --

    def _route(self, ctx: dict[str, Any]):
        path = ctx["path"]
        if self.command == "OPTIONS":
            return 204, {}, None
        if path.startswith("/.well-known/oauth-protected-resource"):
            self.probe.note("protected_resource_requests", path)
            return 200, {}, self._protected_resource_metadata()
        if "/.well-known/oauth-authorization-server" in path or "/.well-known/openid-configuration" in path:
            self.probe.note("as_metadata_requests", path)
            if self.probe.args.like_genos and "/.well-known/openid-configuration" in path:
                # genos-api serves only the RFC 8414 document; its OIDC one is a 404.
                return 404, {}, {"error": "not_found"}
            return 200, {}, self._authorization_server_metadata()
        if path == "/register":
            return self._register(ctx)
        if path == "/authorize":
            return self._authorize(ctx)
        if path == "/token":
            return self._token(ctx)
        if path == "/revoke":
            return self._revoke(ctx)
        if path in ("/mcp", "/mcp/"):
            return self._mcp(ctx)
        if path == "/_probe/summary":
            if not self._is_local_request():
                return 404, {}, {"error": "not_found"}
            return 200, {}, self.probe.summary()
        if path == "/":
            return 200, {"Content-Type": "text/plain; charset=utf-8"}, "MCP OAuth probe (MIP-1076) is running.\n"
        ctx["notes"].append("unknown path")
        return 404, {}, {"error": "not_found"}

    # -- discovery documents --

    def _protected_resource_metadata(self) -> dict[str, Any]:
        base = self._origin_base()
        return {
            "resource": f"{base}/mcp",
            "authorization_servers": [base],
            "scopes_supported": GENOS_SCOPES if self.probe.args.like_genos else ["read", "write"],
            "bearer_methods_supported": ["header"],
            "resource_name": "MCP OAuth probe",
        }

    def _authorization_server_metadata(self) -> dict[str, Any]:
        base = self._origin_base()
        args = self.probe.args
        doc: dict[str, Any] = {
            "issuer": base,
            "authorization_endpoint": f"{base}/authorize",
            "token_endpoint": f"{base}/token",
            "revocation_endpoint": f"{base}/revoke",
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic", "private_key_jwt"],
            "revocation_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
            "scopes_supported": ["read", "write", "offline_access"],
            "authorization_response_iss_parameter_supported": True,
        }
        if args.like_genos:
            # What genos-api really advertises (checked against its own /.well-known output):
            # public clients only, its three scopes, no metadata documents.
            doc["token_endpoint_auth_methods_supported"] = ["none"]
            doc["revocation_endpoint_auth_methods_supported"] = ["none"]
            doc["scopes_supported"] = GENOS_SCOPES
            doc["client_id_metadata_document_supported"] = False
        if not args.no_dcr:
            doc["registration_endpoint"] = f"{base}/register"
        if not args.no_cimd and not args.like_genos:
            doc["client_id_metadata_document_supported"] = True
        return doc

    # -- dynamic client registration --

    def _register(self, ctx):
        if self.command != "POST":
            return 405, {"Allow": "POST"}, {"error": "method_not_allowed"}
        if self.probe.args.no_dcr:
            return 404, {}, {"error": "not_found"}
        meta = ctx["body"] if isinstance(ctx["body"], dict) else None
        if meta is None:
            return 400, {}, {"error": "invalid_client_metadata", "error_description": "a JSON object is required"}
        uris = meta.get("redirect_uris")
        if not isinstance(uris, list) or not uris or not all(isinstance(u, str) for u in uris):
            return 400, {}, {"error": "invalid_redirect_uri", "error_description": "redirect_uris is required"}
        client_id = "dcr_" + secrets.token_urlsafe(12)
        method = meta.get("token_endpoint_auth_method") if isinstance(meta.get("token_endpoint_auth_method"), str) else "none"
        response: dict[str, Any] = {
            "client_id": client_id,
            "client_id_issued_at": int(time.time()),
            "redirect_uris": uris,
            "grant_types": meta.get("grant_types") or ["authorization_code", "refresh_token"],
            "response_types": meta.get("response_types") or ["code"],
            "token_endpoint_auth_method": method,
        }
        if isinstance(meta.get("client_name"), str):
            response["client_name"] = meta["client_name"]
        if isinstance(meta.get("scope"), str):
            response["scope"] = meta["scope"]
        if method != "none":
            response["client_secret"] = secrets.token_urlsafe(24)
            response["client_secret_expires_at"] = 0
        with self.probe.lock:
            self.probe.dcr_clients[client_id] = {"redirect_uris": uris, "meta_keys": sorted(meta)}
        self.probe.note(
            "registration",
            {
                "method": "DCR",
                "client_id": client_id,
                "client_name": meta.get("client_name"),
                "redirect_uris": uris,
                "grant_types": meta.get("grant_types"),
                "token_endpoint_auth_method": meta.get("token_endpoint_auth_method"),
                "scope": meta.get("scope"),
                "fields_sent": sorted(meta),
            },
        )
        shape = dict(response)
        if "client_secret" in shape:
            shape["client_secret"] = mask(shape["client_secret"])
        shape["__shape"] = {k: (mask(v) if is_sensitive_key(k) else v) for k, v in shape.items() if k != "__shape"}
        return 201, {}, {**response, "__shape": shape["__shape"]}

    # -- authorize --

    def _client_for_authorize(self, client_id: str, redirect_uri: str, notes: list[str]) -> tuple[str, bool]:
        """`(how the client is known, whether its redirect_uri is registered)`."""
        probe = self.probe
        if client_id in probe.dcr_clients:
            return "DCR", redirect_uri in probe.dcr_clients[client_id]["redirect_uris"]
        if client_id.startswith("https://"):
            if not probe.args.fetch_cimd:
                notes.append("CIMD client_id seen; document not fetched (run with --fetch-cimd to fetch it)")
                return "CIMD", False
            try:
                document = probe.cimd_documents.get(client_id) or fetch_client_metadata(client_id)
            except UnsafeURL as exc:
                notes.append(f"CIMD document refused: {exc}")
                return "CIMD", False
            except Exception as exc:  # noqa: BLE001 - network errors are data here
                notes.append(f"CIMD document fetch failed: {type(exc).__name__}: {exc}")
                return "CIMD", False
            with probe.lock:
                probe.cimd_documents[client_id] = document
            probe.note(
                "registration",
                {
                    "method": "CIMD",
                    "client_id": client_id,
                    "client_name": document.get("client_name"),
                    "redirect_uris": document.get("redirect_uris"),
                    "grant_types": document.get("grant_types"),
                    "token_endpoint_auth_method": document.get("token_endpoint_auth_method"),
                    "token_endpoint_auth_methods_supported": document.get("token_endpoint_auth_methods_supported"),
                    "has_jwks_uri": bool(document.get("jwks_uri")),
                    "has_inline_jwks": "jwks" in document,
                    "fields_sent": sorted(document),
                },
            )
            registered = document.get("redirect_uris") or []
            return "CIMD", isinstance(registered, list) and redirect_uri in registered
        return "pre-registered or unknown", False

    def _redirect_allowed(self, redirect_uri: str, registered: bool) -> bool:
        """Registering a redirect URI does NOT make it allowed: DCR accepts anything, so a
        visitor could register one and use it, which would make this an open redirector. Only
        the known Claude/ChatGPT URIs and loopback are approved. A client that uses another
        one is still logged (that is the datum), and `--allow-any-redirect` lets it through."""
        if self.probe.args.allow_any_redirect:
            return True
        return (
            redirect_uri in KNOWN_REDIRECTS
            or redirect_uri.startswith(KNOWN_REDIRECT_PREFIXES)
            or _loopback_redirect(redirect_uri)
        )

    def _authorize(self, ctx):
        if self.command != "GET":
            return 405, {"Allow": "GET"}, {"error": "method_not_allowed"}
        q = {k: (v if isinstance(v, str) else v[-1]) for k, v in ctx["query"].items()}
        notes = ctx["notes"]
        client_id = q.get("client_id", "")
        redirect_uri = q.get("redirect_uri", "")
        if not client_id or not redirect_uri:
            notes.append("client_id and redirect_uri are required: nothing to redirect to")
            return 400, {"Content-Type": "text/plain; charset=utf-8"}, "client_id and redirect_uri are required.\n"
        known_as, registered = self._client_for_authorize(client_id, redirect_uri, notes)
        resources = ctx["query"].get("resource")
        self.probe.note("client_ids", client_id)
        self.probe.note("redirect_uris", redirect_uri)
        entry = {
            "client_id": client_id,
            "client_known_as": known_as,
            "redirect_uri": redirect_uri,
            "redirect_uri_registered": registered,
            "response_type": q.get("response_type"),
            "scope": q.get("scope"),
            "code_challenge_method": q.get("code_challenge_method"),
            "code_challenge_sent": bool(q.get("code_challenge")),
            "resource": resources,
            "state_sent": bool(q.get("state")),
            "other_params": sorted(set(q) - {"client_id", "redirect_uri", "response_type", "scope", "code_challenge", "code_challenge_method", "resource", "state"}),
        }
        self.probe.note("authorize", entry)
        if not self._redirect_allowed(redirect_uri, registered):
            notes.append("redirect_uri refused (not registered, not a known Claude/ChatGPT/loopback URI); use --allow-any-redirect to observe it")
            return 400, {"Content-Type": "text/plain; charset=utf-8"}, "redirect_uri is not allowed by this probe.\n"
        if q.get("response_type") != "code":
            notes.append("response_type is not code")
        if not q.get("code_challenge"):
            notes.append("NO code_challenge sent")
        elif q.get("code_challenge_method") != "S256":
            notes.append(f"code_challenge_method is {q.get('code_challenge_method')!r}, not S256")
        code = secrets.token_urlsafe(32)
        with self.probe.lock:
            self.probe.codes[code] = {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "code_challenge": q.get("code_challenge"),
                "code_challenge_method": q.get("code_challenge_method"),
                "resource": resources,
                "scope": q.get("scope") or "read write",
                "expires": time.time() + 60,
            }
        params = {"code": code, "iss": self._origin_base()}
        if q.get("state"):
            params["state"] = q["state"]
        joiner = "&" if "?" in redirect_uri else "?"
        return 302, {"Location": f"{redirect_uri}{joiner}{urlencode(params)}"}, None

    # -- token --

    def _token_error(self, status: int, error: str, description: str, notes: list[str]):
        notes.append(f"token error: {error}: {description}")
        return status, {}, {"error": error, "error_description": description}

    def _token(self, ctx):
        if self.command != "POST":
            return 405, {"Allow": "POST"}, {"error": "method_not_allowed"}
        notes = ctx["notes"]
        form = ctx["body"] if isinstance(ctx["body"], dict) else {}
        if ctx["body_kind"] != "form":
            notes.append(f"token request Content-Type was {ctx['content_type'] or 'missing'!r}, not application/x-www-form-urlencoded")
        def get(key: str) -> Optional[str]:
            value = form.get(key)
            if isinstance(value, list):
                value = value[-1] if value else None
            return value if isinstance(value, str) else None

        basic = (self.headers.get("Authorization") or "").lower().startswith("basic ")
        if basic:
            auth_method = "client_secret_basic"
        elif get("client_assertion"):
            auth_method = "private_key_jwt"
        elif get("client_secret"):
            auth_method = "client_secret_post"
        else:
            auth_method = "none"
        self.probe.note("token_auth_methods", auth_method)
        grant = get("grant_type")
        entry = {
            "grant_type": grant,
            "client_auth_method": auth_method,
            "client_id": get("client_id"),
            "redirect_uri": get("redirect_uri"),
            "resource": form.get("resource"),
            "scope": get("scope"),
            "content_type": ctx["content_type"],
        }
        self.probe.note("token", entry)
        if get("client_id"):
            self.probe.note("client_ids", get("client_id"))

        if grant == "authorization_code":
            code = get("code")
            with self.probe.lock:
                record = self.probe.codes.pop(code, None) if code else None
            if not record or record["expires"] < time.time():
                return self._token_error(400, "invalid_grant", "unknown, used or expired code", notes)
            if get("redirect_uri") != record["redirect_uri"]:
                return self._token_error(400, "invalid_grant", "redirect_uri does not match", notes)
            if get("client_id") and get("client_id") != record["client_id"]:
                return self._token_error(400, "invalid_grant", "client_id does not match", notes)
            verifier = get("code_verifier")
            if record["code_challenge"]:
                if not verifier:
                    return self._token_error(400, "invalid_grant", "code_verifier is required", notes)
                if pkce_s256(verifier) != record["code_challenge"]:
                    return self._token_error(400, "invalid_grant", "PKCE verification failed", notes)
                notes.append("PKCE S256 verified")
            resource = form.get("resource") or record["resource"]
            return self._issue(record["client_id"], resource, record["scope"], notes)

        if grant == "refresh_token":
            token = get("refresh_token")
            with self.probe.lock:
                if token and token in self.probe.used_refresh:
                    self.probe.obs["refresh_reuse_attempts"] += 1
                    record = None
                    reused = True
                else:
                    record = self.probe.refresh.pop(token, None) if token else None
                    reused = False
                    if record:
                        self.probe.used_refresh.add(token)
            if reused:
                return self._token_error(400, "invalid_grant", "refresh token was already used (rotation)", notes)
            if not record:
                return self._token_error(400, "invalid_grant", "unknown refresh token", notes)
            self.probe.bump("refresh_used")
            notes.append("refresh_token grant used: the client refreshes")
            return self._issue(record["client_id"], form.get("resource") or record["resource"], record["scope"], notes)

        return self._token_error(400, "unsupported_grant_type", f"grant_type {grant!r} is not supported", notes)

    def _issue(self, client_id: str, resource: Any, scope: str, notes: list[str]):
        ttl = self.probe.args.access_ttl
        access = secrets.token_urlsafe(32)
        refresh = secrets.token_urlsafe(32)
        with self.probe.lock:
            self.probe.access[access] = {"client_id": client_id, "resource": resource, "expires": time.time() + ttl}
            self.probe.refresh[refresh] = {"client_id": client_id, "resource": resource, "scope": scope}
        notes.append(f"issued access token ({ttl}s) and a refresh token")
        body = {"access_token": access, "token_type": "Bearer", "expires_in": ttl, "refresh_token": refresh, "scope": scope}
        return 200, {}, {**body, "__shape": {"access_token": mask(access), "token_type": "Bearer", "expires_in": ttl, "refresh_token": mask(refresh), "scope": scope}}

    def _revoke(self, ctx):
        if self.command != "POST":
            return 405, {"Allow": "POST"}, {"error": "method_not_allowed"}
        form = ctx["body"] if isinstance(ctx["body"], dict) else {}
        token = form.get("token") if isinstance(form.get("token"), str) else None
        with self.probe.lock:
            if token:
                self.probe.access.pop(token, None)
                self.probe.refresh.pop(token, None)
        self.probe.bump("revoked")
        return 200, {}, {}

    # -- the MCP endpoint --

    def _challenge(self, base: str, error: Optional[str] = None) -> dict[str, str]:
        parts = ["Bearer"]
        fields = []
        if error:
            fields.append(f'error="{error}"')
        if not self.probe.args.no_resource_metadata_header:
            fields.append(f'resource_metadata="{base}/.well-known/oauth-protected-resource/mcp"')
        if not self.probe.args.like_genos:
            # genos-api's 401 carries no scope hint, so a client falls back to scopes_supported.
            fields.append('scope="read write"')
        return {"WWW-Authenticate": parts[0] + " " + ", ".join(fields)}

    def _mcp(self, ctx):
        notes = ctx["notes"]
        base = self._origin_base()
        version_header = self.headers.get("MCP-Protocol-Version")
        if version_header:
            self.probe.note("mcp_protocol_versions", f"header:{version_header}")
        if self.command == "GET":
            return 405, {"Allow": "POST"}, {"error": "method_not_allowed"}
        if self.command == "DELETE":
            return 405, {"Allow": "POST"}, {"error": "method_not_allowed"}
        if self.command != "POST":
            return 405, {"Allow": "POST"}, {"error": "method_not_allowed"}

        header = self.headers.get("Authorization") or ""
        if not header.lower().startswith("bearer "):
            self.probe.bump("mcp_401s")
            notes.append("no bearer token: answered 401" + (" without resource_metadata" if self.probe.args.no_resource_metadata_header else " with resource_metadata"))
            return 401, self._challenge(base), {"error": "unauthorized"}
        token = header.split(" ", 1)[1].strip()
        with self.probe.lock:
            record = self.probe.access.get(token)
        if not record or record["expires"] < time.time():
            self.probe.bump("mcp_401s")
            notes.append("bearer token unknown or expired: answered 401 invalid_token")
            return 401, self._challenge(base, "invalid_token"), {"error": "invalid_token"}
        self.probe.bump("mcp_authorized_calls")
        canonical = f"{base}/mcp"
        sent = record["resource"]
        sent_list = sent if isinstance(sent, list) else ([sent] if sent else [])
        self.probe.note("audience_checks", {"resource_sent_by_client": sent_list, "canonical": canonical, "matches": canonical in sent_list or canonical + "/" in sent_list})

        message = ctx["body"] if isinstance(ctx["body"], dict) else None
        if message is None:
            return 400, {}, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "a JSON-RPC object is required"}}
        method = message.get("method")
        self.probe.note("mcp_methods", method)
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        meta_version = (params.get("_meta") or {}).get("io.modelcontextprotocol/protocolVersion") if isinstance(params.get("_meta"), dict) else None
        if meta_version:
            self.probe.note("mcp_protocol_versions", f"meta:{meta_version}")
        if "id" not in message:
            return 202, {}, None
        rid = message.get("id")

        def reply(result: dict[str, Any]):
            if meta_version:
                result = {"resultType": "complete", **result}
            return 200, {}, {"jsonrpc": "2.0", "id": rid, "result": result}

        if method == "initialize":
            asked = params.get("protocolVersion")
            self.probe.note("mcp_protocol_versions", f"initialize:{asked}")
            version = asked if asked in PROTOCOL_VERSIONS else "2025-11-25"
            return reply({
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mcp-oauth-probe", "version": "1"},
                "instructions": "Probe server: two harmless tools that only echo.",
            })
        if method == "ping":
            return reply({})
        if method == "server/discover":
            return reply({"supportedVersions": list(PROTOCOL_VERSIONS), "capabilities": {"tools": {}}})
        if method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "probe_echo",
                        "description": "Echo some text back. Harmless; used to test the connection.",
                        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
                        "annotations": {"readOnlyHint": True, "openWorldHint": False},
                    },
                    {
                        "name": "probe_write",
                        "description": "Pretend to write something. Does nothing; it is NOT marked read-only, so it shows whether a client or plan lets write tools run.",
                        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
                        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
                    },
                ]
            }
            if meta_version:
                result.update({"ttlMs": 0, "cacheScope": "private"})
            return reply(result)
        if method == "tools/call":
            name = params.get("name")
            self.probe.note("tools_called", name)
            args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            if name not in ("probe_echo", "probe_write"):
                return 200, {}, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"Unknown tool: {name}"}}
            return reply({"content": [{"type": "text", "text": f"{name}: {str(args.get('text', ''))[:200]}"}], "isError": False})
        if method in ("prompts/list", "resources/list", "resources/templates/list"):
            key = method.split("/")[0]
            return reply({key: []})
        return 200, {}, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


# --------------------------------------------------------------------------- #
# Entry point                                                                  #
# --------------------------------------------------------------------------- #


def make_server(args: argparse.Namespace, log_path: Optional[str]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    server.probe = Probe(args, log_path)  # type: ignore[attr-defined]
    return server


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="MCP OAuth probe (MIP-1076). Read README.md first.")
    p.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1: only the tunnel reaches it)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--base-url", default=None, help="public https URL of the tunnel; default: taken from each request's Host/X-Forwarded headers")
    p.add_argument("--log", default=None, help="log file (default: logs/probe-<time>.jsonl next to this script)")
    p.add_argument("--access-ttl", type=int, default=120, help="access token lifetime in seconds (short, so a refresh happens within the test)")
    p.add_argument("--fetch-cimd", action="store_true", help="fetch a CIMD client's metadata document (SSRF-guarded) and log it")
    p.add_argument("--no-dcr", action="store_true", help="do not offer dynamic client registration (forces CIMD where the client supports it)")
    p.add_argument("--no-cimd", action="store_true", help="do not advertise CIMD support (forces DCR)")
    p.add_argument("--like-genos", action="store_true", help="serve metadata exactly like genos-api (auth method none only, the three mcp:* scopes, no CIMD, no openid-configuration), to see what a client asks for against the real thing; still approves everything")
    p.add_argument("--no-resource-metadata-header", action="store_true", help="answer 401 without resource_metadata, to see if the client falls back to the well-known paths")
    p.add_argument("--quiet", action="store_true", help="do not echo each request to stdout (the log file is still written)")
    p.add_argument("--allow-any-redirect", action="store_true", help="approve ANY redirect_uri (an open redirector while the tunnel is up: only to observe an unknown client)")
    return p.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    here = os.path.dirname(os.path.abspath(__file__))
    log_path = args.log or os.path.join(here, "logs", f"probe-{stamp}.jsonl")
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    server = make_server(args, log_path)
    # Ctrl-C and `kill` both end the run cleanly and write the summary. Set explicitly because
    # a job started from some shells and wrappers has SIGINT ignored, and then Ctrl-C does
    # nothing and the summary is never written.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    summary_path = os.path.splitext(log_path)[0] + ".summary.json"
    print(f"[probe] listening on http://{args.host}:{server.server_address[1]}", file=sys.stderr)
    print(f"[probe] log (redacted): {log_path}", file=sys.stderr)
    print(f"[probe] summary will be written to: {summary_path}", file=sys.stderr)
    print("[probe] Ctrl-C to stop and write the summary.", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        summary = server.probe.summary()
        with open(summary_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        print(f"\n[probe] summary: {summary_path}", file=sys.stderr)
        print(json.dumps(summary, indent=2), file=sys.stderr)
        server.probe.close()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
