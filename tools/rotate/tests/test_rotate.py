import datetime as dt
import http.client as http_client
import json
import os
import re
import ssl
import subprocess
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from genos_rotate import cli, http, inventory, keys, railway, secretstr
from genos_rotate.proc import run
from genos_rotate.secretstr import Secret, scrub

from .harness import OLD, PEM, RotateTest

API, COLLAB = "backend-django", "backend-collab"


class PlanTests(RotateTest):
    def test_plan_lists_every_secret_with_tier_and_due(self):
        self.assertEqual(self.rotate("plan", environment=None), 0)
        for entry in cli.catalogue()["secrets"]:
            self.assertRegex(self.text, rf"(?m)^{entry['name']}\s+{entry['tier']}\s")
        self.assertRegex(self.text, r"OPS_HEALTH_TOKEN\s+A\s+2026-11-01\s+in 60 days")
        self.assertRegex(self.text, r"STRIPE_SECRET_KEY\s+C\s+2026-06-01\s+DUE, 93 days late")
        self.assertRegex(self.text, r"JWT\s+A\s+unknown\s+DUE NOW")

    def test_due_lists_only_what_is_due(self):
        self.rotate("due", environment=None)
        self.assertNotIn("OPS_HEALTH_TOKEN", self.text)
        self.assertNotIn("WEBPUSH_VAPID", self.text)
        self.assertIn("STRIPE_SECRET_KEY", self.text)

    def test_plan_json(self):
        self.rotate("plan", "--json", environment=None)
        rows = {r["name"]: r for r in json.loads(self.text)}
        self.assertEqual(rows["OPS_HEALTH_TOKEN"]["due"], "2027-01-30")
        self.assertIsNone(rows["JWT"]["last_rotated"])

    def test_the_catalogue_is_complete(self):
        names = set()
        for entry in cli.catalogue()["secrets"]:
            self.assertIn(entry["handler"], cli.CLASSES, entry["name"])
            self.assertIn(entry["tier"], "ABC")
            self.assertTrue(entry["breaks"])
            self.assertNotIn(entry["name"], names)
            names.add(entry["name"])
            if entry["handler"] in ("guided", "openai", "resend_key", "resend_webhook"):
                self.assertTrue(entry["url"].startswith("https://"))
                self.assertTrue(entry["revoke"])
            if "format" in entry:
                re.compile(entry["format"])

    def test_the_services_are_the_ones_the_railway_file_declares(self):
        """For the four web services, the catalogue and .railway/railway.ts must agree."""
        for entry in cli.catalogue()["secrets"]:
            for name, services in entry.get("services", {}).items():
                for service in services:
                    names = cli.declared(service)
                    if names is not None:
                        self.assertIn(name, names, f"{name} on {service}")

    def test_a_variable_written_as_a_reference_counts_as_declared(self):
        self.assertIn("PG_PASSWORD", cli.declared(COLLAB))
        # A reference holds `}`: the names after it must still be read.
        names = cli.declared(API)
        self.assertLessEqual({"ALLOWED_HOSTS", "DATABASE_URL", "WEBPUSH_VAPID_PUBLIC_KEY"}, names)

    def test_the_token_switch_names_are_declared_before_they_are_set(self):
        for name in ("JWT_PUBLIC_KEY", "JWT_PRIVATE_KEY", "JWT_SIGNING_ALGORITHM", "JWT_ACCEPT_HS256",
                     "JWT_KEY_ID", "JWT_EXTRA_PUBLIC_KEYS", "DJANGO_SECRET_KEY_FALLBACKS",
                     "EXTERNAL_CRON_HEARTBEAT_TOKEN"):  # fmt: skip
            self.assertIn(name, cli.declared(API))
        for name in ("JWT_PUBLIC_KEY", "JWT_ACCEPT_HS256", "JWT_EXTRA_PUBLIC_KEYS"):
            self.assertIn(name, cli.declared(COLLAB))
        self.assertNotIn("JWT_PRIVATE_KEY", cli.declared(COLLAB))

    def test_check_reports_a_name_nobody_listed(self):
        state = self.state()
        state["services"][API]["vars"]["SURPRISE_API_KEY"] = "x"
        state["services"]["email-notify"]["vars"]["STRIPE_SECRET_KEY"] = OLD["STRIPE_SECRET_KEY"]
        self.save(state)
        self.assertEqual(self.rotate("check"), 1)
        self.assertIn("on Railway, not in the catalogue: SURPRISE_API_KEY (backend-django)", self.text)
        self.assertIn("STRIPE_SECRET_KEY is also on: email-notify", self.text)
        self.assertIn("in the catalogue, not in the inventory: TAVILY_API_KEY", self.text)
        self.assert_no_leak()


    def test_check_ignores_railways_own_database_variables(self):
        state = self.state()
        state["services"].setdefault("Postgres", {"vars": {}})["vars"]["PGPASSWORD"] = "x"
        state["services"].setdefault("Redis", {"vars": {}})["vars"]["REDIS_PASSWORD"] = "x"
        self.save(state)
        self.rotate("check")
        self.assertNotIn("Postgres", self.text)
        self.assertNotIn("Redis", self.text)

    def test_check_reports_a_key_variable_that_holds_placeholder_text(self):
        state = self.state()
        state["services"]["email-notify"]["vars"]["FIELD_ENCRYPTION_KEYS"] = "<set me>"
        state["services"]["email-notify"]["vars"]["BLIND_INDEX_KEYS"] = "${{backend-django.BLIND_INDEX_KEYS}}"
        self.save(state)
        self.rotate("check")
        self.assertIn("FIELD_ENCRYPTION_KEYS on email-notify is not a key or a reference", self.text)
        self.assertNotIn("BLIND_INDEX_KEYS on email-notify", self.text)
        self.assertNotIn("<set me>", self.text)

    def test_keyring_shape(self):
        good = str(keys.keyring_key().reveal())
        self.assertIsNone(cli.keyring_problem(good))
        self.assertIsNone(cli.keyring_problem(good + "," + good))
        self.assertIsNone(cli.keyring_problem("${{backend-django.FIELD_ENCRYPTION_KEYS}}"))
        for bad in ("", "changeme", "aGVsbG8=", "<placeholder>"):
            self.assertIsNotNone(cli.keyring_problem(bad), bad)


class HttpReasonTests(unittest.TestCase):
    def test_an_unreachable_host_says_why(self):
        import ssl
        import urllib.error

        from genos_rotate import http

        error = urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] failed"))
        self.assertIn("CERTIFICATE_VERIFY_FAILED", http._reason(error))
        self.assertTrue(http._reason(error).startswith("URLError: "))


class DryRunTests(RotateTest):
    def test_every_secret_has_a_dry_run_that_writes_nothing(self):
        for environment in (None, "test"):
            for entry in cli.catalogue()["secrets"]:
                if entry.get("absent"):
                    continue
                before = {k: v for k, v in self.state().items() if k != "argv"}
                self.output.clear()
                code = self.rotate("run", entry["name"], environment=environment)
                self.assertEqual(code, 0, f"{entry['name']}: {self.text}")
                self.assertIn("Nothing was written", self.text)
                self.assertEqual(before, {k: v for k, v in self.state().items() if k != "argv"})
        # With an environment, the health addresses are read; no vendor is called.
        self.assertEqual([c for c in self.vendors.calls if c != ("GET", "api.genosai.dev/health")], [])
        self.assertFalse((self.root / "st").exists())
        self.assert_no_leak()

    def test_a_dry_run_reads_no_secret_value(self):
        self.rotate("run", "STRIPE_SECRET_KEY", "FIELD_ENCRYPTION_KEYS", "DJANGO_SECRET_KEY")
        documents = [a[1] for a in self.state()["argv"] if a[0] == "api"]
        self.assertFalse([d for d in documents if "variables(projectId" in d])

    def test_dry_run_names_references_as_deploys_not_writes(self):
        self.openai_is_set()
        self.rotate("run", "OPENAI_API_KEY")
        self.assertIn("set OPENAI_API_KEY on backend-django\n", self.text)
        self.assertIn("deploy schedule-tick", self.text)

    def test_unknown_and_absent_names(self):
        self.assertEqual(self.rotate("run", "NOPE_KEY", environment=None), 1)
        self.assertEqual(self.rotate("run", "COHERE_API_KEY", environment=None), 1)
        self.assertIn("on no service", self.text)

    def test_apply_needs_an_environment(self):
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply", environment=None), 1)
        self.assertIn("needs --environment", self.text)


class ProductionGuardTests(RotateTest):
    def test_no_terminal_no_production(self):
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply", "--yes", environment="production"), 1)
        self.assertIn("needs a person at a terminal", self.text)
        self.assertEqual(self.state()["writes"], [])

    def test_the_phrase_must_be_typed(self):
        code = self.rotate("run", "OPS_HEALTH_TOKEN", "--apply", environment="production", tty=True, answers=["yes"])
        self.assertEqual(code, 1)
        self.assertEqual(self.state()["writes"], [])

    def test_yes_does_not_answer_in_production(self):
        """`--yes` with the phrase typed: the round still asks, and Enter means no."""
        code = self.rotate(
            "run", "OPENSEARCH_APP_PASSWORD", "--apply", "--yes", environment="production", tty=True,
            answers=["rotate OPENSEARCH_APP_PASSWORD in production", ""],
        )  # fmt: skip
        self.assertEqual(code, 1)
        self.assertIn("Run this round now?", self.text)
        self.assertEqual(self.state()["writes"], [])

    def test_fake_vendor_addresses_are_refused_in_production(self):
        self.openai_is_set()
        code = self.rotate("run", "OPENAI_API_KEY", "--config", str(self.config), environment="production")
        self.assertEqual(code, 1)
        self.assertIn("refused for production", self.text)

    def test_fake_vendor_addresses_must_be_this_machine(self):
        self.openai_is_set()
        self.config.write_text(json.dumps({"endpoints": {"https://api.openai.com": "https://evil.example"}}))
        self.assertEqual(self.rotate("run", "OPENAI_API_KEY", "--apply"), 1)
        self.assertIn("only point at this machine", self.text)

    def test_a_keyring_needs_a_copy_outside_railway_in_production(self):
        code = self.rotate(
            "run", "FIELD_ENCRYPTION_KEYS", "--apply", environment="production", tty=True,
            answers=["rotate FIELD_ENCRYPTION_KEYS in production"],
        )  # fmt: skip
        self.assertEqual(code, 1)
        self.assertIn("--escrow-command", self.text)
        self.assertEqual(self.state()["writes"], [])


class TlsServer:
    """An HTTPS server on this machine whose certificate no system trusts."""

    def __init__(self, folder: Path) -> None:
        self.cert, key = folder / "cert.pem", folder / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
             "-keyout", str(key), "-out", str(self.cert)],
            capture_output=True, check=True,
        )  # fmt: skip

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

        class Server(ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                pass  # the refused handshakes are the point

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert, key)
        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"https://127.0.0.1:{self.server.server_port}/health"


class CertificateTests(RotateTest):
    def setUp(self):
        super().setUp()
        self.tls = TlsServer(self.root)
        self.addCleanup(self.tls.server.server_close)
        self.addCleanup(self.tls.server.shutdown)
        config = json.loads(self.config.read_text())
        config["health"] = {"backend-django": self.tls.url}
        self.config.write_text(json.dumps(config))

    def python_without_certificates(self, system_files: list[str]):
        """What python.org's Python on a Mac is before "Install Certificates"."""
        os.environ.pop("SSL_CERT_FILE", None)
        os.environ.pop("SSL_CERT_DIR", None)
        empty = lambda *args, **kwargs: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # noqa: E731
        for patcher in (
            mock.patch.object(ssl, "create_default_context", empty),
            mock.patch.object(http, "SYSTEM_CA_FILES", system_files),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def assert_nothing_was_changed(self):
        state = self.state()
        self.assertEqual((state["writes"], state["deploy_log"], state["gh"]), ([], [], []))
        self.assertEqual(self.vendors.calls, [])

    def test_a_server_this_machine_cannot_verify_stops_the_run_before_any_change(self):
        for name in ("OPS_HEALTH_TOKEN", "GEMINI_SA_BASE64"):  # the second makes a vendor key first
            self.output.clear()
            self.assertEqual(self.rotate("run", name, "--apply"), 1, self.text)
            self.assertIn("this machine cannot check the health of backend-django", self.text)
            self.assertEqual(self.text.count("CERTIFICATE_VERIFY_FAILED"), 1)
            self.assertIn("nothing was changed", self.text)
            self.assertIn("Install Certificates.command", self.text)
            self.assertNotIn("unhealthy", self.text)
            self.assertNotIn("Rolling this round back", self.text)
            self.assert_nothing_was_changed()

    def test_the_dry_run_says_it_too(self):
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN"), 0, self.text)
        self.assertIn("REFUSED with --apply: this machine cannot check", self.text)

    def test_the_systems_certificates_are_used_when_python_has_none(self):
        self.python_without_certificates([str(self.root / "missing.pem"), str(self.tls.cert)])
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 0, self.text)
        self.assertIn("healthy backend-django", self.text)

    def test_with_no_certificates_anywhere_nothing_is_changed(self):
        self.python_without_certificates([])
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertIn("CERTIFICATE_VERIFY_FAILED", self.text)
        self.assert_nothing_was_changed()

    def test_the_certificate_is_always_verified(self):
        self.python_without_certificates([str(self.tls.cert)])
        context = http.tls_context()
        self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))
        self.assertEqual(context.cert_store_stats()["x509_ca"], 1)

    def test_certificates_named_in_the_environment_are_left_alone(self):
        self.python_without_certificates([str(self.tls.cert)])
        os.environ["SSL_CERT_DIR"] = str(self.root)
        self.assertEqual(http.tls_context().cert_store_stats()["x509_ca"], 0)


class HealthWordingTests(RotateTest):
    """"I could not check" and "the server is unhealthy" are two answers."""

    def old_token_is_back(self):
        self.assertEqual(self.vars(API)["OPS_HEALTH_TOKEN"], OLD["OPS_HEALTH_TOKEN"])
        self.assert_no_leak()

    def test_an_unhealthy_answer_after_the_change_is_called_unhealthy(self):
        self.vendors.health_first = [200, 503, 503]
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertIn("backend-django is unhealthy: HTTP 503", self.text)
        self.assertNotIn("could not check", self.text)
        self.assertIn("OPS_HEALTH_TOKEN: failed_rolled_back", self.text)
        self.old_token_is_back()

    def test_no_answer_after_the_change_is_not_called_unhealthy(self):
        self.vendors.health_first, self.vendors.health = [200], None
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertIn("could not check the health of backend-django", self.text)
        self.assertIn("Rolled back, but NOT CHECKED", self.text)
        self.assertIn("api.genosai.dev/health to see that the server answers", self.text)
        self.assertIn("OPS_HEALTH_TOKEN: failed_rollback_unchecked", self.text)
        self.assertIn("Revoke NOTHING until you have seen it answer", self.text)
        self.assertNotIn("unhealthy", self.text)
        self.assertNotIn("ROLLBACK NOT COMPLETE", self.text)
        self.old_token_is_back()

    def test_an_unhealthy_service_is_not_hidden_by_one_that_cannot_be_asked(self):
        config = json.loads(self.config.read_text())
        config["health"]["backend-flask"] = "https://api.genosai.dev/health"
        self.config.write_text(json.dumps(config))
        # Before: both healthy. After the change: no answer from the first, 503 from the second.
        self.vendors.health_first = [200, 200, None, None, 503, 503]
        self.vendors.health = 200
        self.assertEqual(self.rotate("run", "SOCKETS_INTERNAL_SECRET", "--apply"), 1)
        self.assertIn("backend-flask is unhealthy: HTTP 503", self.text)

    def test_a_cut_off_error_answer_is_still_unhealthy(self):
        error = urllib.error.HTTPError("http://x", 503, "no", {}, None)
        error.read = mock.Mock(side_effect=http_client.IncompleteRead(b""))
        client = http.Http()
        with mock.patch.object(client._opener, "open", side_effect=error):
            self.assertEqual(client.call("GET", "http://127.0.0.1/health")[0], 503)

    def test_an_old_key_that_is_ending_is_said_after_an_unchecked_undo(self):
        new = "sk_" + "test_new" + "p" * 24
        self.vendors.good.add(new)
        self.vendors.health_first, self.vendors.health = [200], None
        self.assertEqual(self.rotate("run", "STRIPE_SECRET_KEY", "--apply", secrets=[new]), 1)
        self.assertIn("failed_rollback_unchecked", self.text)
        self.assertIn("THE OLD VALUE ENDS", self.text)
        self.output.clear()
        self.rotate("due", environment="test")
        self.assertIn("the OLD value ends at the vendor soon", self.text)

    def test_an_undo_that_can_be_checked_is_a_plain_rollback(self):
        self.vendors.health_first = [200, None, None]
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertIn("could not check the health of backend-django", self.text)
        self.assertIn("OPS_HEALTH_TOKEN: failed_rolled_back", self.text)
        self.old_token_is_back()

    def test_an_already_unhealthy_server_is_asked_about_and_no_stops(self):
        self.vendors.health = 503
        code = self.rotate("run", "OPS_HEALTH_TOKEN", "--apply", "--ask", answers=["n"])
        self.assertEqual(code, 1)
        self.assertIn("already unhealthy, before any change: backend-django (HTTP 503)", self.text)
        self.assertIn("Already unhealthy", self.text)
        self.assertEqual(self.state()["writes"], [])

    def test_a_rotation_can_repair_an_unhealthy_server(self):
        self.vendors.health_first = [503, 503]
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply", "--ask", answers=["y"]), 0, self.text)
        self.assertIn("OPS_HEALTH_TOKEN: done", self.text)


class TierATests(RotateTest):
    def test_a_shared_secret_lands_everywhere_and_follows_references(self):
        self.assertEqual(self.rotate("run", "SOCKETS_INTERNAL_SECRET", "--apply"), 0, self.text)
        new = self.vars(API)["SOCKETS_INTERNAL_SECRET"]
        self.assertNotEqual(new, OLD["SOCKETS_INTERNAL_SECRET"])
        self.assertEqual(self.vars("backend-flask")["SOCKETS_INTERNAL_SECRET"], new)
        self.assertEqual(
            self.vars("schedule-tick")["SOCKETS_INTERNAL_SECRET"], "${{backend-django.SOCKETS_INTERNAL_SECRET}}"
        )
        self.assertEqual(self.state()["loaded"]["schedule-tick"]["SOCKETS_INTERNAL_SECRET"], new)
        self.assert_no_leak()

    def test_one_audit_line_per_rotation_with_no_value(self):
        self.rotate("run", "SOCKETS_INTERNAL_SECRET", "COLLAB_INTERNAL_SECRET", "--apply", "--container-audit")
        lines = [json.loads(x) for x in (self.root / "st/p1/test/audit.jsonl").read_text().splitlines()]
        self.assertEqual([x["secret"] for x in lines], ["SOCKETS_INTERNAL_SECRET", "COLLAB_INTERNAL_SECRET"])
        self.assertTrue(all(x["outcome"] == "done" and x["operator"] for x in lines))
        self.assertEqual(len(self.state()["app_audit"]), 2)
        self.assert_no_leak()

    def test_several_secrets_share_one_deploy(self):
        self.rotate("run", "SOCKETS_INTERNAL_SECRET", "COLLAB_INTERNAL_SECRET", "OPS_HEALTH_TOKEN", "--apply")
        self.assertEqual(self.state()["deploy_log"].count(API), 1)

    def test_the_actions_secret_gets_the_same_value_on_stdin(self):
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 0, self.text)
        self.assertEqual(self.state()["gh"], [["OPS_HEALTH_TOKEN", self.vars(API)["OPS_HEALTH_TOKEN"]]])
        self.assert_no_leak()

    def test_a_pasted_copy_that_differs_stops_the_run(self):
        state = self.state()
        state["services"]["backend-flask"]["vars"]["SOCKETS_INTERNAL_SECRET"] = "stale-" + "x" * 30
        self.save(state)
        self.assertEqual(self.rotate("run", "SOCKETS_INTERNAL_SECRET", "--apply"), 1)
        self.assertIn("not the same on every service", self.text)
        self.assertEqual(self.state()["writes"], [])
        self.assert_no_leak()

    def test_a_failed_deploy_rolls_back(self):
        self.change(fail_deploy=["backend-flask"])
        before = {s: d["vars"] for s, d in self.state()["services"].items()}
        self.assertEqual(self.rotate("run", "SOCKETS_INTERNAL_SECRET", "--apply"), 1)
        self.assertEqual(before, {s: d["vars"] for s, d in self.state()["services"].items()})
        self.assertIn("Rolled back", self.text)
        self.assertIn("SOCKETS_INTERNAL_SECRET: failed_rolled_back", self.text)
        self.assertEqual(
            self.state()["loaded"]["schedule-tick"]["SOCKETS_INTERNAL_SECRET"], OLD["SOCKETS_INTERNAL_SECRET"]
        )
        self.assert_no_leak()

    def test_a_failed_write_is_undone_and_its_error_is_scrubbed(self):
        self.change(fail_set="backend-flask")  # the fake CLI echoes every value in its error
        self.assertEqual(self.rotate("run", "SOCKETS_INTERNAL_SECRET", "--apply"), 1)
        self.assertEqual(self.vars(API)["SOCKETS_INTERNAL_SECRET"], OLD["SOCKETS_INTERNAL_SECRET"])
        self.assertIn("[secret]", self.text)
        self.assert_no_leak()

    def test_a_failed_health_check_rolls_back_and_says_when_the_undo_fails_too(self):
        self.vendors.health = 503
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertEqual(self.vars(API)["OPS_HEALTH_TOKEN"], OLD["OPS_HEALTH_TOKEN"])
        self.assertIn("failed_rollback_incomplete", self.text)
        self.assertIn("Revoke NOTHING yet", self.text)
        self.assertEqual(self.state()["gh"][-1][1], OLD["OPS_HEALTH_TOKEN"])
        self.assert_no_leak()

    def test_a_container_that_did_not_load_the_value_rolls_back(self):
        state = self.state()
        state["services"]["x"] = {"vars": {}}
        self.save(state)
        original = railway.Railway.container
        railway.Railway.container = lambda self, s, c, **k: '{"fingerprints": {}}'
        self.addCleanup(setattr, railway.Railway, "container", original)
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertIn("does not run the new OPS_HEALTH_TOKEN", self.text)
        self.assertEqual(self.vars(API)["OPS_HEALTH_TOKEN"], OLD["OPS_HEALTH_TOKEN"])

    def test_a_bug_still_rolls_back_and_shows_no_text_of_its_own(self):
        def broken(self_, service, command, **kwargs):
            raise KeyError("quotes " + self.vars(API)["OPS_HEALTH_TOKEN"])

        original = railway.Railway.container
        railway.Railway.container = broken
        self.addCleanup(setattr, railway.Railway, "container", original)
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 1)
        self.assertEqual(self.vars(API)["OPS_HEALTH_TOKEN"], OLD["OPS_HEALTH_TOKEN"])
        self.assertIn("FAILED: KeyError", self.text)
        self.assertNotIn("quotes", self.text)

    def test_without_rotation_check_the_run_goes_on_and_says_so(self):
        self.change(rotation_check=False)
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 0, self.text)
        self.assertIn("rotation_check is not deployed", self.text)

    def test_a_sealed_variable_has_no_rollback_and_says_so(self):
        state = self.state()
        state["services"][API]["sealed"] = ["OPS_HEALTH_TOKEN"]
        self.save(state)
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 0, self.text)
        self.assertIn("Sealed", self.text)

    def test_opensearch_password_deploys_the_node_first(self):
        self.assertEqual(self.rotate("run", "OPENSEARCH_APP_PASSWORD", "--apply"), 0, self.text)
        log = self.state()["deploy_log"]
        self.assertLess(log.index("opensearch"), log.index(API))
        self.assertEqual(
            self.state()["loaded"][API]["OPENSEARCH_PASSWORD"], self.vars("opensearch")["OPENSEARCH_APP_PASSWORD"]
        )
        self.assert_no_leak()

    def test_opensearch_tls_makes_a_chain_and_leaves_no_file(self):
        state = self.state()
        for name in ("OPENSEARCH_TLS_KEY", "OPENSEARCH_TLS_CERT", "OPENSEARCH_TLS_CA"):
            state["services"]["opensearch"]["vars"][name] = "old"
        state["services"][API]["vars"]["OPENSEARCH_CA_CERT"] = "${{opensearch.OPENSEARCH_TLS_CA}}"
        self.save(state)
        import tempfile

        before = {p for p in os.listdir(tempfile.gettempdir()) if p.startswith("rotate-")}
        self.assertEqual(self.rotate("run", "OPENSEARCH_TLS", "--apply"), 0, self.text)
        self.assertEqual(before, {p for p in os.listdir(tempfile.gettempdir()) if p.startswith("rotate-")})
        self.assertEqual(self.state()["loaded"][API]["OPENSEARCH_CA_CERT"], self.vars("opensearch")["OPENSEARCH_TLS_CA"])
        self.assert_no_leak()

    def _tls_state(self, **fields):
        state = self.state()
        for name in ("OPENSEARCH_TLS_KEY", "OPENSEARCH_TLS_CERT", "OPENSEARCH_TLS_CA"):
            state["services"]["opensearch"]["vars"][name] = "old"
        state["services"][API]["vars"]["OPENSEARCH_CA_CERT"] = "${{opensearch.OPENSEARCH_TLS_CA}}"
        state.update(fields)
        self.save(state)

    def test_a_search_that_stays_broken_puts_the_old_certificates_back(self):
        self._tls_state(search_failures=99)
        self.assertEqual(self.rotate("run", "OPENSEARCH_TLS", "--apply"), 1)
        self.assertIn("check failed: backend-django can reach OpenSearch", self.text)
        self.assertIn("SSLError", self.text)
        for name in ("OPENSEARCH_TLS_KEY", "OPENSEARCH_TLS_CERT", "OPENSEARCH_TLS_CA"):
            self.assertEqual(self.vars("opensearch")[name], "old")
        self.assert_no_leak()

    def test_a_search_that_is_still_booting_is_asked_again(self):
        self._tls_state(search_failures=1)
        self.assertEqual(self.rotate("run", "OPENSEARCH_TLS", "--apply"), 0, self.text)
        self.assertIn("ok: backend-django can reach OpenSearch", self.text)

    def test_a_new_password_that_search_refuses_is_undone(self):
        self.change(search_failures=99)
        before = self.vars("opensearch")["OPENSEARCH_APP_PASSWORD"]
        self.assertEqual(self.rotate("run", "OPENSEARCH_APP_PASSWORD", "--apply"), 1)
        self.assertIn("check failed: backend-django can reach OpenSearch", self.text)
        self.assertEqual(self.vars("opensearch")["OPENSEARCH_APP_PASSWORD"], before)

    def test_an_api_that_does_not_report_search_is_not_checked(self):
        self.change(search_report=False)
        self.assertEqual(self.rotate("run", "OPENSEARCH_APP_PASSWORD", "--apply"), 0, self.text)
        self.assertIn("NOT CHECKED: backend-django can reach OpenSearch", self.text)

    def test_vapid_pair_is_valid_and_the_web_app_is_built(self):
        self.assertEqual(self.rotate("run", "WEBPUSH_VAPID", "--apply"), 0, self.text)
        self.assertIn("frontend*", self.state()["deploy_log"])
        self.assertEqual(self.vars("frontend")["VITE_VAPID_PUBLIC_KEY"], self.vars(API)["WEBPUSH_VAPID_PUBLIC_KEY"])
        self.assertEqual(len(self.vars(API)["WEBPUSH_VAPID_PRIVATE_KEY"]), 43)
        self.assertEqual(len(self.vars(API)["WEBPUSH_VAPID_PUBLIC_KEY"]), 87)

    def test_django_key_keeps_the_old_one_for_links_already_sent(self):
        self.assertEqual(self.rotate("run", "DJANGO_SECRET_KEY", "--apply"), 0, self.text)
        self.assertEqual(self.vars(API)["DJANGO_SECRET_KEY_FALLBACKS"], OLD["DJANGO_SECRET_KEY"])
        self.assertNotEqual(self.vars(API)["DJANGO_SECRET_KEY"], OLD["DJANGO_SECRET_KEY"])
        self.assertNotIn("DJANGO_SECRET_KEY_FALLBACKS", self.vars("email-notify"))
        self.assertEqual(self.vars(API)["DJANGO_SECRET_KEY"], self.vars("email-notify")["DJANGO_SECRET_KEY"])
        self.assert_no_leak()

    def test_a_leaked_django_key_gets_no_fallback(self):
        state = self.state()
        state["services"][API]["vars"]["DJANGO_SECRET_KEY_FALLBACKS"] = "older-" + "x" * 30
        self.save(state)
        self.assertEqual(self.rotate("run", "DJANGO_SECRET_KEY", "--apply", "--leaked"), 0, self.text)
        self.assertNotIn("DJANGO_SECRET_KEY_FALLBACKS", self.vars(API))


class KeyringTests(RotateTest):
    def run_rings(self, *extra, **kwargs):
        return self.rotate("run", "FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS", "--apply", *extra, **kwargs)

    def test_no_service_ever_meets_a_key_it_lacks(self):
        self.assertEqual(self.run_rings(), 0, self.text)
        state = self.state()
        self.assertEqual(state["violations"], [])
        for name in ("FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS"):
            values = {d["vars"][name] for d in state["services"].values() if name in d["vars"]}
            self.assertEqual(len(values), 1)
            new = values.pop()
            self.assertNotIn(",", new)
            self.assertNotEqual(new, OLD[name])
            self.assertEqual(state["rows"][name], [new, new])
        self.assertEqual(json.loads((self.root / "st/p1/test/state.json").read_text()), {})
        self.assert_no_leak()

    def test_both_rings_share_three_deploys_and_one_re_encrypt(self):
        self.run_rings()
        state = self.state()
        self.assertEqual(state["deploy_log"].count(API), 3)
        self.assertEqual(len([a for a in state["argv"] if a[-1] == "python manage.py rotate_field_keys"]), 1)

    def test_the_old_key_is_not_dropped_when_rows_cannot_be_rotated(self):
        self.change(fail_ssh=["rotate_field_keys$"])
        self.assertEqual(self.run_rings(), 1)
        state = self.state()
        for name in ("FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS"):
            ring = state["services"][API]["vars"][name].split(",")
            self.assertEqual(ring[0], OLD[name])  # back to round 1: reads both, writes the old one
            self.assertEqual(len(ring), 2)
        self.assertEqual(state["violations"], [])
        self.assertIn("stopped_after_round_1", self.text)
        self.assert_no_leak()

    def test_a_stopped_run_resumes_with_the_same_new_key(self):
        self.change(fail_ssh=["rotate_field_keys$"])
        self.run_rings()
        started = self.vars(API)["FIELD_ENCRYPTION_KEYS"].split(",")[1]
        self.output.clear()
        self.rotate("due", environment="test")
        self.assertIn("OPEN: half-done", self.text)
        self.assertEqual(self.run_rings(), 0, self.text)
        self.assertEqual(self.vars(API)["FIELD_ENCRYPTION_KEYS"], started)
        self.assertEqual(self.state()["violations"], [])
        self.assert_no_leak()

    def test_a_crash_between_two_services_resumes(self):
        """Round 1 reached some services only: the ring differs, and the record says which key is new."""
        state = self.state()
        new = keys.keyring_key()
        state["services"][API]["vars"]["FIELD_ENCRYPTION_KEYS"] += "," + new.reveal()
        self.save(state)
        os.makedirs(self.root / "st/p1/test")
        (self.root / "st/p1/test/state.json").write_text(json.dumps({
            "FIELD_ENCRYPTION_KEYS": {"new": new.fp(), "old": Secret(OLD["FIELD_ENCRYPTION_KEYS"]).fp()}}))
        os.chmod(self.root / "st/p1/test/state.json", 0o600)
        self.assertEqual(self.rotate("run", "FIELD_ENCRYPTION_KEYS", "--apply"), 0, self.text)
        self.assertEqual(self.vars("email-notify")["FIELD_ENCRYPTION_KEYS"], new.reveal())
        self.assertEqual(self.state()["violations"], [])

    def test_two_keys_without_a_record_need_an_answer(self):
        state = self.state()
        new = keys.keyring_key().reveal()
        for service in state["services"].values():
            if "FIELD_ENCRYPTION_KEYS" in service["vars"]:
                service["vars"]["FIELD_ENCRYPTION_KEYS"] = f"{new},{OLD['FIELD_ENCRYPTION_KEYS']}"
        state["loaded"] = {s: dict(d["vars"]) for s, d in state["services"].items()}
        self.save(state)
        self.assertEqual(self.rotate("run", "FIELD_ENCRYPTION_KEYS", "--apply"), 1)
        self.assertIn("--ring-new first|second", self.text)
        self.assertEqual(self.state()["writes"], [])
        code = self.rotate("run", "FIELD_ENCRYPTION_KEYS", "--apply", "--ring-new", "first")
        self.assertEqual(code, 0, self.text)
        self.assertEqual(self.vars(API)["FIELD_ENCRYPTION_KEYS"], new)

    def test_a_row_no_key_opens_puts_the_old_key_back(self):
        original = railway.Railway.container
        calls = {"n": 0}

        def container(self_, service, command, **kwargs):
            if command.endswith("--dry-run"):
                calls["n"] += 1
                if calls["n"] == 3:  # the check after the drop
                    from genos_rotate.errors import RotateError

                    raise RotateError("cannot rotate: origin.X.y id=7")
            return original(self_, service, command, **kwargs)

        railway.Railway.container = container
        self.addCleanup(setattr, railway.Railway, "container", original)
        self.assertEqual(self.run_rings(), 1)
        self.assertEqual(len(self.vars(API)["FIELD_ENCRYPTION_KEYS"].split(",")), 2)
        self.assertIn("stopped_after_round_2", self.text)

    def test_different_rings_stop_the_run(self):
        state = self.state()
        state["services"]["email-notify"]["vars"]["FIELD_ENCRYPTION_KEYS"] = keys.keyring_key().reveal()
        self.save(state)
        self.assertEqual(self.run_rings(), 1)
        self.assertIn("FIELD_ENCRYPTION_KEYS differs on email-notify", self.text)
        self.assertEqual(self.state()["writes"], [])
        self.assertEqual(json.loads((self.root / "st/p1/test/state.json").read_text()), {})

    def test_a_sealed_ring_stops_the_run(self):
        state = self.state()
        state["services"][API]["sealed"] = ["BLIND_INDEX_KEYS"]
        self.save(state)
        self.assertEqual(self.run_rings(), 1)
        self.assertEqual(self.state()["writes"], [])

    def test_the_escrow_command_gets_the_ring_on_stdin(self):
        copy = self.root / "vault"
        self.assertEqual(self.run_rings("--escrow-command", f"tee -a {copy}"), 0, self.text)
        self.assertIn(self.vars(API)["FIELD_ENCRYPTION_KEYS"], copy.read_text())
        self.assertIn(OLD["FIELD_ENCRYPTION_KEYS"], copy.read_text())
        self.assert_no_leak()


class TokenTests(RotateTest):
    def live_key(self):
        return self.vars(API)["JWT_PRIVATE_KEY"], self.vars(API)["JWT_PUBLIC_KEY"]

    def test_the_switch(self):
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 0, self.text)
        api, collab = self.vars(API), self.vars(COLLAB)
        self.assertEqual(api["JWT_SIGNING_ALGORITHM"], "RS256")
        self.assertEqual((api["JWT_ACCEPT_HS256"], collab["JWT_ACCEPT_HS256"]), ("false", "false"))
        self.assertEqual(api["JWT_PUBLIC_KEY"], collab["JWT_PUBLIC_KEY"])
        self.assertNotIn("JWT_SECRET", collab)
        self.assertNotIn("JWT_PRIVATE_KEY", collab)
        self.assertNotEqual(api["JWT_SECRET_KEY"], OLD["JWT_SECRET_KEY"])
        self.assertEqual(self.vars("schedule-tick")["JWT_SECRET_KEY"], api["JWT_SECRET_KEY"])
        self.assertNotIn("JWT_PRIVATE_KEY", self.vars("schedule-tick"))
        # the pair really is a pair
        made = subprocess.run(["openssl", "pkey", "-pubout"], input=api["JWT_PRIVATE_KEY"].encode() + b"\n", capture_output=True)
        self.assertEqual(made.stdout.decode().strip(), api["JWT_PUBLIC_KEY"])
        self.assertIn("EVERYONE SIGNS IN AGAIN ONCE", self.text)
        self.assert_no_leak()

    def test_verifiers_deploy_before_the_signer(self):
        self.rotate("run", "JWT", "--apply")
        log = self.state()["deploy_log"]
        self.assertEqual(log[:2], [COLLAB, API])
        self.assertLess(log.index(API, 2), log.index("schedule-tick"))

    def test_a_failed_cutover_goes_back_to_hs256_and_the_old_secret(self):
        self.change(fail_deploy=["schedule-tick"])
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 1)
        api, collab = self.vars(API), self.vars(COLLAB)
        self.assertNotIn("JWT_SIGNING_ALGORITHM", api)
        self.assertEqual(api["JWT_SECRET_KEY"], OLD["JWT_SECRET_KEY"])
        self.assertEqual(collab["JWT_SECRET"], OLD["JWT_SECRET_KEY"])
        self.assertNotIn("JWT_ACCEPT_HS256", collab)
        self.assertEqual(self.state()["loaded"][COLLAB]["JWT_SECRET"], OLD["JWT_SECRET_KEY"])
        self.assertIn("stopped_after_round_1", self.text)
        self.assert_no_leak()

    def test_an_api_that_cannot_verify_its_own_token_rolls_back(self):
        self.change(jwt_ok=False)
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 1)
        self.assertNotIn("JWT_PRIVATE_KEY", self.vars(API))
        self.assertNotIn("JWT_PUBLIC_KEY", self.vars(COLLAB))

    def test_the_switch_refuses_without_rotation_check(self):
        self.change(rotation_check=False)
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 1)
        self.assertEqual(self.state()["writes"], [])

    def test_a_later_rotation_signs_nobody_out_and_finishes_after_a_week(self):
        self.rotate("run", "JWT", "--apply")
        _, old_public = self.live_key()
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 0, self.text)
        new_private, new_public = self.live_key()
        self.assertNotEqual(new_public, old_public)
        for service in (API, COLLAB):
            self.assertEqual(self.vars(service)["JWT_PUBLIC_KEY"], new_public)
            self.assertEqual(self.vars(service)["JWT_EXTRA_PUBLIC_KEYS"], old_public)
        self.assertIn("done_overlap_open", self.text)
        self.assertEqual(self.rotate("finish", "JWT", "--apply"), 1)
        self.assertIn("wait until 2026-12-08", self.text)
        self.assertEqual(self.rotate("finish", "JWT", "--apply", today=dt.date(2026, 12, 9)), 0, self.text)
        for service in (API, COLLAB):
            self.assertNotIn("JWT_EXTRA_PUBLIC_KEYS", self.vars(service))
        self.assert_no_leak()

    def test_a_leaked_rs256_key_gets_no_overlap(self):
        self.rotate("run", "JWT", "--apply")
        self.assertEqual(self.rotate("run", "JWT", "--apply", "--leaked"), 0, self.text)
        for service in (API, COLLAB):
            self.assertNotIn("JWT_EXTRA_PUBLIC_KEYS", self.vars(service))

    def test_an_undeclared_new_variable_is_refused(self):
        original = cli.declared
        cli.declared = lambda service: {"JWT_PUBLIC_KEY"} if service == API else original(service)
        self.addCleanup(setattr, cli, "declared", original)
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 1)
        self.assertIn("not declared in .railway/railway.ts", self.text)
        self.assertEqual(self.state()["writes"], [])


class TierBTests(RotateTest):
    def test_google_key(self):
        self.assertEqual(self.rotate("run", "GEMINI_SA_BASE64", "--apply"), 0, self.text)
        import base64

        self.assertEqual(json.loads(base64.b64decode(self.vars(API)["GEMINI_SA_BASE64"]))["private_key_id"], "newkid11")
        self.assertEqual(len(self.vendors.deleted), 1)
        self.assertTrue(self.vendors.deleted[0].endswith("/keys/oldkid00"))
        self.assertIn("stray222", self.text)
        methods = [m + " " + p.rsplit("/", 1)[-1] for m, p in self.vendors.calls if p.startswith("iam")]
        self.assertLess(methods.index("POST oldkid00:disable"), methods.index("DELETE oldkid00"))
        self.assert_no_leak()

    def test_google_key_failed_deploy_deletes_the_new_key_not_the_old(self):
        self.change(fail_deploy=[API])
        self.assertEqual(self.rotate("run", "GEMINI_SA_BASE64", "--apply"), 1)
        self.assertTrue(self.vendors.deleted[0].endswith("/keys/newkid11"))
        self.assertEqual(len(self.vendors.deleted), 1)
        self.assert_no_leak()

    def test_google_old_key_is_enabled_again_when_the_app_breaks(self):
        answers = ["y", "n"]  # round; "did it answer?"
        self.assertEqual(self.rotate("run", "GEMINI_SA_BASE64", "--apply", "--ask", "--step", answers=answers), 1)
        self.assertTrue(any(p.endswith("oldkid00:enable") for _, p in self.vendors.calls))
        self.assertEqual(self.vendors.deleted, [])
        self.assertIn("done_revoke_pending", self.text)
        self.output.clear()
        self.rotate("due")
        self.assertIn("the old value is not revoked yet", self.text)

    def test_openai_key(self):
        self.openai_is_set()
        code = self.rotate("run", "OPENAI_API_KEY", "--apply", secrets=["sk-admin-" + "z" * 30], answers=["proj_1"])
        self.assertEqual(code, 0, self.text)
        self.assertEqual(self.vars(API)["OPENAI_API_KEY"], "sk-new" + "n" * 30)
        self.assertEqual(self.vars("schedule-tick")["OPENAI_API_KEY"], "${{backend-django.OPENAI_API_KEY}}")
        self.assertEqual(self.vendors.deleted, ["v1/organization/projects/proj_1/api_keys/key_old"])
        self.assert_no_leak()

    def test_openai_without_an_admin_key_is_guided(self):
        self.openai_is_set()
        self.vendors.good.add("sk-pasted" + "n" * 30)
        self.assertEqual(self.rotate("run", "OPENAI_API_KEY", "--apply", secrets=["", "sk-pasted" + "n" * 30]), 0, self.text)
        self.assertEqual(self.vars(API)["OPENAI_API_KEY"], "sk-pasted" + "n" * 30)
        self.assertIn("revoke the OLD OPENAI_API_KEY", self.text)
        self.assert_no_leak()

    def test_resend_key_and_webhook_ask_for_the_admin_key_once(self):
        code = self.rotate(
            "run", "RESEND_API_KEY", "ANYMAIL_RESEND_SIGNING_SECRET", "--apply",
            secrets=["re_admin" + "z" * 30], answers=["1"],
        )  # fmt: skip
        self.assertEqual(code, 0, self.text)
        self.assertEqual(self.vars("email-notify")["RESEND_API_KEY"], "re_new" + "n" * 30)
        self.assertEqual(self.vars(API)["ANYMAIL_RESEND_SIGNING_SECRET"], "whsec_new" + "n" * 30)
        self.assertEqual(self.vendors.deleted, ["api-keys/k_old", "webhooks/w_old"])
        self.assert_no_leak()

    def test_resend_failed_round_deletes_both_new_ones(self):
        self.change(fail_deploy=[API])
        self.rotate("run", "RESEND_API_KEY", "ANYMAIL_RESEND_SIGNING_SECRET", "--apply", secrets=["re_admin" + "z" * 30])
        self.assertEqual(self.vendors.deleted, ["api-keys/k_new", "webhooks/w_new"])

    def test_github_app_hook_secret(self):
        self.assertEqual(self.rotate("run", "GITHUB_APP_WEBHOOK_SECRET", "--apply"), 0, self.text)
        self.assertEqual(self.vendors.hook_secret, self.vars(API)["GITHUB_APP_WEBHOOK_SECRET"])
        self.assert_no_leak()

    def test_github_app_hook_failure_puts_the_old_secret_back_on_both_sides(self):
        self.vendors.patch_fails = True
        self.assertEqual(self.rotate("run", "GITHUB_APP_WEBHOOK_SECRET", "--apply"), 1)
        self.assertEqual(self.vars(API)["GITHUB_APP_WEBHOOK_SECRET"], OLD["GITHUB_APP_WEBHOOK_SECRET"])
        self.assertEqual(self.vendors.hook_secret, OLD["GITHUB_APP_WEBHOOK_SECRET"])
        self.assert_no_leak()


class TierCTests(RotateTest):
    NEW = "sk_" + "test_new" + "k" * 24

    def test_guided(self):
        self.vendors.good.add(self.NEW)
        self.assertEqual(self.rotate("run", "STRIPE_SECRET_KEY", "--apply", secrets=[self.NEW]), 0, self.text)
        self.assertEqual(self.vars(API)["STRIPE_SECRET_KEY"], self.NEW)
        self.assertIn("https://dashboard.stripe.com/apikeys", self.text)
        self.assertIn("Now revoke the OLD", self.text)
        self.assert_no_leak()

    def test_a_key_that_does_not_work_is_never_set(self):
        self.assertEqual(self.rotate("run", "STRIPE_SECRET_KEY", "--apply", secrets=[self.NEW]), 1)
        self.assertIn("does not work", self.text)
        self.assertEqual(self.state()["writes"], [])
        self.assert_no_leak()

    def test_a_wrong_shape_the_old_key_and_nothing_are_refused(self):
        for pasted in ("whsec_" + "x" * 30, OLD["STRIPE_SECRET_KEY"], ""):
            self.assertEqual(self.rotate("run", "STRIPE_SECRET_KEY", "--apply", secrets=[pasted]), 1)
        self.assertEqual(self.state()["writes"], [])
        self.assert_no_leak()

    def test_oauth_client_secrets_are_tested_with_the_client_id(self):
        new = "b" * 40
        self.assertEqual(self.rotate("run", "GITHUB_OAUTH_CLIENT_SECRET", "--apply", secrets=[new]), 1)
        self.vendors.good.add(new)
        self.assertEqual(self.rotate("run", "GITHUB_OAUTH_CLIENT_SECRET", "--apply", secrets=[new]), 0, self.text)
        google = "GOCSPX-" + "new" + "g" * 20
        self.vendors.good.add(google)
        self.assertEqual(self.rotate("run", "GOOGLE_OAUTH_CLIENT_SECRET", "--apply", secrets=[google]), 0, self.text)
        self.assert_no_leak()

    def test_a_pem_file_is_read_then_deleted(self):
        from .harness import rsa_pem

        path = self.root / "app.pem"
        path.write_text(rsa_pem())
        self.all_secrets.add(path.read_text())
        original = self.vendors.route
        self.vendors.route = lambda m, p, h, r: (200, {}) if p.endswith("/app") else original(m, p, h, r)
        self.assertEqual(self.rotate("run", "GITHUB_APP_PRIVATE_KEY", "--apply", answers=[str(path)]), 0, self.text)
        self.assertFalse(path.exists())
        self.assertIn("PRIVATE KEY", self.vars(API)["GITHUB_APP_PRIVATE_KEY"])
        self.assert_no_leak()

    def test_one_bad_paste_undoes_what_the_run_had_prepared(self):
        code = self.rotate(
            "run", "RESEND_API_KEY", "STRIPE_SECRET_KEY", "--apply", secrets=["re_admin" + "z" * 30, "nonsense"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(self.vendors.deleted, ["api-keys/k_new"])
        self.assertEqual(self.state()["writes"], [])

    def test_not_revoked_stays_open(self):
        self.vendors.good.add(self.NEW)
        code = self.rotate("run", "STRIPE_SECRET_KEY", "--apply", "--ask", secrets=[self.NEW], answers=["n"])
        self.assertEqual(code, 1)
        self.assertEqual(self.vars(API)["STRIPE_SECRET_KEY"], self.NEW)
        self.assertIn("done_revoke_pending", self.text)
        self.output.clear()
        self.assertEqual(self.rotate("finish", "STRIPE_SECRET_KEY", "--apply"), 0, self.text)
        self.output.clear()
        self.rotate("due")
        self.assertNotIn("OPEN:", self.text)

    def test_manual_steps_only_record_the_date(self):
        self.assertEqual(self.rotate("run", "DATABASE_URL", "--apply"), 0, self.text)
        self.assertEqual(self.state()["writes"], [])
        self.output.clear()
        self.rotate("plan")
        self.assertRegex(self.text, r"DATABASE_URL\s+C\s+20\d\d-")

    def test_an_actions_only_token(self):
        new = "github_pat_" + "n" * 30
        self.vendors.good.add(new)
        self.assertEqual(self.rotate("run", "PLUGIN_REPO_TOKEN", "--apply", secrets=[new]), 0, self.text)
        # Into the environment only `main` may use, never where every branch can read it.
        self.assertEqual(self.state()["gh"], [["PLUGIN_REPO_TOKEN@plugin-publish", new]])
        self.assert_no_leak()


class WorkerSecretTests(RotateTest):
    NEW = "github_pat_" + "w" * 30

    def test_the_dry_run_shows_the_steps_and_starts_nothing(self):
        self.assertEqual(self.rotate("run", "GH_DISPATCH_TOKEN"), 0, self.text)
        self.assertIn("secret put", self.text)
        self.assertIn("tools/uptime-dispatch", self.text)
        self.assertEqual(self.state()["npx"], [])

    def test_the_value_reaches_wrangler_on_stdin_in_the_worker_folder(self):
        self.vendors.good.add(self.NEW)
        self.assertEqual(self.rotate("run", "GH_DISPATCH_TOKEN", "--apply", secrets=[self.NEW]), 0, self.text)
        [[cwd, argv, value]] = self.state()["npx"]
        self.assertEqual(Path(cwd), cli.REPO / "tools/uptime-dispatch")
        self.assertEqual(argv, ["--yes", "wrangler@4.165.0", "secret", "put", "GH_DISPATCH_TOKEN"])
        self.assertEqual(value, self.NEW)
        self.assertIn("GH_DISPATCH_TOKEN: done", self.text)
        self.assertEqual(self.state()["writes"], [])
        self.assert_no_leak()

    def test_a_token_github_refuses_is_never_set(self):
        self.assertEqual(self.rotate("run", "GH_DISPATCH_TOKEN", "--apply", secrets=[self.NEW]), 1)
        self.assertIn("does not work", self.text)
        self.assertEqual(self.state()["npx"], [])
        self.assert_no_leak()

    def test_a_failed_wrangler_says_to_keep_both_tokens(self):
        self.vendors.good.add(self.NEW)
        self.change(fail_npx=True)
        self.assertEqual(self.rotate("run", "GH_DISPATCH_TOKEN", "--apply", secrets=[self.NEW]), 1)
        self.assertIn("may not be set", self.text)
        self.assertIn("Revoke NOTHING", self.text)
        self.assertIn("GH_DISPATCH_TOKEN: failed_rollback_incomplete", self.text)
        self.assertNotIn("Now revoke the OLD", self.text)
        self.assert_no_leak()
        self.output.clear()
        self.rotate("due")
        self.assertIn("OPEN:", self.text)

    def test_the_token_is_not_set_when_the_run_fails(self):
        self.vendors.good.add(self.NEW)
        self.change(fail_deploy=["backend-flask"])
        self.rotate("run", "GH_DISPATCH_TOKEN", "SOCKETS_INTERNAL_SECRET", "--apply", secrets=[self.NEW])
        self.assertEqual(self.state()["npx"], [])
        self.assert_no_leak()


class ReviewTests(RotateTest):
    """Each of these was a defect the 2026-11-29 review reproduced."""

    def record(self):
        return json.loads((self.root / "st/p1/test/state.json").read_text())

    def test_a_typo_asks_again_instead_of_throwing_the_run_away(self):
        new = "tvly-" + "new" + "t" * 20
        self.vendors.good.add(new)
        code = self.rotate("run", "TAVILY_API_KEY", "--apply", secrets=["tvly-" + "wrong" * 5, "nonsense", new])
        self.assertEqual(code, 0, self.text)
        self.assertEqual(self.vars(API)["TAVILY_API_KEY"], new)
        self.assert_no_leak()

    def test_stripe_is_prepared_last_and_a_failure_warns_that_the_old_key_ends(self):
        tavily, stripe = "tvly-" + "new" + "t" * 20, "sk_" + "test_new" + "k" * 24
        self.vendors.good |= {tavily, stripe}
        self.change(fail_deploy=[API])
        code = self.rotate("run", "STRIPE_SECRET_KEY", "TAVILY_API_KEY", "--apply", secrets=[tavily, stripe])
        self.assertEqual(code, 1)
        self.assertLess(self.text.index("Prepare TAVILY"), self.text.index("Prepare STRIPE"))
        self.assertIn("THE OLD VALUE ENDS", self.text)
        self.output.clear()
        self.rotate("due")
        self.assertIn("the OLD value ends at the vendor soon", self.text)
        self.assertEqual(self.rotate("run", "STRIPE_SECRET_KEY", "--apply", secrets=[stripe]), 0, self.text)
        self.assertNotIn("STRIPE_SECRET_KEY", self.record())

    def test_a_live_mode_key_is_never_replaced_by_a_test_mode_key(self):
        state = self.state()
        state["services"][API]["vars"]["STRIPE_SECRET_KEY"] = "sk_" + "live_old" + "p" * 24
        self.save(state)
        new = "sk_" + "test_new" + "k" * 24
        self.vendors.good.add(new)
        self.assertEqual(self.rotate("run", "STRIPE_SECRET_KEY", "--apply", secrets=[new]), 1)
        self.assertIn("not a live-mode key", self.text)

    def test_a_key_made_on_resume_is_escrowed_too(self):
        copy = self.root / "vault"
        # an earlier run: recorded, but its key never reached Railway
        os.makedirs(self.root / "st/p1/test")
        (self.root / "st/p1/test/state.json").write_text(json.dumps(
            {"FIELD_ENCRYPTION_KEYS": {"new": "aaaa", "old": "bbbb", "escrowed": True}}))
        os.chmod(self.root / "st/p1/test/state.json", 0o600)
        code = self.rotate("run", "FIELD_ENCRYPTION_KEYS", "--apply", "--escrow-command", f"tee -a {copy}")
        self.assertEqual(code, 0, self.text)
        self.assertIn(self.vars(API)["FIELD_ENCRYPTION_KEYS"], copy.read_text())

    def test_another_project_is_another_record(self):
        self.rotate("run", "OPS_HEALTH_TOKEN", "--apply")
        self.assertTrue((self.root / "st/p1/test/audit.jsonl").exists())

    def test_one_failing_undo_does_not_stop_the_others(self):
        self.vendors.patch_fails = True
        original = self.vendors.route

        def route(method, path, headers, raw):
            return (500, {}) if method == "PATCH" else original(method, path, headers, raw)

        self.vendors.route = route
        self.assertEqual(self.rotate("run", "GITHUB_APP_WEBHOOK_SECRET", "SOCKETS_INTERNAL_SECRET", "--apply"), 1)
        self.assertEqual(self.vars(API)["SOCKETS_INTERNAL_SECRET"], OLD["SOCKETS_INTERNAL_SECRET"])
        self.assertEqual(self.state()["loaded"]["backend-flask"]["SOCKETS_INTERNAL_SECRET"], OLD["SOCKETS_INTERNAL_SECRET"])
        self.assertIn("failed_rollback_incomplete", self.text)

    def test_a_blip_while_reading_does_not_roll_back(self):
        self.change(blips=3)
        self.assertEqual(self.rotate("run", "OPS_HEALTH_TOKEN", "--apply"), 0, self.text)

    def test_two_rolls_in_a_week_keep_every_old_public_key(self):
        self.rotate("run", "JWT", "--apply")
        first = self.vars(API)["JWT_PUBLIC_KEY"]
        self.rotate("run", "JWT", "--apply")
        second = self.vars(API)["JWT_PUBLIC_KEY"]
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 0, self.text)
        for service in (API, COLLAB):
            self.assertIn(first, self.vars(service)["JWT_EXTRA_PUBLIC_KEYS"])
            self.assertIn(second, self.vars(service)["JWT_EXTRA_PUBLIC_KEYS"])

    def test_a_roll_needs_the_hook_in_collab_too(self):
        self.rotate("run", "JWT", "--apply")
        self.change(collab_hook=False)
        before = self.state()["writes"]
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 1)
        self.assertIn("deploy genos-collab first", self.text)
        self.assertEqual(self.state()["writes"], before)

    def test_log_lines_alone_are_not_a_report(self):
        self.change(report_line=False)
        before = self.state()["writes"]
        self.assertEqual(self.rotate("run", "JWT", "--apply"), 1)
        self.assertIn("rotation_check answered something unexpected", self.text)
        self.assertEqual(self.state()["writes"], before)

    def test_a_failed_finish_says_finish(self):
        self.rotate("run", "JWT", "--apply")
        self.rotate("run", "JWT", "--apply")
        self.change(fail_deploy=[API])
        self.assertEqual(self.rotate("finish", "JWT", "--apply", today=dt.date(2026, 12, 9)), 1)
        self.assertIn("finish_rolled_back", self.text)
        self.assertNotIn("rotate run JWT", self.text)
        self.assertIn("JWT_EXTRA_PUBLIC_KEYS", self.vars(API))

    def test_nothing_is_revoked_when_an_undo_is_incomplete(self):
        real_health = self.vendors.health

        original = railway.Railway.container

        def container(self_, service, command, **kwargs):
            if command.endswith("rotate_field_keys"):
                self.vendors.health = 503  # round 2 fails, and so does its undo
                from genos_rotate.errors import RotateError

                raise RotateError("no")
            return original(self_, service, command, **kwargs)

        railway.Railway.container = container
        self.addCleanup(setattr, railway.Railway, "container", original)
        code = self.rotate(
            "run", "RESEND_API_KEY", "FIELD_ENCRYPTION_KEYS", "--apply", secrets=["re_admin" + "z" * 30], answers=["1"]
        )
        self.assertEqual((code, real_health), (1, 200))
        self.assertEqual(self.vendors.deleted, [])
        self.assertIn("RESEND_API_KEY: done_revoke_pending", self.text)

    def test_an_actions_token_is_not_set_when_the_run_fails(self):
        new = "github_pat_" + "n" * 30
        self.vendors.good.add(new)
        self.change(fail_deploy=["backend-flask"])
        self.rotate("run", "PLUGIN_REPO_TOKEN", "SOCKETS_INTERNAL_SECRET", "--apply", secrets=[new])
        self.assertEqual(self.state()["gh"], [])

    def test_an_actions_token_is_rolled_back_when_a_later_round_fails(self):
        new = "github_pat_" + "n" * 30
        self.vendors.good.add(new)
        self.change(fail_ssh=["rotate_field_keys$"])
        code = self.rotate(
            "run", "PLUGIN_REPO_TOKEN", "FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS", "--apply", secrets=[new]
        )
        self.assertEqual(code, 1)
        self.assertIn("stopped_after_round_1", self.text)
        self.assertIn("PLUGIN_REPO_TOKEN: failed_rolled_back", self.text)
        self.assertIn("Delete the new value at its issuer", self.text)
        self.assertEqual(self.state()["gh"], [])
        self.assertNotIn("PLUGIN_REPO_TOKEN", json.dumps(self.record()))
        self.output.clear()
        self.rotate("due", environment="test")
        self.assertNotIn("rotate run PLUGIN_REPO_TOKEN", self.text)

    def test_confirmed_manual_steps_stay_done_when_a_later_one_is_refused(self):
        code = self.rotate("run", "REDIS_URL", "GENOS_API_KEYS", "--apply", "--ask", answers=["y", "y", "y", "n"])
        self.assertEqual(code, 1)
        self.assertIn("REDIS_URL: done", self.text)
        self.assertNotIn("GENOS_API_KEYS: done", self.text)

    def test_a_killed_run_leaves_the_ids_and_the_next_one_says_so(self):
        from genos_rotate.engine import Engine

        seen = {}
        real = Engine.run_round

        def killed(engine, rnd):
            seen.update(self.record())
            raise KeyboardInterrupt

        Engine.run_round = killed
        self.rotate("run", "GEMINI_SA_BASE64", "--apply")
        Engine.run_round = real
        self.assertEqual(seen["GEMINI_SA_BASE64"]["trace"], {"old_key_id": "oldkid00", "new_key_id": "newkid11"})
        # Ctrl-C was undone: the unused key is gone and so is the record.
        self.assertTrue(self.vendors.deleted[0].endswith("newkid11"))
        self.assertEqual(self.record(), {})
        # A real kill: the record stays.
        (self.root / "st/p1/test/state.json").write_text(json.dumps(seen))
        self.output.clear()
        self.assertEqual(self.rotate("run", "GEMINI_SA_BASE64", "--apply"), 0, self.text)
        self.assertIn("ended without a result", self.text)
        self.assertIn("newkid11", self.text)

    def test_ctrl_c_at_the_question_enables_the_old_google_key(self):
        from genos_rotate.engine import Context

        real = Context.confirm

        def confirm(ctx, question, **kwargs):
            if "did it answer" in question:
                raise KeyboardInterrupt
            return real(ctx, question, **kwargs)

        Context.confirm = confirm
        self.addCleanup(setattr, Context, "confirm", real)
        self.rotate("run", "GEMINI_SA_BASE64", "--apply")
        self.assertTrue(any(p.endswith("oldkid00:enable") for _, p in self.vendors.calls))
        self.assertEqual(self.vendors.deleted, [])

    def test_a_key_that_fails_its_test_is_deleted_once(self):
        original = self.vendors.route
        self.vendors.route = lambda m, p, h, r: (403, {}) if "aiplatform" in p else original(m, p, h, r)
        self.assertEqual(self.rotate("run", "GEMINI_SA_BASE64", "--apply"), 1)
        self.assertEqual(len(self.vendors.deleted), 1)
        self.assertNotIn("could not be deleted", self.text)

    def test_an_unproven_key_asks_before_the_old_one_is_revoked(self):
        self.change(rotation_check=False)
        code = self.rotate("run", "GEMINI_SA_BASE64", "--apply", "--ask", "--step", answers=["y", "n"])
        self.assertEqual(code, 1)
        self.assertIn("could not say that it loaded", self.text)
        self.assertIn("NOT CHECKED: backend-django runs the new GEMINI_SA_BASE64", self.text)
        self.assertEqual(self.vendors.deleted, [])

    def test_an_endpoint_that_only_looks_local_is_refused(self):
        for url in ("http://127.0.0.1:1@evil.example/", "http://127.0.0.1.evil.example/", "https://127.0.0.1/"):
            self.config.write_text(json.dumps({"endpoints": {"https://api.openai.com": url}}))
            self.assertEqual(self.rotate("run", "OPENAI_API_KEY", "--apply"), 1)

    def test_a_corrupt_record_stops_the_run(self):
        os.makedirs(self.root / "st/p1/test")
        (self.root / "st/p1/test/state.json").write_text("{")
        self.assertEqual(self.rotate("run", "FIELD_ENCRYPTION_KEYS", "--apply"), 1)
        self.assertEqual(self.state()["writes"], [])


class InventoryTests(RotateTest):
    def test_a_date_changes_one_cell_only(self):
        before = self.inventory.read_text()
        text, count = inventory.with_date(before, {"JWT_SECRET_KEY"}, dt.date(2026, 12, 1), "`rotate`")
        self.assertEqual(count, 1)
        self.assertIn("| `JWT_SECRET_KEY` (collab: `JWT_SECRET`) | api \\| collab | 2026-12-01 (`rotate`) | Everyone |", text)
        self.assertEqual(len(set(before.splitlines()) ^ set(text.splitlines())), 2)

    def test_a_date_inside_a_remark_is_not_a_rotation(self):
        text = "| Name | Last rotated |\n| --- | --- |\n| `A_KEY` | Unknown (2026-11-24: revoked some) |\n"
        self.assertIsNone(inventory.parse(text)[0].last)

    def test_run_writes_the_date_when_asked(self):
        self.rotate("run", "OPS_HEALTH_TOKEN", "--apply", "--write-inventory")
        self.assertIn("| `OPS_HEALTH_TOKEN` | api | 2026-12-01", self.inventory.read_text())

    def test_the_audit_log_counts_before_the_inventory_is_committed(self):
        self.rotate("run", "OPS_HEALTH_TOKEN", "--apply")
        self.output.clear()
        self.rotate("due")
        self.assertNotIn("OPS_HEALTH_TOKEN", self.text)


class RedactionTests(unittest.TestCase):
    def setUp(self):
        secretstr.reset_for_tests()

    def test_a_secret_cannot_be_printed(self):
        value = Secret("hunter2-hunter2")
        self.assertEqual(f"{value} {value!r} {str(value)} {[value]}", "<Secret> <Secret> <Secret> [<Secret>]")

    def test_scrub_masks_every_form(self):
        Secret(PEM)
        Secret("key-one-aaaa,key-two-bbbb")
        import base64

        body = PEM.strip().splitlines()[3]
        for text in (PEM, PEM.strip().replace("\n", "\\n"), body, "key-two-bbbb",
                     base64.b64encode(b"key-one-aaaa,key-two-bbbb").decode()):  # fmt: skip
            self.assertNotIn(text, scrub(f"x {text} y"))

    def test_scrub_masks_a_one_line_pem_and_a_json_quoted_value(self):
        one_line = PEM.strip().replace("\n", "\\n")
        Secret(one_line)
        for text in (one_line, PEM.strip().splitlines()[5], PEM):
            self.assertNotIn(text, scrub(f"x {text} y"))
        Secret('quo"ted-value')
        self.assertNotIn("ted-value", scrub(json.dumps({"k": 'quo"ted-value'})))

    def test_a_secret_in_the_arguments_is_refused(self):
        from genos_rotate.errors import RotateError

        Secret("very-secret-value")
        with self.assertRaises(RotateError):
            run(["echo", "--value=very-secret-value"])

    def test_the_documents_never_deploy_by_themselves(self):
        """Every variable write says skipDeploys (the fake asserts it too)."""
        self.assertEqual(len(railway.ALL_DOCUMENTS), 9)


if __name__ == "__main__":
    unittest.main()
