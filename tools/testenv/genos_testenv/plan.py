"""What runs in the test environment, and every variable it may have (services.json).

services.json IS the allow-list: a service gets the variables written there and no other. A value is

- plain text: a switch or a setting, written in the file for everyone to read;
- a reference, "${{service.NAME}}": `fill` writes it out before Railway gets it. Railway makes a
  reference to a service that is not deployed yet empty, and the services need each other's address,
  so no order of starting would do;
- "<make:KIND>": a new random secret for this run, never kept on this machine;
- "<file:NAME>": the text of a file next to this one.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from genos_rotate.errors import RotateError as Stop
from genos_rotate.proc import run
from genos_rotate.secretstr import Secret

HERE = Path(__file__).resolve().parent
PLATFORM = HERE.parents[2]
REPOS = {name: f"genos-tech/genos-{name}" for name in ("api", "sockets", "collab", "frontend", "platform")}

# Never in a test environment, whatever services.json says: each one reaches a real person, real
# money or a paid service.
FORBIDDEN = re.compile(
    r"^(RESEND_|ANYMAIL_|STRIPE_|APNS_|WEBPUSH_|VITE_VAPID|LIVEKIT_|VITE_LIVEKIT|HUDDLES_|CLAUDE_|ANTHROPIC_|"
    r"GEMINI_|VERTEX_|COHERE_|TAVILY_|GIPHY_|GOOGLE_|GITHUB_|APPLE_|VITE_POSTHOG|OPS_|SENTRY_|"
    r"RAILWAY_|EXTERNAL_CRON_|FILE_PURGE_|TURNSTILE_|GENOS_EDGE_)"
)
# A value anyone may read and production may well have too: a switch, a number, a plain word, or a
# service's address on the private network of its own project. An address with a password in it does
# not match, so it is still compared.
SWITCH = re.compile(
    r"\d{1,5}|RS256|[a-z][a-z_-]{0,23}(\.railway\.internal)?|"
    r"(https?://)?[a-z][a-z-]{0,23}\.railway\.internal(:\d{1,5})?(/api/v\d)?"
)
# The two names of a paid service that are needed: they point at our stand-in, and only there.
STAND_IN = {
    "OPENAI_API_KEY": "not-a-key-the-embed-service-answers",
    "OPENAI_BASE_URL": "http://${{embed.RAILWAY_PRIVATE_DOMAIN}}:8893/v1",
}
REFERENCE = re.compile(r"\$\{\{(?:([\w-]+)\.)?(\w+)\}\}")

# Ends the service at STOP_AT (unix time), on Railway itself: with the restart rule "never" nothing
# runs, or costs, after it. A start after STOP_AT ends at once. The exit code is 0 at the time limit,
# so that Railway does not report a crash.
DEADLINE = (
    'left=$((STOP_AT - $(date +%s))); [ "$left" -gt 0 ] || { echo "test environment: time is up"; exit 0; }; '
    'timeout -k 30 "$left" sh -c "$TESTENV_RUN"; code=$?; '
    '[ "$(date +%s)" -lt "$STOP_AT" ] || exit 0; exit "$code"'
)
START = f"sh -c '{DEADLINE}'"


@dataclass
class Service:
    name: str
    spec: dict
    values: dict[str, str | Secret] = field(default_factory=dict)

    @property
    def public(self) -> bool:
        """Has an address on the internet. Only one service has: the web app, which passes the rest on."""
        return self.spec.get("public", False)


def load(path: Path = HERE / "services.json") -> dict[str, dict]:
    specs = json.loads(path.read_text())
    problems = []
    for name, spec in specs.items():
        for var, value in spec["env"].items():
            if FORBIDDEN.match(var):
                problems.append(f"{name}: {var} must never be in a test environment")
            if var.startswith("OPENAI_") and value != STAND_IN.get(var):
                problems.append(f"{name}: {var} may only point at the stand-in, never at OpenAI")
            for service, _ in REFERENCE.findall(value):
                if service and service not in specs:
                    problems.append(f"{name}: {var} refers to {service}, which is not in the plan")
        if "OPENAI_API_KEY" in spec["env"] and "OPENAI_BASE_URL" not in spec["env"]:
            problems.append(f"{name}: OPENAI_API_KEY without OPENAI_BASE_URL would ask OpenAI itself")
    if problems:
        raise Stop("services.json: " + "; ".join(problems))
    return specs


def dockerfile_cmd(text: str) -> str:
    """The shell text of a Dockerfile's `CMD ["sh", "-c", "..."]`, so that the api starts as in production."""
    found = re.search(r"^CMD (\[.*?\])\s*\Z", text.replace("\\\n", ""), re.M | re.S)
    try:
        shell, flag, script = json.loads(found[1]) if found else ("", "", "")
    except ValueError:
        shell = flag = script = ""
    if (shell, flag) != ("sh", "-c"):
        raise Stop('the api\'s Dockerfile does not end with CMD ["sh", "-c", "..."]; read it and change plan.py')
    return script


class Maker:
    """New secrets for one run. A pair or a set (the JWT keys, the certificates) is made once."""

    def __init__(self) -> None:
        self._made: dict[str, Secret] = {}

    def make(self, kind: str) -> Secret:
        if kind == "hex":
            return Secret(secrets.token_hex(24))
        if kind == "fernet":
            return Secret(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
        if kind in ("jwt-private", "jwt-public"):
            return self._once(kind, self._jwt)
        if kind in ("tls-ca", "tls-cert", "tls-key"):
            return self._once(kind, self._tls)
        raise Stop(f"services.json: unknown <make:{kind}>")

    def _once(self, kind: str, maker) -> Secret:
        if kind not in self._made:
            self._made |= maker()
        return self._made[kind]

    @staticmethod
    def _jwt() -> dict[str, Secret]:
        private = run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"])
        public = run(["openssl", "pkey", "-pubout"], stdin=private)
        return {"jwt-private": Secret(private), "jwt-public": Secret(public)}

    @staticmethod
    def _tls() -> dict[str, Secret]:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "certs"
            run(["bash", str(PLATFORM / "docker/opensearch/make-certs.sh"), str(out)])
            names = {"tls-ca": "ca.b64", "tls-cert": "node.b64", "tls-key": "node-key.b64"}
            return {kind: Secret((out / file).read_text().strip()) for kind, file in names.items()}


def build(specs: dict[str, dict], *, stop_at: int, api_dockerfile: str) -> list[Service]:
    """The services with this run's values, in the order they start."""
    maker, out = Maker(), []
    for name, spec in sorted(specs.items(), key=lambda item: item[1]["wave"]):
        service = Service(name, spec)
        for var, text in spec["env"].items():
            made = re.fullmatch(r"<(make|file):([\w.-]+)>", text)
            if made and made[1] == "make":
                service.values[var] = maker.make(made[2])
            elif made:
                service.values[var] = (HERE / made[2]).read_text()
            else:
                service.values[var] = text
        start = dockerfile_cmd(api_dockerfile) if spec["start"] == "<dockerfile-cmd>" else spec["start"]
        service.values |= {"TESTENV_RUN": start, "STOP_AT": str(stop_at)}
        if "port" in spec:
            service.values["PORT"] = str(spec["port"])
        out.append(service)
    return out


def host(service: str) -> str:
    """A service's name on the private network, as Railway gives it."""
    return f"{service.lower()}.railway.internal"


def fill(services: list[Service], address: str | None = None) -> None:
    """Writes out every reference. `address` is the web app's public one: until Railway has given it,
    the references to it stay. A value made of a secret stays a secret."""
    by_name = {s.name: s for s in services}

    def written_out(service: str, value: str | Secret) -> str | Secret:
        if not REFERENCE.search(plain(value)):
            return value
        secret = isinstance(value, Secret)

        def one(match: re.Match) -> str:
            nonlocal secret
            owner, name = match[1] or service, match[2]
            if name == "RAILWAY_PRIVATE_DOMAIN":
                return host(owner)
            if name == "RAILWAY_PUBLIC_DOMAIN" and by_name[owner].public:
                return address or f"${{{{{owner}.{name}}}}}"
            if name not in by_name[owner].values:
                raise Stop(f"{service}: a reference to {owner}.{name}, which does not exist")
            found = written_out(owner, by_name[owner].values[name])
            secret = secret or isinstance(found, Secret)
            return plain(found)

        text = REFERENCE.sub(one, plain(value))
        return Secret(text) if secret else text

    for s in services:
        for name, value in s.values.items():
            s.values[name] = written_out(s.name, value)


def plain(value: str | Secret) -> str:
    return value.reveal() if isinstance(value, Secret) else value
