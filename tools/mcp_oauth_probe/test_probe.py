"""Tests for the MCP OAuth probe (MIP-1076). Standard library only:

    python3 -m unittest tools/mcp_oauth_probe/test_probe.py -v      (from the repo root)
    python3 -m unittest test_probe -v                                (from this folder)

The probe is exposed to the internet while a tunnel is up, so the two things that must not
be wrong are tested hardest: secrets never reach the log (`TestRedaction`, and the end-to-end
test that greps the log FILE for every secret it handed out), and the fetch of a client's
metadata URL cannot be pointed at the machine's own network (`TestSsrfGuard`).

The end-to-end test runs the real server on 127.0.0.1 with an ephemeral port: nothing here
touches the network beyond loopback.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import probe

SECRET = "s3cr3t-value-that-is-long-enough-to-matter-0123456789"


def fake_jwt() -> str:
    """A JWT-shaped string, built at run time. It is made up, but a literal one in the source
    trips secret scanners (gitleaks' `jwt` rule), and the probe must mask the SHAPE."""

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return ".".join([b64(b'{"alg":"RS256"}'), b64(b'{"sub":"1234567890"}'), b64(b"signature-bytes")])


class TestRedaction(unittest.TestCase):
    def test_authorization_header_keeps_the_scheme_and_masks_the_token(self):
        out = probe.redact_obj({"authorization": f"Bearer {SECRET}"})["authorization"]
        self.assertTrue(out.startswith("Bearer s3cr3t"))
        self.assertNotIn(SECRET, out)
        self.assertIn(f"[{len(SECRET)}]", out)

    def test_basic_credentials_are_masked_whatever_they_are(self):
        out = probe.redact_obj({"authorization": "Basic " + base64.b64encode(b"client:supersecretvalue").decode()})["authorization"]
        self.assertTrue(out.startswith("Basic "))
        self.assertNotIn("supersecretvalue", out)
        self.assertNotIn(base64.b64encode(b"client:supersecretvalue").decode(), out)

    def test_every_kind_of_credential_is_masked_by_its_name(self):
        for key in (
            "access_token", "refresh_token", "id_token", "token", "code", "code_verifier",
            "client_secret", "client_assertion", "registration_access_token", "password",
            "Cookie", "Set-Cookie", "X-Api-Key", "x-auth-token", "api_key", "session_id",
            "Authorization",
        ):
            out = probe.redact_obj({key: SECRET})[key]
            self.assertNotIn(SECRET, out, key)
            self.assertNotEqual(out, SECRET, key)

    def test_only_the_first_six_characters_and_the_length_survive(self):
        out = probe.redact_obj({"access_token": SECRET})["access_token"]
        self.assertEqual(out, f"{SECRET[:6]}…[{len(SECRET)}]")

    def test_a_short_secret_shows_nothing_but_its_length(self):
        """Six characters of an eight-character secret is most of it."""
        for short in ("abcd", "12345678", "abcdefghijkl"):
            out = probe.redact_obj({"code": short})["code"]
            self.assertEqual(out, f"[redacted:{len(short)}]")
            self.assertNotIn(short[:3], out)

    def test_what_the_table_needs_is_left_alone(self):
        data = {
            "client_id": "https://claude.ai/oauth/client.json",
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "state": "abc123",
            "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
            "code_challenge_method": "S256",
            "resource": "https://example.trycloudflare.com/mcp",
            "scope": "read write offline_access",
            "grant_type": "authorization_code",
            "token_type": "Bearer",
            "token_endpoint_auth_method": "none",
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "user-agent": "Claude-User/1.0",
            "origin": "https://claude.ai",
        }
        self.assertEqual(probe.redact_obj(data), data)

    def test_a_secret_nested_in_a_body_is_found(self):
        out = probe.redact_obj({"outer": {"inner": [{"refresh_token": SECRET}]}, "list": [{"client_secret": SECRET}]})
        self.assertNotIn(SECRET, json.dumps(out))

    def test_everything_under_a_sensitive_key_is_masked_even_nested(self):
        out = probe.redact_obj({"credentials": {"a": SECRET, "b": [SECRET + "x"]}})
        self.assertNotIn(SECRET, json.dumps(out))

    def test_a_jwt_is_masked_even_under_an_innocent_key(self):
        jwt = fake_jwt()
        out = probe.redact_obj({"note": jwt, "list": [jwt]})
        self.assertNotIn(jwt, json.dumps(out))

    def test_non_string_secrets_are_masked_too(self):
        out = probe.redact_obj({"client_secret": 1234567890123456789})
        self.assertNotIn("1234567890123456789", json.dumps(out))

    def test_the_target_masks_the_query_but_keeps_the_path(self):
        pairs = [("code_challenge", "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"), ("code", SECRET), ("state", "xyz")]
        out = probe.redacted_target("/authorize", pairs)
        self.assertTrue(out.startswith("/authorize?"))
        self.assertNotIn(SECRET, out)
        self.assertIn("state=xyz", out)
        self.assertIn("code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", out)

    def test_a_target_without_a_query_is_just_the_path(self):
        self.assertEqual(probe.redacted_target("/mcp", []), "/mcp")

    def test_a_very_long_ordinary_string_is_cut(self):
        out = probe.redact_obj({"note": "x" * 5000})["note"]
        self.assertLess(len(out), 700)

    def test_none_and_booleans_pass_through(self):
        self.assertEqual(probe.redact_obj({"a": None, "b": True, "token": None, "code": False}), {"a": None, "b": True, "token": None, "code": False})


class TestSsrfGuard(unittest.TestCase):
    def public(self, host):
        return ["93.184.216.34"]

    def test_private_loopback_link_local_and_friends_are_refused(self):
        for addr in (
            "10.0.0.1", "10.255.255.255", "172.16.0.1", "172.31.255.255", "192.168.1.1",
            "127.0.0.1", "127.255.255.254", "169.254.169.254", "169.254.0.1", "100.64.0.1", "100.127.255.255",
            "0.0.0.0", "224.0.0.1", "255.255.255.255", "240.0.0.1", "192.0.2.1", "198.51.100.1",
            "::1", "::", "fe80::1", "fc00::1", "fd12:3456::1", "ff02::1", "::ffff:127.0.0.1",
            "::ffff:10.0.0.1", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "64:ff9b::a9fe:a9fe",
            "2002:7f00:1::1", "2002:a9fe:a9fe::1", "not-an-ip", "",
        ):
            self.assertFalse(probe.is_public_address(addr), addr)

    def test_public_addresses_pass(self):
        for addr in ("1.1.1.1", "8.8.8.8", "93.184.216.34", "2606:4700:4700::1111", "2001:4860:4860::8888", "::ffff:8.8.8.8"):
            self.assertTrue(probe.is_public_address(addr), addr)

    def test_a_public_ipv4_inside_an_ipv6_wrapper_is_judged_by_the_ipv4(self):
        """Proves the wrappers are looked THROUGH, not just refused: a public address inside
        NAT64 or 6to4 is public, a private one inside the same wrapper is not."""
        self.assertTrue(probe.is_public_address("64:ff9b::808:808"))  # 8.8.8.8
        self.assertFalse(probe.is_public_address("64:ff9b::a00:1"))  # 10.0.0.1
        self.assertTrue(probe.is_public_address("2002:808:808::1"))  # 8.8.8.8 via 6to4
        self.assertFalse(probe.is_public_address("2002:a00:1::1"))  # 10.0.0.1 via 6to4

    def test_a_good_url_is_accepted_and_its_address_returned(self):
        host, port, path, addrs = probe.check_metadata_url("https://example.com/oauth/client.json", self.public)
        self.assertEqual((host, port, path, addrs), ("example.com", 443, "/oauth/client.json", ["93.184.216.34"]))

    def test_a_query_string_is_kept_in_the_path(self):
        self.assertEqual(probe.check_metadata_url("https://example.com/c.json?v=2", self.public)[2], "/c.json?v=2")

    def refused(self, url, resolver=None):
        with self.assertRaises(probe.UnsafeURL, msg=url):
            probe.check_metadata_url(url, resolver or self.public)

    def test_the_shape_of_the_url_is_policed(self):
        for url in (
            "http://example.com/client.json",
            "ftp://example.com/client.json",
            "file:///etc/passwd",
            "https://user:pw@example.com/client.json",
            "https://user@example.com/client.json",
            "https://example.com/client.json#frag",
            "https://example.com",
            "https://example.com/",
            "https://example.com:8443/client.json",
            "https://example.com:80/client.json",
            "https:///client.json",
            "//example.com/client.json",
            "",
            None,
            12345,
            "https://example.com/" + "a" * 3000,
        ):
            self.refused(url)

    def test_ip_literals_for_the_internal_network_are_refused_without_a_lookup(self):
        def must_not_resolve(host):
            raise AssertionError("an IP literal must not be looked up")

        for url in (
            "https://127.0.0.1/client.json",
            "https://10.0.0.5/client.json",
            "https://169.254.169.254/latest/meta-data/",
            "https://[::1]/client.json",
            "https://[fe80::1]/client.json",
            "https://[::ffff:127.0.0.1]/client.json",
            "https://100.64.0.1/client.json",
        ):
            self.refused(url, must_not_resolve)

    def test_local_names_are_refused_before_any_lookup(self):
        def must_not_resolve(host):
            raise AssertionError("should have been refused by name")

        for url in ("https://localhost/c.json", "https://LOCALHOST/c.json", "https://app.localhost/c.json", "https://printer.local/c.json", "https://db.internal/c.json"):
            self.refused(url, must_not_resolve)

    def test_a_name_that_resolves_inward_is_refused(self):
        for address in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "192.168.0.10"):
            self.refused("https://innocent.example.com/c.json", lambda host, a=address: [a])

    def test_one_private_answer_among_public_ones_is_enough_to_refuse(self):
        """The shape of a DNS rebinding setup: a public answer to pass the check, a private
        one to be connected to."""
        self.refused("https://rebind.example.com/c.json", lambda host: ["93.184.216.34", "127.0.0.1"])
        self.refused("https://rebind.example.com/c.json", lambda host: ["127.0.0.1", "93.184.216.34"])

    def test_a_name_that_does_not_resolve_is_refused(self):
        def nxdomain(host):
            raise probe.UnsafeURL("cannot resolve")

        self.refused("https://nope.example.com/c.json", nxdomain)
        self.refused("https://empty.example.com/c.json", lambda host: [])

    def test_the_system_resolver_cannot_be_fooled_by_an_alternate_ip_spelling(self):
        """`2130706433`, `0x7f000001` and `127.1` are all 127.0.0.1 to a resolver."""
        for host in ("2130706433", "0x7f000001", "127.1", "017700000001"):
            with self.assertRaises(probe.UnsafeURL, msg=host):
                probe.check_metadata_url(f"https://{host}/client.json")

    # -- the fetch itself, with the network replaced --

    def opener(self, status=200, body=None, headers=None):
        data = body if body is not None else json.dumps({"client_id": "https://example.com/c.json", "redirect_uris": ["https://example.com/cb"]}).encode()
        calls = []

        def run(host, port, path, ip, timeout, max_bytes):
            calls.append((host, port, path, ip))
            return status, headers or {}, data

        run.calls = calls
        return run

    def fetch(self, opener, url="https://example.com/c.json"):
        return probe.fetch_client_metadata(url, resolver=self.public, opener=opener)

    def test_a_good_document_is_returned_and_the_connection_goes_to_the_checked_address(self):
        opener = self.opener()
        doc = self.fetch(opener)
        self.assertEqual(doc["redirect_uris"], ["https://example.com/cb"])
        self.assertEqual(opener.calls, [("example.com", 443, "/c.json", "93.184.216.34")])

    def test_a_redirect_is_not_followed(self):
        for status in (301, 302, 303, 307, 308):
            with self.assertRaises(probe.UnsafeURL, msg=status):
                self.fetch(self.opener(status=status, headers={"location": "http://169.254.169.254/"}))

    def test_a_non_200_is_refused(self):
        for status in (204, 400, 404, 500):
            with self.assertRaises(probe.UnsafeURL, msg=status):
                self.fetch(self.opener(status=status))

    def test_an_oversized_body_is_refused_even_when_it_is_valid_json(self):
        url = "https://example.com/c.json"
        body = json.dumps({"client_id": url, "redirect_uris": ["https://x/cb"], "pad": "x" * 70000}).encode()
        with self.assertRaisesRegex(probe.UnsafeURL, "too large"):
            self.fetch(self.opener(body=body), url)
        small = json.dumps({"client_id": url, "redirect_uris": ["https://x/cb"]}).encode()
        self.assertEqual(self.fetch(self.opener(body=small), url)["client_id"], url)

    def test_the_connection_goes_to_the_address_that_was_checked_not_to_a_fresh_lookup(self):
        """The defence against DNS rebinding: resolve once, check, connect to THAT address.
        Nothing here touches the network: the socket call is replaced and records its target."""
        connected = []

        def fake_create_connection(address, timeout=None, **kwargs):
            connected.append(address)
            raise OSError("stop here: this test only wants to see where it would connect")

        original = probe.socket.create_connection
        probe.socket.create_connection = fake_create_connection
        try:
            with self.assertRaises(OSError):
                probe.fetch_client_metadata("https://example.com/c.json", resolver=self.public)
            with self.assertRaises(OSError):
                probe._https_get_pinned("example.com", 443, "/c.json", "93.184.216.34", 1.0, 100)
        finally:
            probe.socket.create_connection = original
        self.assertEqual(connected, [("93.184.216.34", 443), ("93.184.216.34", 443)])

    def test_a_document_that_is_not_json_or_not_an_object_is_refused(self):
        for body in (b"<html>", b"\xff\xfe", b"[1,2]", b'"text"', b"null"):
            with self.assertRaises(probe.UnsafeURL, msg=body):
                self.fetch(self.opener(body=body))

    def test_the_documents_client_id_must_be_the_url_it_came_from(self):
        for claimed in ("https://evil.example/c.json", "https://example.com/c.json/", "https://example.com/other.json", None):
            body = json.dumps({"client_id": claimed, "redirect_uris": ["https://x/cb"]}).encode()
            with self.assertRaises(probe.UnsafeURL, msg=claimed):
                self.fetch(self.opener(body=body))

    def test_an_unsafe_url_never_reaches_the_opener(self):
        opener = self.opener()
        with self.assertRaises(probe.UnsafeURL):
            probe.fetch_client_metadata("https://127.0.0.1/c.json", resolver=self.public, opener=opener)
        self.assertEqual(opener.calls, [])


class TestPkce(unittest.TestCase):
    def test_the_rfc_7636_example(self):
        self.assertEqual(probe.pkce_s256("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")


class EndToEnd(unittest.TestCase):
    """The real server, on loopback, driven the way a client drives it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.log_path = os.path.join(cls.tmp.name, "probe.jsonl")
        cls.args = probe.parse_args(["--port", "0", "--access-ttl", "120", "--quiet"])
        cls.server = probe.make_server(cls.args, cls.log_path)
        cls.port = cls.server.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.probe.close()
        cls.server.server_close()
        cls.tmp.cleanup()

    # -- helpers --

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    def call(self, method, path, *, body=None, headers=None, form=None):
        data = None
        headers = dict(headers or {})
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        elif body is not None:
            data = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        opener = urllib.request.build_opener(self._NoRedirect)
        try:
            resp = opener.open(req, timeout=10)
        except urllib.error.HTTPError as err:
            resp = err
        raw = resp.read()
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = raw.decode()
        return resp.status if hasattr(resp, "status") else resp.code, dict(resp.headers), parsed

    def rpc(self, method, params=None, token=None, rid=1, headers=None):
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {token}"
        message = {"jsonrpc": "2.0", "method": method}
        if rid is not None:
            message["id"] = rid
        if params:
            message["params"] = params
        return self.call("POST", "/mcp", body=message, headers=h)

    def authorize(self, client_id, redirect_uri, verifier, **extra):
        challenge = probe.pkce_s256(verifier)
        params = {
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": "st4te",
            "scope": "read write", "resource": f"{self.base}/mcp", **extra,
        }
        status, headers, _ = self.call("GET", "/authorize?" + urllib.parse.urlencode(params))
        return status, headers

    def full_flow(self, client_id, redirect_uri):
        verifier = "v" * 50 + "abc"
        status, headers = self.authorize(client_id, redirect_uri, verifier)
        self.assertEqual(status, 302, headers)
        loc = urllib.parse.urlsplit(headers["Location"])
        query = dict(urllib.parse.parse_qsl(loc.query))
        self.assertEqual(query["state"], "st4te")
        self.assertEqual(query["iss"], self.base)
        status, _, tokens = self.call("POST", "/token", form={
            "grant_type": "authorization_code", "code": query["code"], "redirect_uri": redirect_uri,
            "client_id": client_id, "code_verifier": verifier, "resource": f"{self.base}/mcp",
        })
        self.assertEqual(status, 200, tokens)
        return query["code"], verifier, tokens

    # -- discovery --

    def test_an_unauthenticated_mcp_call_is_a_401_that_points_at_the_metadata(self):
        status, headers, _ = self.rpc("tools/list")
        self.assertEqual(status, 401)
        challenge = headers["WWW-Authenticate"]
        self.assertTrue(challenge.startswith("Bearer "))
        self.assertIn(f'resource_metadata="{self.base}/.well-known/oauth-protected-resource/mcp"', challenge)

    def test_protected_resource_metadata_at_the_root_and_the_path_forms(self):
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            status, _, doc = self.call("GET", path)
            self.assertEqual(status, 200, path)
            self.assertEqual(doc["resource"], f"{self.base}/mcp")
            self.assertEqual(doc["authorization_servers"], [self.base])

    def test_authorization_server_metadata_under_every_discovery_spelling(self):
        for path in (
            "/.well-known/oauth-authorization-server",
            "/.well-known/oauth-authorization-server/mcp",
            "/.well-known/openid-configuration",
            "/.well-known/openid-configuration/mcp",
            "/mcp/.well-known/openid-configuration",
        ):
            status, _, doc = self.call("GET", path)
            self.assertEqual(status, 200, path)
            self.assertEqual(doc["issuer"], self.base)
            self.assertEqual(doc["code_challenge_methods_supported"], ["S256"])
            self.assertTrue(doc["client_id_metadata_document_supported"])
            self.assertEqual(doc["registration_endpoint"], f"{self.base}/register")
            self.assertTrue(doc["authorization_response_iss_parameter_supported"])
            self.assertIn("none", doc["token_endpoint_auth_methods_supported"])
            self.assertIn("offline_access", doc["scopes_supported"])

    def test_a_tunnel_in_front_changes_the_urls_it_advertises(self):
        status, _, doc = self.call("GET", "/.well-known/oauth-authorization-server", headers={"X-Forwarded-Host": "abc.trycloudflare.com", "X-Forwarded-Proto": "https"})
        self.assertEqual(doc["issuer"], "https://abc.trycloudflare.com")
        self.assertEqual(doc["token_endpoint"], "https://abc.trycloudflare.com/token")

    # -- registration and the whole flow --

    def test_dynamic_registration_accepts_a_client_and_records_it(self):
        status, _, reg = self.call("POST", "/register", body={"client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"], "grant_types": ["authorization_code", "refresh_token"], "token_endpoint_auth_method": "none"})
        self.assertEqual(status, 201)
        self.assertTrue(reg["client_id"].startswith("dcr_"))
        self.assertNotIn("client_secret", reg)
        status, _, reg2 = self.call("POST", "/register", body={"redirect_uris": ["https://x.example/cb"], "token_endpoint_auth_method": "client_secret_post"})
        self.assertIn("client_secret", reg2)

    def test_registration_without_redirect_uris_is_refused(self):
        status, _, body = self.call("POST", "/register", body={"client_name": "x"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "invalid_redirect_uri")

    def test_the_whole_flow_with_pkce_then_a_tool_call_then_a_rotating_refresh(self):
        _, _, reg = self.call("POST", "/register", body={"client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
        code, verifier, tokens = self.full_flow(reg["client_id"], "https://claude.ai/api/mcp/auth_callback")
        access, refresh = tokens["access_token"], tokens["refresh_token"]
        self.assertEqual(tokens["token_type"], "Bearer")
        self.assertEqual(tokens["expires_in"], 120)

        status, _, init = self.rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}}, token=access)
        self.assertEqual(status, 200)
        self.assertEqual(init["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(self.rpc("notifications/initialized", token=access, rid=None)[0], 202)
        _, _, listed = self.rpc("tools/list", token=access)
        self.assertEqual([t["name"] for t in listed["result"]["tools"]], ["probe_echo", "probe_write"])
        self.assertTrue(listed["result"]["tools"][0]["annotations"]["readOnlyHint"])
        self.assertFalse(listed["result"]["tools"][1]["annotations"]["readOnlyHint"])
        _, _, called = self.rpc("tools/call", {"name": "probe_echo", "arguments": {"text": "hi"}}, token=access)
        self.assertEqual(called["result"]["content"][0]["text"], "probe_echo: hi")

        # a code is single use
        status, _, again = self.call("POST", "/token", form={"grant_type": "authorization_code", "code": code, "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "code_verifier": verifier})
        self.assertEqual((status, again["error"]), (400, "invalid_grant"))

        # refresh rotates: the new pair works, the old refresh token does not
        status, _, fresh = self.call("POST", "/token", form={"grant_type": "refresh_token", "refresh_token": refresh})
        self.assertEqual(status, 200)
        self.assertNotEqual(fresh["refresh_token"], refresh)
        self.assertEqual(self.rpc("tools/list", token=fresh["access_token"])[0], 200)
        status, _, reuse = self.call("POST", "/token", form={"grant_type": "refresh_token", "refresh_token": refresh})
        self.assertEqual((status, reuse["error"]), (400, "invalid_grant"))

        # revoke
        self.call("POST", "/revoke", form={"token": fresh["access_token"]})
        self.assertEqual(self.rpc("tools/list", token=fresh["access_token"])[0], 401)

    def test_a_wrong_pkce_verifier_is_refused(self):
        verifier = "w" * 60
        status, headers = self.authorize("someclient", "https://chatgpt.com/connector_platform_oauth_redirect", verifier)
        code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(headers["Location"]).query))["code"]
        status, _, body = self.call("POST", "/token", form={"grant_type": "authorization_code", "code": code, "redirect_uri": "https://chatgpt.com/connector_platform_oauth_redirect", "code_verifier": "not-the-verifier-" + "x" * 30})
        self.assertEqual((status, body["error"]), (400, "invalid_grant"))

    def test_a_redirect_uri_that_does_not_match_is_refused_at_the_token_endpoint(self):
        verifier = "u" * 60
        _, headers = self.authorize("c2", "https://claude.ai/api/mcp/auth_callback", verifier)
        code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(headers["Location"]).query))["code"]
        status, _, body = self.call("POST", "/token", form={"grant_type": "authorization_code", "code": code, "redirect_uri": "https://claude.ai/other", "code_verifier": verifier})
        self.assertEqual((status, body["error"]), (400, "invalid_grant"))

    def test_an_unknown_redirect_is_refused_so_the_probe_is_not_an_open_redirector(self):
        status, _ = self.authorize("c3", "https://evil.example.com/steal", "z" * 60)
        self.assertEqual(status, 400)

    def test_registering_a_redirect_does_not_make_it_allowed(self):
        """DCR accepts anything, so honouring a registered redirect would let any visitor
        register a URL and use the probe to bounce people to it."""
        _, _, reg = self.call("POST", "/register", body={"redirect_uris": ["https://evil.example.com/steal"]})
        status, headers = self.authorize(reg["client_id"], "https://evil.example.com/steal", "r" * 60)
        self.assertEqual(status, 400)
        self.assertNotIn("Location", headers)
        # ...but the attempt is on record, which is what the probe is for
        _, _, summary = self.call("GET", "/_probe/summary")
        self.assertIn("https://evil.example.com/steal", summary["redirect_uris_seen"])
        self.assertTrue(any(a["redirect_uri"] == "https://evil.example.com/steal" and a["redirect_uri_registered"] for a in summary["authorize_requests"]))

    def test_the_known_redirects_and_loopback_are_allowed(self):
        for uri in (
            "https://claude.ai/api/mcp/auth_callback",
            "https://chatgpt.com/connector_platform_oauth_redirect",
            "https://chatgpt.com/connector/oauth/abc123",
            "http://localhost:3118/callback",
            "http://127.0.0.1:41234/callback",
        ):
            status, headers = self.authorize("c4", uri, "y" * 60)
            self.assertEqual(status, 302, uri)
            self.assertTrue(headers["Location"].startswith(uri))

    def test_a_lookalike_redirect_is_not_the_known_one(self):
        for uri in ("https://claude.ai.evil.example/api/mcp/auth_callback", "https://chatgpt.com.evil.example/connector/oauth/x", "http://localhost.evil.example/cb", "https://claude.ai/api/mcp/auth_callback/../x"):
            status, _ = self.authorize("c5", uri, "x" * 60)
            self.assertEqual(status, 400, uri)

    def test_a_grant_type_the_probe_does_not_do_is_refused(self):
        status, _, body = self.call("POST", "/token", form={"grant_type": "client_credentials"})
        self.assertEqual((status, body["error"]), (400, "unsupported_grant_type"))

    def test_a_bad_bearer_token_is_a_401_invalid_token(self):
        status, headers, _ = self.rpc("tools/list", token="not-a-token")
        self.assertEqual(status, 401)
        self.assertIn('error="invalid_token"', headers["WWW-Authenticate"])

    def test_get_on_the_mcp_endpoint_is_405(self):
        self.assertEqual(self.call("GET", "/mcp")[0], 405)

    # -- the summary --

    def test_the_summary_is_local_only(self):
        status, _, body = self.call("GET", "/_probe/summary")
        self.assertEqual(status, 200)
        self.assertIn("registration_methods_seen", body)
        status, _, _ = self.call("GET", "/_probe/summary", headers={"X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(status, 404)
        status, _, _ = self.call("GET", "/_probe/summary", headers={"Cf-Connecting-Ip": "203.0.113.9"})
        self.assertEqual(status, 404)

    # -- the log: the point of the exercise, and the thing that must not leak --

    def test_no_secret_the_probe_handed_out_or_received_is_in_the_log_file(self):
        _, _, reg = self.call("POST", "/register", body={"redirect_uris": ["https://claude.ai/api/mcp/auth_callback"], "token_endpoint_auth_method": "client_secret_post"})
        verifier = "q" * 64
        _, headers = self.authorize(reg["client_id"], "https://claude.ai/api/mcp/auth_callback", verifier)
        code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(headers["Location"]).query))["code"]
        _, _, tokens = self.call("POST", "/token", form={"grant_type": "authorization_code", "code": code, "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "code_verifier": verifier, "client_id": reg["client_id"], "client_secret": reg["client_secret"]})
        self.call("POST", "/token", form={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_secret": reg["client_secret"]})
        self.rpc("tools/list", token=tokens["access_token"], headers={"Cookie": f"session={SECRET}", "X-Api-Key": SECRET})
        self.call("POST", "/revoke", form={"token": tokens["access_token"]})

        with open(self.log_path, encoding="utf-8") as fh:
            log = fh.read()
        for name, secret in (
            ("code", code), ("code_verifier", verifier), ("access_token", tokens["access_token"]),
            ("refresh_token", tokens["refresh_token"]), ("client_secret", reg["client_secret"]), ("cookie/api key", SECRET),
        ):
            self.assertNotIn(secret, log, f"{name} leaked into the log")
        # ...but what we are here to learn is in it
        self.assertIn("claude.ai/api/mcp/auth_callback", log)
        self.assertIn("code_challenge", log)
        records = [json.loads(line) for line in log.splitlines()]
        self.assertTrue(all("ts" in r and "target" in r and "headers" in r for r in records))
        bearer = [r for r in records if r["path"] == "/mcp" and r["headers"].get("authorization", "").startswith("Bearer ")]
        self.assertTrue(bearer)
        self.assertRegex(bearer[-1]["headers"]["authorization"], r"^Bearer .{6}…\[\d+\]$")

    def test_the_summary_answers_the_table(self):
        _, _, reg = self.call("POST", "/register", body={"client_name": "Probe", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
        _, _, tokens = self.full_flow(reg["client_id"], "https://claude.ai/api/mcp/auth_callback")
        self.call("POST", "/token", form={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]})
        self.rpc("initialize", {"protocolVersion": "2025-11-25"}, token=tokens["access_token"], headers={"MCP-Protocol-Version": "2025-11-25"})
        self.call("GET", "/.well-known/oauth-protected-resource/mcp", headers={"User-Agent": "TestClient/9", "Origin": "https://claude.ai"})
        _, _, summary = self.call("GET", "/_probe/summary")
        self.assertIn("DCR", summary["registration_methods_seen"])
        self.assertIn("https://claude.ai/api/mcp/auth_callback", summary["redirect_uris_seen"])
        self.assertGreaterEqual(summary["refresh_token_used"], 1)
        self.assertTrue(any(a["resource"] == f"{self.base}/mcp" for a in summary["authorize_requests"]))
        self.assertTrue(any(a["matches"] for a in summary["audience_checks"]))
        self.assertIn("header:2025-11-25", summary["mcp_protocol_versions_seen"])
        self.assertIn("initialize:2025-11-25", summary["mcp_protocol_versions_seen"])
        self.assertIn("https://claude.ai", summary["origins"])
        self.assertIn("TestClient/9", summary["user_agents"])
        self.assertIn("none", summary["token_auth_methods_seen"])
        self.assertIn("/.well-known/oauth-protected-resource/mcp", summary["protected_resource_metadata_requests_in_order"])


class TestFlags(unittest.TestCase):
    def serve(self, *flags):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = probe.make_server(probe.parse_args(["--port", "0", "--quiet", *flags]), os.path.join(tmp.name, "p.jsonl"))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.probe.close()
            server.server_close()

        self.addCleanup(stop)
        return f"http://127.0.0.1:{server.server_address[1]}"

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        """Never follow a redirect: the probe redirects to claude.ai and chatgpt.com, and a
        test must not go there."""

        def redirect_request(self, *a, **k):
            return None

    def get(self, base, path, method="GET", data=None, headers=None):
        req = urllib.request.Request(base + path, data=data, headers=headers or {}, method=method)
        try:
            resp = urllib.request.build_opener(self._NoRedirect).open(req, timeout=10)
        except urllib.error.HTTPError as err:
            resp = err
        body = resp.read()
        try:
            parsed = json.loads(body) if body else None
        except ValueError:
            parsed = body.decode("utf-8", "replace")
        return resp.code, dict(resp.headers), parsed

    def test_no_dcr_hides_the_registration_endpoint_and_refuses_it(self):
        base = self.serve("--no-dcr")
        _, _, doc = self.get(base, "/.well-known/oauth-authorization-server")
        self.assertNotIn("registration_endpoint", doc)
        self.assertTrue(doc["client_id_metadata_document_supported"])
        status, _, _ = self.get(base, "/register", "POST", b"{}", {"Content-Type": "application/json"})
        self.assertEqual(status, 404)

    def test_no_cimd_hides_the_cimd_flag_and_keeps_dcr(self):
        base = self.serve("--no-cimd")
        _, _, doc = self.get(base, "/.well-known/oauth-authorization-server")
        self.assertNotIn("client_id_metadata_document_supported", doc)
        self.assertIn("registration_endpoint", doc)

    def test_like_genos_serves_the_metadata_genos_api_serves(self):
        base = self.serve("--like-genos")
        _, _, doc = self.get(base, "/.well-known/oauth-authorization-server")
        self.assertEqual(doc["token_endpoint_auth_methods_supported"], ["none"])
        self.assertEqual(doc["revocation_endpoint_auth_methods_supported"], ["none"])
        self.assertEqual(doc["scopes_supported"], ["mcp:destructive", "mcp:read", "mcp:write"])
        self.assertIs(doc["client_id_metadata_document_supported"], False)
        self.assertIn("registration_endpoint", doc)
        _, _, resource = self.get(base, "/.well-known/oauth-protected-resource/mcp")
        self.assertEqual(resource["scopes_supported"], ["mcp:destructive", "mcp:read", "mcp:write"])

    def test_like_genos_401_has_no_scope_hint_as_genos_has_none(self):
        base = self.serve("--like-genos")
        status, headers, _ = self.get(base, "/mcp", "POST", b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}', {"Content-Type": "application/json"})
        self.assertEqual(status, 401)
        self.assertIn("resource_metadata", headers["WWW-Authenticate"])
        self.assertNotIn("scope=", headers["WWW-Authenticate"])

    def test_the_default_401_still_hints_at_scopes(self):
        base = self.serve()
        _, headers, _ = self.get(base, "/mcp", "POST", b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}', {"Content-Type": "application/json"})
        self.assertIn('scope="read write"', headers["WWW-Authenticate"])

    def test_like_genos_has_no_openid_configuration_but_still_counts_the_ask(self):
        base = self.serve("--like-genos")
        status, _, _ = self.get(base, "/.well-known/openid-configuration")
        self.assertEqual(status, 404)
        status, _, summary = self.get(base, "/_probe/summary")
        self.assertIn("/.well-known/openid-configuration", summary["as_metadata_requests_in_order"])

    def test_without_like_genos_the_probe_still_offers_everything(self):
        base = self.serve()
        _, _, doc = self.get(base, "/.well-known/oauth-authorization-server")
        self.assertIn("client_secret_post", doc["token_endpoint_auth_methods_supported"])
        self.assertIn("offline_access", doc["scopes_supported"])
        status, _, _ = self.get(base, "/.well-known/openid-configuration")
        self.assertEqual(status, 200)

    def test_no_resource_metadata_header_makes_the_401_bare(self):
        base = self.serve("--no-resource-metadata-header")
        status, headers, _ = self.get(base, "/mcp", "POST", b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}', {"Content-Type": "application/json"})
        self.assertEqual(status, 401)
        self.assertNotIn("resource_metadata", headers["WWW-Authenticate"])

    def test_a_cimd_client_is_not_fetched_without_the_flag(self):
        base = self.serve()
        params = urllib.parse.urlencode({"response_type": "code", "client_id": "https://127.0.0.1/c.json", "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "code_challenge": "x" * 43, "code_challenge_method": "S256"})
        status, headers, _ = self.get(base, "/authorize?" + params)
        self.assertIn(status, (302, 400))  # redirected: the probe never connected anywhere
        status, _, summary = self.get(base, "/_probe/summary")
        self.assertEqual(summary["registrations"], [])

    def test_a_cimd_client_pointing_inward_is_refused_even_with_the_flag(self):
        base = self.serve("--fetch-cimd")
        for client_id in ("https://127.0.0.1/c.json", "https://169.254.169.254/latest/meta-data/x", "https://localhost/c.json", "https://[::1]/c.json"):
            params = urllib.parse.urlencode({"response_type": "code", "client_id": client_id, "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "code_challenge": "x" * 43, "code_challenge_method": "S256"})
            self.get(base, "/authorize?" + params)
        _, _, summary = self.get(base, "/_probe/summary")
        self.assertEqual(summary["registrations"], [], "no document was ever fetched or recorded")


if __name__ == "__main__":
    unittest.main()
