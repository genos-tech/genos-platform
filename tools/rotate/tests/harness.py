"""Every test runs the real command against fakes: a fake `railway`, `gh`, `gcloud` and vendors."""

import base64
import datetime as dt
import json
import os
import socket
import subprocess
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from genos_rotate import cli, secretstr

FAKES = Path(__file__).parent / "fakes"
TODAY = dt.date(2026, 12, 1)
HOSTS = [
    "https://api.openai.com", "https://api.anthropic.com", "https://api.cohere.com",
    "https://api.tavily.com", "https://api.giphy.com", "https://api.resend.com",
    "https://api.stripe.com", "https://api.github.com", "https://oauth2.googleapis.com",
    "https://iam.googleapis.com", "https://generativelanguage.googleapis.com",
    "https://us-central1-aiplatform.googleapis.com", "https://api.genosai.dev",
]  # fmt: skip

# fake values: long and unmistakable, so a leak test can look for them
OLD = {
    "JWT_SECRET_KEY": "old-jwt-" + "j" * 40,
    "FIELD_ENCRYPTION_KEYS": base64.urlsafe_b64encode(b"f" * 32).decode(),
    "BLIND_INDEX_KEYS": base64.urlsafe_b64encode(b"b" * 32).decode(),
    "DJANGO_SECRET_KEY": "old-django-" + "d" * 40,
    "COLLAB_INTERNAL_SECRET": "old-collab-" + "c" * 40,
    "SOCKETS_INTERNAL_SECRET": "old-sockets-" + "s" * 40,
    "OPS_HEALTH_TOKEN": "old-ops-" + "o" * 40,
    "OPENAI_API_KEY": "sk-old" + "a" * 30 + "xyz9",
    "RESEND_API_KEY": "re_old" + "r" * 30,
    "ANYMAIL_RESEND_SIGNING_SECRET": "whsec_old" + "w" * 30,
    "STRIPE_SECRET_KEY": "sk_" + "test_old" + "p" * 24,
    "STRIPE_WEBHOOK_SECRET": "whsec_oldstripe" + "q" * 24,
    "GITHUB_APP_WEBHOOK_SECRET": "old-hook-" + "h" * 40,
    "GITHUB_OAUTH_CLIENT_SECRET": "0" * 39 + "a",
    "GOOGLE_OAUTH_CLIENT_SECRET": "GOCSPX-" + "old" + "g" * 20,
    "TAVILY_API_KEY": "tvly-" + "old" + "t" * 20,
    "WEBPUSH_VAPID_PRIVATE_KEY": "v" * 43,
    "WEBPUSH_VAPID_PUBLIC_KEY": "V" * 87,
    "OPENSEARCH_APP_PASSWORD": "old-os-" + "e" * 40,
}


def rsa_pem() -> str:
    return subprocess.run(
        ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
        capture_output=True, check=True,
    ).stdout.decode()  # fmt: skip


PEM = rsa_pem()


def service_account(kid: str) -> str:
    return base64.b64encode(
        json.dumps(
            {
                "type": "service_account",
                "project_id": "proj",
                "client_email": "sa@proj.iam.gserviceaccount.com",
                "private_key_id": kid,
                "private_key": PEM,
            }
        ).encode()
    ).decode()


def base_state() -> dict:
    ring = {k: OLD[k] for k in ("FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS")}
    everywhere = {**ring, "JWT_SECRET_KEY": OLD["JWT_SECRET_KEY"], "DJANGO_SECRET_KEY": OLD["DJANGO_SECRET_KEY"]}
    django = {
        **everywhere,
        **{k: v for k, v in OLD.items() if k != "OPENSEARCH_APP_PASSWORD"},
        "OPENSEARCH_PASSWORD": "${{opensearch.OPENSEARCH_APP_PASSWORD}}",
        "GEMINI_SA_BASE64": service_account("oldkid00"),
        "GEMINI_PROJECT": "proj",
        "GEMINI_LOCATION": "us-central1",
        "GEMINI_MODEL": "a-model",
        "GITHUB_APP_ID": "123",
        "GITHUB_APP_PRIVATE_KEY": PEM,
        "GITHUB_OAUTH_CLIENT_ID": "gh-client",
        "GOOGLE_OAUTH_CLIENT_ID": "go-client",
        "LLM_PROVIDER": "production",  # an ordinary word must never be masked
    }
    services = {
        "backend-django": {"vars": django},
        "backend-collab": {
            "vars": {
                "JWT_SECRET": OLD["JWT_SECRET_KEY"],
                "COLLAB_INTERNAL_SECRET": OLD["COLLAB_INTERNAL_SECRET"],
            }
        },
        "backend-flask": {"vars": {"SOCKETS_INTERNAL_SECRET": OLD["SOCKETS_INTERNAL_SECRET"]}},
        "frontend": {"vars": {"VITE_VAPID_PUBLIC_KEY": OLD["WEBPUSH_VAPID_PUBLIC_KEY"]}},
        "opensearch": {"vars": {"OPENSEARCH_APP_PASSWORD": OLD["OPENSEARCH_APP_PASSWORD"]}},
        "email-notify": {"cron": True, "vars": {**everywhere, "RESEND_API_KEY": OLD["RESEND_API_KEY"]}},
        "schedule-tick": {
            "cron": True,
            "vars": {
                **everywhere,
                "OPENAI_API_KEY": "${{backend-django.OPENAI_API_KEY}}",
                "SOCKETS_INTERNAL_SECRET": "${{backend-django.SOCKETS_INTERNAL_SECRET}}",
            },
        },
    }
    return {
        "environments": ["production", "test"],
        "services": services,
        "loaded": {},
        "deploys": {},
        "deploy_log": [],
        "writes": [],
        "argv": [],
        "gh": [],
        "npx": [],
        "fail_npx": False,
        "app_audit": [],
        "violations": [],
        "rows": {k: [v, v] for k, v in ring.items()},
        "broken": {},
        "fail_deploy": [],
        "fail_set": "",
        "fail_ssh": [],
        "rotation_check": True,
        "report_line": True,
        "features": ["jwt_extra_public_keys", "django_secret_fallbacks"],
        "jwt_ok": True,
        "search_report": True,
        "search_failures": 0,
        "collab_hook": True,
        "blips": 0,
    }


class Vendors:
    """All vendors in one server. `good` = credentials they accept."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.good = set(OLD.values())
        self.health = 200
        self.health_first: list[int | None] = []  # answers given before `health`; None = no answer
        self.deleted: list[str] = []
        self.hook_secret = None
        self.patch_fails = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode()
                status, body = outer.route(self.command, self.path, self.headers, raw)
                if status is None:  # hang up without an answer
                    self.close_connection = True
                    return
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_DELETE = do_PATCH = _answer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def endpoints(self) -> dict[str, str]:
        return {h: f"{self.base}/{urlsplit(h).netloc}" for h in HOSTS}

    def route(self, method, path, headers, raw):
        parts = urlsplit(path)
        _, host, rest = parts.path.split("/", 2)
        self.calls.append((method, f"{host}/{rest}"))
        bearer = (headers.get("Authorization") or "").removeprefix("Bearer ")
        ok = bearer in self.good
        if host == "api.genosai.dev":
            return (self.health_first.pop(0) if self.health_first else self.health), {}
        if host == "api.openai.com":
            if rest == "v1/models":
                # echoes the key back, like a careless vendor
                return (200, {}) if ok else (401, {"error": {"message": f"bad key {bearer}"}})
            if bearer != "sk-admin-" + "z" * 30:
                return 401, {"error": {"message": "admin only"}}
            if method == "POST":
                self.good.add("sk-new" + "n" * 30)
                return 200, {"id": "sa_new", "api_key": {"value": "sk-new" + "n" * 30}}
            if method == "GET":
                return 200, {"data": [
                    {"id": "key_old", "name": "prod", "redacted_value": "sk-old***xyz9", "owner": {"type": "user"}},
                    {"id": "key_x", "name": "other", "redacted_value": "sk-oth***abc1", "owner": {"type": "user"}},
                ]}  # fmt: skip
            self.deleted.append(rest)
            return 200, {"deleted": True}
        if host == "api.resend.com":
            if rest == "domains":
                return (401, {"name": "restricted_api_key"}) if ok else (401, {"name": "validation_error", "message": "bad"})
            if bearer != "re_admin" + "z" * 30:
                return 401, {"message": "no"}
            if method == "DELETE":
                self.deleted.append(rest)
                return 200, {"deleted": True}
            if rest == "api-keys" and method == "POST":
                self.good.add("re_new" + "n" * 30)
                return 201, {"id": "k_new", "token": "re_new" + "n" * 30}
            if rest == "api-keys":
                return 200, {"data": [{"id": "k_new", "name": "new"}, {"id": "k_old", "name": "old", "created_at": "2026"}]}
            if rest == "webhooks" and method == "POST":
                return 201, {"id": "w_new", "signing_secret": "whsec_new" + "n" * 30}
            return 200, {"data": [{"id": "w_old", "endpoint": "https://api.x/email/anymail/resend/tracking/", "events": ["email.bounced"]}]}
        if host == "api.stripe.com":
            return (200, {"data": []}) if ok else (401, {"error": {"message": "Invalid"}})
        if host == "api.tavily.com":
            return (200, {}) if ok else (401, {})
        if host == "api.github.com":
            if rest == "app/hook/config":
                if method == "PATCH":
                    if self.patch_fails:
                        self.patch_fails = False
                        return 500, {"message": "oops"}
                    self.hook_secret = json.loads(raw)["secret"]
                return 200, {}
            if rest.startswith("applications/"):
                secret = base64.b64decode((headers.get("Authorization") or "").removeprefix("Basic ")).decode().split(":")[1]
                return (404, {}) if secret in self.good else (401, {"message": "Bad credentials"})
            return (200, {}) if ok else (401, {})
        if host == "oauth2.googleapis.com":
            form = {k: v[0] for k, v in parse_qs(raw).items()}
            if "assertion" in form:
                return 200, {"access_token": "ya29.vertex-token-" + "v" * 20}
            return 400, {"error": "invalid_grant" if form["client_secret"] in self.good else "invalid_client"}
        if host == "iam.googleapis.com":
            if method == "POST" and rest.endswith("/keys"):
                return 200, {"name": "projects/proj/serviceAccounts/sa@proj.iam.gserviceaccount.com/keys/newkid11",
                             "privateKeyData": service_account("newkid11")}  # fmt: skip
            if method == "GET":
                return 200, {"keys": [{"name": "x/keys/stray222", "validAfterTime": "2025"}]}
            if method == "DELETE":
                self.deleted.append(rest)
            return 200, {}
        if host == "us-central1-aiplatform.googleapis.com":
            return 200, {"totalTokens": 1}
        return 404, {"message": f"no fake for {host}"}


class RotateTest(unittest.TestCase):
    def openai_is_set(self):
        """The OpenAI key left production (2026-11-29), so its catalogue row says `absent`. These tests
        exercise the handler that still ships, so they put the row back as if the key were set."""
        real = cli.catalogue

        def catalogue():
            data = real()
            for entry in data["secrets"]:
                if entry["name"] == "OPENAI_API_KEY":
                    entry.pop("absent", None)
                    entry["services"] = {
                        "OPENAI_API_KEY": ["backend-django", "opensearch-reindexer", "schedule-tick"]
                    }
            return data

        patcher = mock.patch.object(cli, "catalogue", catalogue)
        patcher.start()
        self.addCleanup(patcher.stop)

    def setUp(self):
        secretstr.reset_for_tests()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state_file = self.root / "railway.json"
        self.vendors = Vendors()
        self.addCleanup(self.vendors.server.shutdown)
        self.addCleanup(self.vendors.server.server_close)
        self._stay_on_this_machine()
        self.config = self.root / "config.json"
        self.config.write_text(
            json.dumps(
                {
                    "endpoints": self.vendors.endpoints(),
                    "health": {"backend-django": "https://api.genosai.dev/health"},
                    "health_attempts": 2,
                    "health_pause": 0,
                }
            )
        )
        self.inventory = self.root / "SECRETS_INVENTORY.md"
        self.inventory.write_text((Path(__file__).parent / "inventory_fixture.md").read_text())
        self.output: list[str] = []
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ["PATH"] = f"{FAKES}:{old['PATH']}"
        os.environ["FAKE_STATE"] = str(self.state_file)
        self.save(base_state())
        state = self.state()
        state["loaded"] = {
            s: {k: self._render(state, v) for k, v in d["vars"].items()}
            for s, d in state["services"].items()
        }
        self.save(state)
        self.all_secrets = set(OLD.values()) | {PEM, service_account("oldkid00")}

    def _stay_on_this_machine(self) -> None:
        """A production run takes the health addresses from the catalogue, and no config may replace
        the vendors there: point health at the fake, and fail on any connection to another machine."""
        real_catalogue, real_connect, outside = cli.catalogue, socket.create_connection, []

        def catalogue():
            data = real_catalogue()
            data["environments"]["production"]["health"] = {
                "backend-django": f"{self.vendors.base}/api.genosai.dev/health"
            }
            return data

        def connect(address, *args, **kwargs):
            if address[0] != "127.0.0.1":
                outside.append(address[0])
                raise AssertionError(f"a test tried to reach {address[0]}")
            return real_connect(address, *args, **kwargs)

        for patcher in (
            mock.patch.object(cli, "catalogue", catalogue),
            mock.patch.object(socket, "create_connection", connect),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: self.assertEqual(outside, []))

    @staticmethod
    def _render(state, value):
        if value.startswith("${{"):
            service, name = value[3:-2].split(".")
            return state["services"][service]["vars"][name]
        return value

    def state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def save(self, state: dict) -> None:
        self.state_file.write_text(json.dumps(state))

    def change(self, **fields) -> None:
        self.save({**self.state(), **fields})

    def vars(self, service: str) -> dict:
        return self.state()["services"][service]["vars"]

    def rotate(self, *argv, answers=(), secrets=(), environment="test", tty=False, today=TODAY) -> int:
        answers, secrets = list(answers), list(secrets)
        self.all_secrets |= {s for s in secrets if len(s) > 6}
        args = [argv[0], "--inventory", str(self.inventory), "--state-dir", str(self.root / "st")]
        if environment:
            args += ["--environment", environment, "--project", "p1", "--poll", "0"]
            if environment != "production":
                args += ["--config", str(self.config)]
        if argv[0] in ("run", "finish") and "--ask" not in argv and environment != "production":
            args.append("--yes")
        args += [a for a in argv[1:] if a != "--ask"]

        def ask(prompt):
            self.output.append(prompt)
            return answers.pop(0) if answers else ""

        def ask_secret(prompt):
            self.output.append(prompt)
            return secrets.pop(0) if secrets else ""

        return cli.main(args, out=self.output.append, ask=ask, ask_secret=ask_secret, isatty=lambda: tty, today=today)

    @property
    def text(self) -> str:
        return "\n".join(self.output)

    def assert_no_leak(self):
        """No old or new secret in the output, the local files, the arguments of any program."""
        state = self.state()
        secret_names = set(OLD) | {"JWT_PRIVATE_KEY", "GEMINI_SA_BASE64", "OPENSEARCH_TLS_KEY"}
        values = set(self.all_secrets)
        for service in state["services"].values():
            for name, value in service["vars"].items():
                if name in secret_names and "${{" not in value:
                    values |= {value, *value.split(",")}
        values -= {v for v in values if v.startswith("V" * 10)}
        files = [p for p in (self.root / "st").rglob("*") if p.is_file()]
        haystacks = {
            "output": self.text,
            "argv": json.dumps(state["argv"]),
            "app audit": json.dumps(state["app_audit"]),
            **{p.name: p.read_text() for p in files},
        }
        for value in values:
            for line in value.splitlines():
                if len(line) < 12 or line.startswith("-----"):
                    continue
                for where, text in haystacks.items():
                    self.assertNotIn(line, text, f"a secret is in {where}")
        for path in files:
            self.assertEqual(path.stat().st_mode & 0o077, 0, f"{path} is readable by others")
