"""How each kind of secret is rotated. `catalogue.json` says which secret uses which class."""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import keys, verify
from .engine import SKIPPED, WAVE_STORE, WAVE_VERIFIER, Context, Hook, Round
from .errors import RotateError, Unconfirmed
from .http import error_text
from .proc import run, run_bytes
from .railway import SHARED, is_reference
from .secretstr import Plain, Secret

API = "backend-django"
COLLAB = "backend-collab"
REPO = Path(__file__).resolve().parents[3]
# Pinned: it receives a live token, and npx would otherwise fetch the newest release unasked.
WRANGLER = "wrangler@4.165.0"
REFRESH_DAYS = 7  # SIMPLE_JWT refresh lifetime: how long an old token can still come back
PLACEHOLDER = Plain("<new>")
NOTHING = "nothing was pasted"


def gh_secret_set(spec: dict) -> list[str]:
    """`env` in the catalogue: the secret of a GitHub environment, which only the branches it names
    can read. A repository secret of the same name would be readable from every branch."""
    where = ["--env", spec["env"]] if spec.get("env") else []
    return ["gh", "secret", "set", spec["name"], "--repo", spec["repo"], *where]


def gh_place(spec: dict) -> str:
    return f"{spec['repo']}, environment {spec['env']}" if spec.get("env") else spec["repo"]


class Rotation:
    tier = "?"
    whole = False
    unproven = False  # True when the api could not say that it loaded the new value

    def __init__(self, entry: dict, ctx: Context) -> None:
        self.entry, self.ctx = entry, ctx
        self.name: str = entry["name"]
        self.covers: list[str] = entry.get("covers", [self.name])
        self.new: dict[str, Secret] = {}

    # ---- what the dry run says, and --apply does, before anything is written
    def prepare_lines(self) -> list[str]:
        return []

    def prepare(self) -> None: ...

    def undo_prepare(self) -> None:
        """Throw away a new key nobody uses. Called only when nothing of it is live."""

    def rounds(self) -> list[Round]:
        return []

    def retire_lines(self) -> list[str]:
        return []

    def retire(self) -> None: ...

    def finish_rounds(self) -> list[Round]:
        raise RotateError(f"{self.name} has nothing to finish")

    def outcome(self) -> str:
        return "done"

    def trace(self) -> dict:
        """Ids (never values) that tell, after a killed run, which key is which."""
        return {}

    # ---- helpers
    def value(self, name: str) -> Secret:
        return self.new.get(name, PLACEHOLDER)

    def spread(self, values: dict[str, Secret]) -> Round:
        """A round that puts each value on every service that holds its variable.

        A service that holds it as a `${{...}}` reference is deployed, never written.
        """
        ctx, rnd = self.ctx, Round(f"set {', '.join(sorted(values))}")
        for name, value in values.items():
            if ctx.railway is None:
                for service in self.entry.get("services", {}).get(name, []):
                    rnd.writes[(service, name)] = value
                continue
            for held in ctx.holders({name}):
                reference = held.reference
                if ctx.apply:  # decided by the stored text itself, not by the listing
                    old = ctx.old(held.service, name)
                    reference = old is not None and is_reference(old.reveal())
                if reference:
                    rnd.follow.add(held.service)
                else:
                    rnd.writes[(held.service, name)] = value
        return rnd

    def live_value(self, name: str) -> Secret | None:
        """The one value every holder has. Two different values stop the run (a pasted copy)."""
        found: dict[str, list[str]] = {}
        value = None
        for held in self.ctx.holders({name}):
            if held.sealed:
                continue
            got = self.ctx.rendered(held.service, name)
            if got is None or not got:
                continue
            value = got
            found.setdefault(got.fp(), []).append(held.service)
        if len(found) > 1:
            groups = "; ".join(", ".join(services) for services in found.values())
            raise RotateError(
                f"{name} is not the same on every service ({groups}). Make them equal first: "
                "one service has a stale pasted copy."
            )
        return value

    def require_holders(self, rnd: Round, name: str) -> Round:
        if self.ctx.apply and not any(n == name for _, n in rnd.writes):
            raise RotateError(f"no service holds {name} as its own value: nothing to rotate")
        return rnd

    def loaded_check(self, name: str, fingerprint) -> tuple[str, object]:
        """The running api container read the new value (it needs `rotation_check`, genos-api)."""

        def check() -> str | None:
            report = container_report(self.ctx)
            if report is None:
                self.ctx.say("    (rotation_check is not deployed)")
                self.unproven = True
                return SKIPPED
            got = report.get("fingerprints", {}).get(name)
            return None if got == fingerprint() else f"{API} does not run the new {name}"

        return (f"{API} runs the new {name}", check)

    def add_loaded_check(self, rnd: Round, name: str, value: Secret) -> None:
        if self.ctx.railway is None:
            holds = API in self.entry.get("services", {}).get(name, [])
        else:
            holds = self.ctx.is_held(API, name)
        if holds:
            rnd.checks.append(self.loaded_check(name, lambda: value.fp()))

    def add_search_check(self, rnd: Round) -> None:
        """For a round that changes how the api talks to OpenSearch. The health URL does not
        touch OpenSearch, so without this a round could pass while search is broken."""
        if API not in rnd.services():
            return

        def check() -> str | None:
            # OpenSearch may still be booting right after its deploy: up to two minutes.
            attempts = self.ctx.config.get("health_attempts", 24)
            problem = "no answer"
            for attempt in range(attempts):
                if attempt:
                    time.sleep(self.ctx.config.get("health_pause", 5))
                try:
                    report = container_report(self.ctx)
                except RotateError as exc:
                    problem = str(exc)
                    continue
                search = None if report is None else report.get("opensearch")
                if search is None:  # no `rotation_check`, or a release that does not report it
                    self.unproven = True
                    return SKIPPED
                if search.get("ok"):
                    return None
                problem = f"the request fails ({search.get('error')})"
            return problem

        rnd.checks.append((f"{API} can reach OpenSearch", check))

    def escrow(self, label: str, value: Secret) -> None:
        """Hand the value to the operator's password manager, on stdin, before it goes live."""
        ctx = self.ctx
        command = ctx.options.escrow_command
        if not command:
            if ctx.environment == "production" and not ctx.options.no_escrow:
                raise RotateError(
                    f"{self.name}: a copy must be kept outside Railway (BACKUP_RESTORE: without "
                    "the keys a backup is unreadable). Pass --escrow-command, for example "
                    "'pbcopy', or --no-escrow if you accept that."
                )
            return
        # The operator's own command. The value is on stdin; its output is not shown.
        done = subprocess.run(
            shlex.split(command), input=value.reveal().encode(), capture_output=True, check=False
        )
        if done.returncode != 0:
            raise RotateError(f"the escrow command failed (exit {done.returncode})")
        ctx.say(f"  Handed {label} to the escrow command. Save it as '{label}', then go on.")
        ctx.confirm("  Saved?", always=True)


def container_report(ctx: Context) -> dict | None:
    """`manage.py rotation_check` on the api: fingerprints and booleans, never a value."""
    if ctx.options.no_container_check:
        return None
    try:
        raw = ctx.railway.container(API, "python manage.py rotation_check")
    except RotateError as exc:
        if "Unknown command" in str(exc):
            return None
        raise
    # The api writes its log lines as JSON too, before and after the report: take the line that
    # is the report, not the last line that is JSON.
    for line in reversed(raw.splitlines()):
        if line.startswith("{"):
            try:
                found = json.loads(line)
            except ValueError:
                continue
            if "fingerprints" in found:
                return found
    raise RotateError("rotation_check answered something unexpected")


# ------------------------------------------------------------------ tier A: our own


class RandomSecret(Rotation):
    tier = "A"

    def prepare_lines(self) -> list[str]:
        return ["generate a new random value"]

    def prepare(self) -> None:
        self.live_value(self.name)
        self.new[self.name] = keys.random_token()

    def rounds(self) -> list[Round]:
        value = self.value(self.name)
        names = [self.name, *self.entry.get("aliases", [])]
        rnd = self.require_holders(self.spread({n: value for n in names}), self.name)
        rnd.title = f"new {self.name}"
        store = self.entry.get("deploy_first")
        if store and store in rnd.services():
            rnd.waves[store] = WAVE_STORE
        if store == "opensearch":
            self.add_search_check(rnd)
        for name in names:
            self.add_loaded_check(rnd, name, value)
        for spec in self.entry.get("github_secrets", []):
            rnd.hooks.append(self._github_hook(spec, value))
        return [rnd]

    def _github_hook(self, spec: dict, value: Secret) -> Hook:
        def put(secret: Secret) -> None:
            run(
                gh_secret_set(spec),
                stdin=secret.reveal(),
            )

        def undo() -> None:
            old = self.ctx.old(API, self.name)
            if old is not None and not is_reference(old.reveal()):
                put(old)

        return Hook(
            f"set the Actions secret {spec['name']} in {gh_place(spec)}", lambda: put(value), undo
        )


class DjangoSecretKey(RandomSecret):
    """Django's signing key. The old one stays as a verify-only fallback unless it leaked."""

    FALLBACK = "DJANGO_SECRET_KEY_FALLBACKS"

    def prepare_lines(self) -> list[str]:
        keep = (
            "drop any fallback (--leaked: the old key must stop verifying now)"
            if self.ctx.options.leaked
            else "keep the old value as a verify-only fallback, so unsubscribe links already sent work"
        )
        return ["generate a new random value", keep]

    def rounds(self) -> list[Round]:
        rnd = super().rounds()[0]
        ctx = self.ctx
        if ctx.options.leaked:
            if not ctx.apply or ctx.old(API, self.FALLBACK) is not None:
                rnd.writes[(API, self.FALLBACK)] = None
            return [rnd]
        if ctx.apply:
            report = container_report(ctx) or {}
            if "django_secret_fallbacks" not in report.get("features", []):
                raise RotateError(
                    "the running api does not read DJANGO_SECRET_KEY_FALLBACKS yet, so every "
                    "unsubscribe link already sent would break. Deploy genos-api first, or pass "
                    "--leaked to accept that."
                )
            old = self.live_value(self.name)
            if old is None:
                raise RotateError("the old DJANGO_SECRET_KEY cannot be read (sealed)")
            rnd.writes[(API, self.FALLBACK)] = old
        else:
            rnd.writes[(API, self.FALLBACK)] = PLACEHOLDER
        return [rnd]


class Keyring(Rotation):
    """A comma-separated ring, newest first. Four steps, so no service ever meets a key it lacks:

    1. [old, new] everywhere: every service can READ the new key; all still write the old one.
    2. [new, old] everywhere: writes use the new key.  Then re-encrypt every row.
    3. [new] everywhere: the old key is gone.
    """

    tier = "A"
    REENCRYPT = "python manage.py rotate_field_keys"
    resumed = False

    def prepare_lines(self) -> list[str]:
        return [
            "generate a new key; every service must hold the same ring first",
            "hand the new ring to the escrow command (password manager)",
        ]

    def prepare(self) -> None:
        ctx = self.ctx
        if ctx.holders({"OAUTH_TOKEN_ENCRYPTION_KEY"}) and self.name == "FIELD_ENCRYPTION_KEYS":
            raise RotateError("a service still holds the old name OAUTH_TOKEN_ENCRYPTION_KEY: remove it first")
        rings: dict[str, tuple[str, ...]] = {}
        for held in ctx.holders({self.name}):
            if held.service == SHARED:
                continue
            got = None if held.sealed else ctx.rendered(held.service, self.name)
            if got is None:
                raise RotateError(f"{self.name} on {held.service} is sealed: the old key is needed")
            rings[held.service] = tuple(k.strip() for k in got.reveal().split(",") if k.strip())
        if not rings:
            raise RotateError(f"no service holds {self.name}")
        state = ctx.store.get(self.name)
        known = {Secret(k).fp(): k for ring in rings.values() for k in ring}
        longest = max(rings.values(), key=len)
        if state or len(longest) > 1:
            self._resume(state, known, longest)
        else:
            if len(set(rings.values())) > 1:
                odd = sorted(s for s, r in rings.items() if r != rings.get(API, longest))
                raise RotateError(f"{self.name} differs on {', '.join(odd)}: make the rings equal first")
            self.old_key, self.new_key = Secret(longest[0]), keys.keyring_key()
        # Every key that will go live, resumed ones too unless the record proves it was saved.
        if state.get("new") != self.new_key.fp() or not state.get("escrowed"):
            self.escrow(
                f"{self.name} (new,old)",
                Secret(f"{self.new_key.reveal()},{self.old_key.reveal()}"),
            )
        ctx.store.put(
            self.name,
            {
                "old": self.old_key.fp(),
                "new": self.new_key.fp(),
                "escrowed": bool(ctx.options.escrow_command),
                "started": ctx.options.today.isoformat(),
            },
        )

    def undo_prepare(self) -> None:
        if not self.resumed:
            self.ctx.store.put(self.name, None)

    def _resume(self, state: dict, known: dict[str, str], longest: tuple[str, ...]) -> None:
        pick = self.ctx.options.ring_new
        if state and state.get("new") in known:
            new, old = state["new"], state["old"]
        elif pick and len(longest) == 2:
            first, second = (Secret(k).fp() for k in longest)
            new, old = (first, second) if pick == "first" else (second, first)
        elif state:
            # Nothing was written with the new key: start over with a fresh one.
            if len(longest) != 1:
                raise RotateError(f"{self.name}: the ring does not match the saved state")
            self.old_key, self.new_key = Secret(longest[0]), keys.keyring_key()
            self.ctx.say(f"  {self.name}: an earlier run ended before its key was used; a fresh key.")
            return
        else:
            raise RotateError(
                f"{self.name} already holds {len(longest)} keys: a rotation is half-done and this "
                "machine has no record of it. Say which key is the new one: --ring-new first|second."
            )
        self.ctx.say(f"  {self.name}: resuming the rotation started earlier.")
        self.resumed = True
        self.new_key = Secret(known[new])
        # The old key is already gone everywhere only when the last round had finished.
        self.old_key = Secret(known[old]) if old in known else self.new_key

    def rounds(self) -> list[Round]:
        if self.ctx.apply:
            new, old = self.new_key.reveal(), self.old_key.reveal()
        else:
            new, old = "new", "old"
        both = lambda a, b: Secret(f"{a},{b}") if self.ctx.apply else Plain(f"{a},{b}")  # noqa: E731
        last = Secret(new) if self.ctx.apply else Plain(new)
        out = []
        steps = [
            ("every service can read the new key (old first)", both(old, new)),
            ("every service writes with the new key (new first)", both(new, old)),
            ("the old key is dropped", last),
        ]
        if self.ctx.apply and new == old:
            steps = steps[2:]
        for title, value in steps:
            rnd = self.require_holders(self.spread({self.name: value}), self.name)
            rnd.title = f"{self.name}: {title}"
            self.add_loaded_check(rnd, self.name, value)
            out.append(rnd)
        if len(out) == 3:
            out[1].hooks.append(
                Hook("re-encrypt every row, then prove nothing is left (rotate_field_keys)", self._reencrypt)
            )
            out[2].before.append(
                Hook("prove again that no row is under the old key", self._nothing_left)
            )
        out[-1].checks.append(("every row opens with the new key alone", self._readable))
        return out

    def _reencrypt(self) -> None:
        for _ in range(3):
            self.ctx.railway.container(API, self.REENCRYPT, timeout=1800)
            if self._left() == 0:
                return
        raise RotateError("rows are still under the old key after three runs")

    def _left(self) -> int:
        out = self.ctx.railway.container(API, f"{self.REENCRYPT} --dry-run", timeout=1800)
        counts = re.findall(r"would change (\d+)", out)
        if not counts:
            raise RotateError("rotate_field_keys --dry-run answered something unexpected")
        return sum(int(c) for c in counts)

    def _nothing_left(self) -> None:
        if self._left():
            # A slow cron that started before the switch wrote one more row.
            self._reencrypt()

    def _readable(self) -> str | None:
        left = self._left()  # exits non-zero, so raises, when a row opens with no key
        return f"{left} value(s) are not under the new key" if left else None

    def retire_lines(self) -> list[str]:
        return [
            "keep the old key in the password manager for as long as a backup made before today exists"
        ]

    def retire(self) -> None:
        self.ctx.store.put(self.name, None)
        self.ctx.say(f"  {self.retire_lines()[0]}")


class SessionTokens(Rotation):
    """JWT signing. First run: the HS256 -> RS256 switch (MIP-2243). Later: a new RS256 pair."""

    tier = "A"
    LIVE = {"JWT_SIGNING_ALGORITHM", "JWT_ACCEPT_HS256"}

    def __init__(self, entry: dict, ctx: Context) -> None:
        super().__init__(entry, ctx)
        self.switching = True
        if ctx.railway is not None:
            live = ctx.plain(API, self.LIVE)
            self.switching = live.get("JWT_SIGNING_ALGORITHM", "").strip().upper() != "RS256"

    def prepare_lines(self) -> list[str]:
        if self.switching:
            return [
                "generate an RSA-3072 pair and a new random JWT_SECRET_KEY",
                "EVERYONE SIGNS IN AGAIN ONCE, at round 2 (no HS256 overlap: a leaked JWT_SECRET_KEY "
                "can forge a session for as long as HS256 is accepted)",
            ]
        if self.ctx.options.leaked:
            return ["generate an RSA-3072 pair", "EVERYONE SIGNS IN AGAIN (--leaked: no overlap)"]
        return [
            "generate an RSA-3072 pair; the old public key keeps verifying "
            f"for {REFRESH_DAYS} days, so nobody is signed out"
        ]

    def prepare(self) -> None:
        ctx = self.ctx
        if not ctx.options.no_container_check:
            report = container_report(ctx)
            if report is None:
                raise RotateError(
                    "the api does not have `rotation_check` yet, so a bad token switch could not "
                    "be seen. Deploy genos-api first (or --no-container-check)."
                )
            if not self.switching:
                if "jwt_extra_public_keys" not in report.get("features", []):
                    raise RotateError("the running api cannot hold two public keys: deploy genos-api first")
                # A collab without the hook would refuse every live token in round 2, and nothing
                # else would notice. `grep` fails when the text is not there.
                try:
                    found = ctx.railway.container(COLLAB, "grep -l JWT_EXTRA_PUBLIC_KEYS server.js")
                except RotateError:
                    found = ""
                if "server.js" not in found:
                    raise RotateError("the running collab cannot hold two public keys: deploy genos-collab first")
        private = keys.rsa_private_key()
        public = keys.public_key(private)
        self.new = {
            "JWT_PRIVATE_KEY": private,
            "JWT_PUBLIC_KEY": public,
            "JWT_KEY_ID": keys.key_id(public),
        }
        if self.switching:
            self.new["JWT_SECRET_KEY"] = keys.random_token()
        else:
            old = ctx.rendered(API, "JWT_PUBLIC_KEY")
            # JWT_SECRET_KEY signs nothing any more; a roll does not touch it.
            self.covers = ["JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY"]
            if old is None:
                raise RotateError("the current JWT_PUBLIC_KEY is not readable on backend-django")
            # Beside whatever is still accepted: a roll within 7 days must not drop the first one.
            extra = ctx.rendered(API, "JWT_EXTRA_PUBLIC_KEYS")
            kept = extra.reveal().strip() if extra else ""
            self.new["EXTRA_BEFORE"] = Plain(f"{kept}\n{public.reveal()}".strip())
            self.new["EXTRA_AFTER"] = Plain(
                kept if old.reveal().strip() in kept else f"{kept}\n{old.reveal()}".strip()
            )

    def rounds(self) -> list[Round]:
        return self._switch() if self.switching else self._roll()

    def _switch(self) -> list[Round]:
        first = Round("the api and collab get the RS256 key; nothing is signed with it yet")
        for name in ("JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY", "JWT_KEY_ID"):
            first.writes[(API, name)] = self.value(name)
        first.writes[(COLLAB, "JWT_PUBLIC_KEY")] = self.value("JWT_PUBLIC_KEY")
        first.waves[COLLAB] = WAVE_VERIFIER
        first.checks.append(
            self._jwt_check("the api loaded the key and still signs HS256", alg="HS256", hs=True)
        )

        second = self.spread({"JWT_SECRET_KEY": self.value("JWT_SECRET_KEY")})
        second.title = "cutover: RS256 only, HS256 refused, JWT_SECRET_KEY replaced (sign-out)"
        second.writes[(API, "JWT_SIGNING_ALGORITHM")] = Plain("RS256")
        for service in (API, COLLAB):
            second.writes[(service, "JWT_ACCEPT_HS256")] = Plain("false")
        second.writes[(COLLAB, "JWT_SECRET")] = None
        second.waves[COLLAB] = WAVE_VERIFIER
        second.checks.append(
            self._jwt_check("the api signs RS256 and refuses HS256", alg="RS256", hs=False)
        )
        self.add_loaded_check(second, "JWT_SECRET_KEY", self.value("JWT_SECRET_KEY"))
        return [first, second]

    def _roll(self) -> list[Round]:
        first = Round("the api and collab accept the new public key beside the old one")
        second = Round("the api signs with the new key")
        for service in (API, COLLAB):
            first.writes[(service, "JWT_EXTRA_PUBLIC_KEYS")] = self.value("EXTRA_BEFORE")
            second.writes[(service, "JWT_PUBLIC_KEY")] = self.value("JWT_PUBLIC_KEY")
            second.writes[(service, "JWT_EXTRA_PUBLIC_KEYS")] = (
                None if self.ctx.options.leaked else self.value("EXTRA_AFTER")
            )
        for name in ("JWT_PRIVATE_KEY", "JWT_KEY_ID"):
            second.writes[(API, name)] = self.value(name)
        for rnd in (first, second):
            rnd.waves[COLLAB] = WAVE_VERIFIER
            rnd.checks.append(
                self._jwt_check("the api signs RS256 and verifies its own token", alg="RS256", hs=False)
            )
        self.add_loaded_check(second, "JWT_PRIVATE_KEY", self.value("JWT_PRIVATE_KEY"))
        return [first, second]

    def _jwt_check(self, title: str, *, alg: str, hs: bool):
        def check() -> str | None:
            report = container_report(self.ctx)
            if report is None:
                self.unproven = True
                return SKIPPED
            jwt = report.get("jwt", {})
            if jwt.get("algorithm") != alg:
                return f"it signs {jwt.get('algorithm')}"
            if not jwt.get("signs_and_verifies"):
                return "it cannot verify its own token"
            if bool(jwt.get("accepts_hs256")) is not hs:
                return f"it {'accepts' if jwt.get('accepts_hs256') else 'refuses'} HS256"
            return None

        return (title, check)

    def outcome(self) -> str:
        return "done" if self.switching or self.ctx.options.leaked else "done_overlap_open"

    def retire_lines(self) -> list[str]:
        if self.outcome() == "done":
            return []
        return [f"in {REFRESH_DAYS} days: `rotate finish JWT` stops accepting the old public key"]

    def retire(self) -> None:
        if self.outcome() == "done_overlap_open":
            after = self.ctx.options.today + dt.timedelta(days=REFRESH_DAYS)
            self.ctx.store.put(self.name, {"pending": "finish", "after": after.isoformat()})

    def finish_rounds(self) -> list[Round]:
        rnd = Round("the old public key is no longer accepted")
        for service in (API, COLLAB):
            rnd.writes[(service, "JWT_EXTRA_PUBLIC_KEYS")] = None
        rnd.waves[COLLAB] = WAVE_VERIFIER
        rnd.checks.append(
            self._jwt_check("the api signs RS256 and verifies its own token", alg="RS256", hs=False)
        )
        return [rnd]


class Vapid(Rotation):
    tier = "A"

    def prepare_lines(self) -> list[str]:
        return [
            "generate a P-256 pair",
            "EVERY PUSH SUBSCRIPTION BREAKS: browsers must allow notifications again",
        ]

    def prepare(self) -> None:
        private, public = keys.vapid_pair()
        self.new = {
            "WEBPUSH_VAPID_PRIVATE_KEY": private,
            "WEBPUSH_VAPID_PUBLIC_KEY": public,
            "VITE_VAPID_PUBLIC_KEY": public,
        }

    def rounds(self) -> list[Round]:
        names = ("WEBPUSH_VAPID_PRIVATE_KEY", "WEBPUSH_VAPID_PUBLIC_KEY", "VITE_VAPID_PUBLIC_KEY")
        rnd = self.spread({n: self.value(n) for n in names})
        self.require_holders(rnd, "WEBPUSH_VAPID_PRIVATE_KEY")
        rnd.title = "new VAPID pair on the api, the crons and the web app"
        rnd.build |= {s for s, n in rnd.writes if n.startswith("VITE_")}  # compiled in: needs a build
        self.add_loaded_check(rnd, "WEBPUSH_VAPID_PRIVATE_KEY", self.value("WEBPUSH_VAPID_PRIVATE_KEY"))
        return [rnd]


class OpenSearchTls(Rotation):
    tier = "A"
    FILES = {
        "OPENSEARCH_TLS_CA": "ca.b64",
        "OPENSEARCH_TLS_CERT": "node.b64",
        "OPENSEARCH_TLS_KEY": "node-key.b64",
    }

    def prepare_lines(self) -> list[str]:
        return ["make a new CA and node pair (docker/opensearch/make-certs.sh), read it, delete the files"]

    def prepare(self) -> None:
        script = REPO / "docker/opensearch/make-certs.sh"
        parent = tempfile.mkdtemp(prefix="rotate-")
        out = Path(parent) / "certs"
        try:
            run_bytes(["bash", str(script), str(out)])
            for name, file in self.FILES.items():
                kind = Secret if name.endswith("_KEY") else Plain
                self.new[name] = kind((out / file).read_text().strip())
        finally:
            shutil.rmtree(parent, ignore_errors=True)
        self.new["OPENSEARCH_CA_CERT"] = self.new["OPENSEARCH_TLS_CA"]

    def rounds(self) -> list[Round]:
        names = [*self.FILES, "OPENSEARCH_CA_CERT"]
        rnd = self.require_holders(
            self.spread({n: self.value(n) for n in names}), "OPENSEARCH_TLS_KEY"
        )
        rnd.title = "new OpenSearch CA and certificate (search is down until the clients deploy)"
        rnd.waves["opensearch"] = WAVE_STORE
        self.add_search_check(rnd)
        return [rnd]


# ------------------------------------------------------------------ tier B and C: a vendor's key


class VendorKey(Rotation):
    """A key some vendor issues: get a new one, prove it works, set it, revoke the old one."""

    created = ""  # the vendor's id of what this run made

    def trace(self) -> dict:
        return {"new_id": self.created} if self.created else {}

    def info(self) -> dict[str, str]:
        wanted = set(self.entry.get("verify_with", []))
        return self.ctx.plain(API, wanted) if wanted else {}

    def test(self, value: Secret) -> None:
        check = self.entry.get("verify")
        if not check:
            return
        kwargs = {}
        if check == "vertex" and self.ctx.environment != "production":
            kwargs = {"attempts": 2, "pause": 0}
        problem = verify.CHECKS[check](self.ctx.http, value, self.info(), **kwargs)
        if problem:
            raise RotateError(f"the new {self.name} does not work: {problem}")
        self.ctx.say(f"  The new {self.name} works (one real call).")

    def old_value(self) -> Secret | None:
        return self.live_value(self.name)

    def rounds(self) -> list[Round]:
        value = self.value(self.name)
        rnd = self.require_holders(self.spread({self.name: value}), self.name)
        rnd.title = f"new {self.name}"
        self.add_loaded_check(rnd, self.name, value)
        return [rnd]

    def _pick(self, what: str, rows: list[tuple[str, str]]) -> str:
        """Let the operator name which listed item is the OLD one. Ids and names are not secrets."""
        for number, (_, label) in enumerate(rows, 1):
            self.ctx.say(f"    {number}. {label}")
        answer = self.ctx.ask(f"  Which {what} is the OLD one to delete? number, or Enter for none: ")
        if not answer.strip():
            return ""
        if not answer.strip().isdigit() or not 1 <= int(answer) <= len(rows):
            raise RotateError("that is not one of the numbers: nothing was deleted")
        return rows[int(answer) - 1][0]


class GcpServiceAccountKey(VendorKey):
    tier = "B"
    IAM = "https://iam.googleapis.com/v1"
    new_path = ""

    def trace(self) -> dict:
        return {"old_key_id": self.old_id, "new_key_id": self.new_path.rsplit("/", 1)[-1]}

    def prepare_lines(self) -> list[str]:
        return [
            "create a second key on the same service account (your gcloud login)",
            "sign in with it and count tokens on Vertex (free), before it is set",
        ]

    def _iam(self, method: str, path: str, body: dict | None = None) -> dict:
        token = Secret(run(["gcloud", "auth", "print-access-token"]).strip())
        status, answer = self.ctx.http.call(
            method, f"{self.IAM}/{path}", bearer=token, json_body=body
        )
        if not 200 <= status < 300:
            raise RotateError(f"Google IAM {method}: HTTP {status}: {error_text(answer)}")
        return answer if isinstance(answer, dict) else {}

    def prepare(self) -> None:
        old = self.old_value()
        if old is None:
            raise RotateError("GEMINI_SA_BASE64 is not readable, so the service account is unknown")
        try:
            account = json.loads(base64.b64decode(old.reveal()))
            project, email = account["project_id"], account["client_email"]
            self.old_id = account["private_key_id"]
            Secret(account["private_key"])
        except (ValueError, KeyError):
            raise RotateError("GEMINI_SA_BASE64 is not a service-account JSON") from None
        self.account = f"projects/{project}/serviceAccounts/{email}"
        made = self._iam("POST", f"{self.account}/keys", {})
        self.new_path = made["name"]  # first: an unused key must be deletable whatever comes next
        self.new[self.name] = Secret(made["privateKeyData"])
        self.test(self.new[self.name])

    def undo_prepare(self) -> None:
        if self.new_path:
            self._iam("DELETE", self.new_path)
            self.ctx.say("  Deleted the unused new key.")

    def retire_lines(self) -> list[str]:
        return [
            "disable the old key, check the api, then delete it",
            "list any other key left on the service account",
        ]

    def retire(self) -> None:
        old = f"{self.account}/keys/{self.old_id}"
        self._iam("POST", f"{old}:disable", {})
        self.ctx.say(f"  Disabled the old key {self.old_id[:8]}…")
        try:
            self.ctx.health([API])
            self.ctx.confirm(
                "  The old key is disabled. Ask Genos one question in the app; did it answer?",
                always=True,
            )
        except (Exception, KeyboardInterrupt):  # Ctrl-C too: never leave it disabled
            self._iam("POST", f"{old}:enable", {})
            self.ctx.say("  Enabled the old key again.")
            raise
        self._iam("DELETE", old)
        self.ctx.say("  Deleted the old key.")
        listed = self._iam("GET", f"{self.account}/keys?keyTypes=USER_MANAGED")
        for key in listed.get("keys", []):
            if key["name"] != self.new_path:
                self.ctx.say(
                    f"  Another key exists: {key['name'].rsplit('/', 1)[-1]} "
                    f"(made {key.get('validAfterTime', '?')}). Nothing uses it: delete it (MIP-733)."
                )


class OpenAiKey(VendorKey):
    tier = "B"
    BASE = "https://api.openai.com/v1/organization/projects"

    def prepare_lines(self) -> list[str]:
        return [
            "ask for an OpenAI admin key (hidden; Enter falls back to pasting a new key)",
            "create a project service account, whose key is the new value; list models with it",
        ]

    def prepare(self) -> None:
        self.admin = self.ctx.ask_secret("  OpenAI admin key (Enter = paste a new key by hand): ")
        if not self.admin:
            Guided.prompt(self)
            return
        self.project = self.ctx.ask("  OpenAI project id (proj_…): ").strip()
        made = self._call(
            "POST", f"{self.project}/service_accounts", {"name": f"genos-prod-{self.ctx.options.today:%Y%m%d}"}
        )
        self.created = made["id"]
        self.new[self.name] = Secret(made["api_key"]["value"])
        self.test(self.new[self.name])

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        status, answer = self.ctx.http.call(
            method, f"{self.BASE}/{path}", bearer=self.admin, json_body=body
        )
        if not 200 <= status < 300:
            raise RotateError(f"OpenAI {method}: HTTP {status}: {error_text(answer)}")
        return answer if isinstance(answer, dict) else {}

    def undo_prepare(self) -> None:
        if self.created:
            self._call("DELETE", f"{self.project}/service_accounts/{self.created}")
            self.ctx.say("  Deleted the unused new service account.")

    def retire_lines(self) -> list[str]:
        return ["delete the old key (matched by its masked form)"]

    def retire(self) -> None:
        if not self.created:
            Guided.revoke_reminder(self)
            return
        old = self.retired_value
        matches = []
        for key in self._call("GET", f"{self.project}/api_keys?limit=100").get("data", []):
            head, _, tail = str(key.get("redacted_value", "")).partition("*")
            tail = tail.strip("*")
            if len(tail) >= 3 and old and old.reveal().startswith(head.rstrip("*.")) and old.reveal().endswith(tail):
                matches.append(key)
        if len(matches) != 1:
            raise RotateError(
                "could not tell which listed key is the old one: delete it at "
                "https://platform.openai.com/api-keys"
            )
        owner = matches[0].get("owner") or {}
        account = (owner.get("service_account") or {}).get("id")
        self.ctx.confirm(f"  Delete the old key '{matches[0].get('name', '?')}'?", always=True)
        if account:  # a service account's key goes with its account
            self._call("DELETE", f"{self.project}/service_accounts/{account}")
        else:
            self._call("DELETE", f"{self.project}/api_keys/{matches[0]['id']}")
        self.ctx.say("  Deleted the old key.")

    def rounds(self) -> list[Round]:
        self.retired_value = self.old_value() if self.ctx.apply else None
        return super().rounds()


class ResendBase(VendorKey):
    tier = "B"
    BASE = "https://api.resend.com"

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        status, answer = self.ctx.http.call(
            method, f"{self.BASE}/{path}", bearer=self.admin, json_body=body
        )
        if not 200 <= status < 300:
            raise RotateError(f"Resend {method}: HTTP {status}: {error_text(answer)}")
        return answer if isinstance(answer, dict) else {}

    def _login(self) -> bool:
        cached = self.ctx.config.setdefault("_resend_admin", None)
        self.admin = cached or self.ctx.ask_secret(
            "  A Resend key with full access (Enter = do it by hand in the dashboard): "
        )
        self.ctx.config["_resend_admin"] = self.admin or None
        return bool(self.admin)


class ResendKey(ResendBase):
    def prepare_lines(self) -> list[str]:
        return [
            "ask for a full-access Resend key (hidden; Enter falls back to pasting a new key)",
            "create a sending-only key, which becomes the new value; check it",
        ]

    def prepare(self) -> None:
        if not self._login():
            Guided.prompt(self)
            return
        made = self._call(
            "POST",
            "api-keys",
            {"name": f"genos-prod-{self.ctx.options.today:%Y%m%d}", "permission": "sending_access"},
        )
        self.created = made["id"]
        self.new[self.name] = Secret(made["token"])
        self.test(self.new[self.name])

    def undo_prepare(self) -> None:
        if self.created:
            self._call("DELETE", f"api-keys/{self.created}")
            self.ctx.say("  Deleted the unused new key.")

    def retire_lines(self) -> list[str]:
        return ["list the keys; you say which one is old; delete it"]

    def retire(self) -> None:
        if not self.created:
            Guided.revoke_reminder(self)
            return
        rows = [
            (k["id"], f"{k.get('name', '?')} (made {k.get('created_at', '?')}, last used {k.get('last_used_at') or 'never'})")
            for k in self._call("GET", "api-keys?limit=100").get("data", [])
            if k["id"] != self.created
        ]
        picked = self._pick("key", rows) if rows else ""
        if not picked:
            raise RotateError("no old key was deleted: delete it at https://resend.com/api-keys")
        self._call("DELETE", f"api-keys/{picked}")
        self.ctx.say("  Deleted the old key. Delete the full-access key too if you made it for this.")


class ResendWebhookSecret(ResendBase):
    """A second webhook to the same address, then delete the first: no event is lost.

    While both exist, the one whose secret is not set fails and Resend retries it.
    """

    def prepare_lines(self) -> list[str]:
        return [
            "ask for a full-access Resend key (hidden; Enter falls back to pasting the new secret)",
            "create a second webhook with the same address and events; its secret is the new value",
        ]

    def prepare(self) -> None:
        if not self._login():
            Guided.prompt(self)
            return
        hooks = [
            h
            for h in self._call("GET", "webhooks?limit=100").get("data", [])
            if "/anymail/resend/" in str(h.get("endpoint", ""))
        ]
        if len(hooks) != 1:
            raise RotateError(f"expected one Resend webhook for the api, found {len(hooks)}")
        self.old_hook = hooks[0]
        made = self._call(
            "POST",
            "webhooks",
            {"endpoint": hooks[0]["endpoint"], "events": hooks[0]["events"]},
        )
        self.created = made["id"]
        self.new[self.name] = Secret(made["signing_secret"])

    def undo_prepare(self) -> None:
        if self.created:
            self._call("DELETE", f"webhooks/{self.created}")
            self.ctx.say("  Deleted the unused new webhook.")

    def retire_lines(self) -> list[str]:
        return ["delete the old webhook"]

    def retire(self) -> None:
        if not self.created:
            Guided.revoke_reminder(self)
            return
        self.ctx.confirm("  Delete the old webhook?", always=True)
        self._call("DELETE", f"webhooks/{self.old_hook['id']}")
        self.ctx.say("  Deleted the old webhook.")


class GithubAppWebhookSecret(VendorKey):
    """Our own random value, told to GitHub with the App's own key (PATCH /app/hook/config)."""

    tier = "B"
    URL = "https://api.github.com/app/hook/config"

    def prepare_lines(self) -> list[str]:
        return ["generate a new random value; check the App key can change the App's webhook"]

    def _call(self, method: str, body: dict | None = None) -> None:
        app_id = self.ctx.plain(API, {"GITHUB_APP_ID"}).get("GITHUB_APP_ID", "")
        private = self.ctx.rendered(API, "GITHUB_APP_PRIVATE_KEY")
        if not app_id or private is None:
            raise RotateError("GITHUB_APP_ID or GITHUB_APP_PRIVATE_KEY is not readable")
        status, answer = self.ctx.http.call(
            method, self.URL, bearer=keys.github_app_jwt(app_id, private), json_body=body
        )
        if not 200 <= status < 300:
            raise RotateError(f"GitHub App webhook {method}: HTTP {status}: {error_text(answer)}")

    def prepare(self) -> None:
        self._call("GET")
        self.old_secret = self.old_value()
        self.new[self.name] = keys.random_token()

    def rounds(self) -> list[Round]:
        rnd = super().rounds()[0]
        rnd.hooks.append(
            Hook(
                "give GitHub the new webhook secret",
                lambda: self._call("PATCH", {"secret": self.value(self.name)}),
                lambda: self._call("PATCH", {"secret": self.old_secret}) if self.old_secret else None,
            )
        )
        return [rnd]

    def retire_lines(self) -> list[str]:
        return [
            "GitHub App settings > Advanced: redeliver any delivery that failed during the deploy"
        ]

    def retire(self) -> None:
        self.ctx.say(f"  {self.retire_lines()[0]}")


class Guided(VendorKey):
    """Dashboard only: say where, wait for the new value (hidden), check it, set it, remind."""

    tier = "C"

    def prepare_lines(self) -> list[str]:
        lines = [f"you open {self.entry['url']}", *self.entry.get("steps", [])]
        lines.append("you paste the new value (hidden)" if not self.entry.get("file") else "you give the file's path")
        return lines

    def prompt(self) -> None:
        """Also used by the tier B classes when there is no admin key."""
        ctx = self.ctx
        ctx.say(f"  {self.name}: open {self.entry['url']}")
        for number, step in enumerate(self.entry.get("steps", []), 1):
            ctx.say(f"    {number}. {step}")
        for left in range(4, -1, -1):  # a typo must not throw away the other keys of this run
            try:
                value = Guided._read(self)
                Guided._accept(self, value)
                break
            except RotateError as exc:
                if not left or str(exc) == NOTHING:
                    raise
                ctx.say(f"  {exc}. Try again (Enter alone stops).")
        self.new[self.name] = value

    def _accept(self, value: Secret) -> None:
        pattern = self.entry.get("format")
        if pattern and not re.search(pattern, value.reveal()):
            raise RotateError(f"that does not look like a {self.name} (expected {self.entry['format_hint']})")
        old = VendorKey.old_value(self)
        if old is not None and old.reveal().strip() == value.reveal().strip():
            raise RotateError("that is the value already in use, not a new one")
        if self.entry.get("modes"):  # a test-mode key is valid, and would stop every payment
            mode = re.search(self.entry["modes"], value.reveal())
            now = re.search(self.entry["modes"], old.reveal()) if old else None
            want = now.group(1) if now else ("live" if self.ctx.environment == "production" else None)
            if want and (mode is None or mode.group(1) != want):
                raise RotateError(f"that is not a {want}-mode key, and the one in use is")
        self.test(value)

    def _read(self) -> Secret:
        ctx = self.ctx
        if not self.entry.get("file"):
            value = ctx.ask_secret(f"  Paste the new {self.name} (hidden): ")
            value = Secret(value.reveal().strip())
            if not value:
                raise RotateError(NOTHING)
            return value
        given = ctx.ask(f"  Path of the downloaded {self.name} file: ").strip()
        if not given:
            raise RotateError(NOTHING)
        path = Path(os.path.expanduser(given))
        try:
            value = Secret(path.read_text().strip())
        except OSError:
            raise RotateError(f"cannot read {path}") from None
        self.downloaded = path
        return value

    def prepare(self) -> None:
        self.prompt()

    def rounds(self) -> list[Round]:
        # A value no Railway service holds is set in retire(), after every round succeeded, so a
        # round that fails never leaves GitHub with a token the run reports as undone.
        return super().rounds() if any(self.entry["services"].values()) else []

    def _set_actions_secrets(self) -> None:
        for spec in self.entry.get("github_secrets", []):
            run(
                gh_secret_set(spec),
                stdin=self.value(self.name).reveal(),
            )
            self.ctx.say(f"  Set the Actions secret {spec['name']} in {gh_place(spec)}.")

    def _set_worker_secrets(self) -> None:
        """Cloudflare Worker secrets, through the operator's wrangler login. The value is on stdin."""
        for spec in self.entry.get("worker_secrets", []):
            try:
                run(
                    ["npx", "--yes", WRANGLER, "secret", "put", spec["name"]],
                    stdin=self.value(self.name).reveal(),
                    cwd=REPO / spec["dir"],
                    timeout=300,
                )
            except (Exception, KeyboardInterrupt) as exc:
                detail = str(exc) if isinstance(exc, RotateError) else type(exc).__name__
                # A timeout or Ctrl-C can come after the upload, so no failure proves it is unset.
                raise Unconfirmed(f"the Worker secret {spec['name']} may not be set: {detail}") from None
            self.ctx.say(f"  Set the Worker secret {spec['name']} ({spec['dir']}).")

    def retire_lines(self) -> list[str]:
        return [
            *(
                f"set the Worker secret {w['name']} (npx {WRANGLER} secret put, in {w['dir']}; value on stdin)"
                for w in self.entry.get("worker_secrets", [])
            ),
            *(f"set the Actions secret {g['name']} in {gh_place(g)}" for g in self.entry.get("github_secrets", [])),
            f"you revoke the old one: {self.entry.get('revoke', self.entry['url'])}",
        ]

    def revoke_reminder(self) -> None:
        ctx = self.ctx
        ctx.say(f"  Now revoke the OLD {self.name}: {self.entry.get('revoke', self.entry['url'])}")
        ctx.confirm("  Revoked, or set to expire?", always=True)

    def retire(self) -> None:
        self._set_worker_secrets()
        self._set_actions_secrets()
        self.revoke_reminder()
        path = getattr(self, "downloaded", None)
        if path is not None:
            self.ctx.confirm(f"  Delete the downloaded file {path}?", always=True)
            path.unlink(missing_ok=True)


class Manual(Rotation):
    """No value passes through this tool: it shows the steps, waits, and records the date."""

    tier = "C"
    whole = True  # done once its steps are confirmed

    def prepare_lines(self) -> list[str]:
        return [*self.entry["steps"], "you confirm each step; the tool only records the date"]

    def prepare(self) -> None:
        for number, step in enumerate(self.entry["steps"], 1):
            self.ctx.say(f"    {number}. {step}")
            self.ctx.confirm("       Done?", always=True)


CLASSES: dict[str, type[Rotation]] = {
    "random": RandomSecret,
    "django_secret": DjangoSecretKey,
    "keyring": Keyring,
    "jwt": SessionTokens,
    "vapid": Vapid,
    "opensearch_tls": OpenSearchTls,
    "gcp_sa": GcpServiceAccountKey,
    "openai": OpenAiKey,
    "resend_key": ResendKey,
    "resend_webhook": ResendWebhookSecret,
    "github_app_hook": GithubAppWebhookSecret,
    "guided": Guided,
    "manual": Manual,
}
