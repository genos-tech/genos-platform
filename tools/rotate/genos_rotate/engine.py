"""Run rotations as rounds, with a rollback for each round.

A rotation is: prepare (get the new value), one or more ROUNDS, retire (revoke
the old value). A round writes variables, deploys the services that hold them,
waits, runs health checks and the rotation's own check. Every round leaves a
state production can stay in, so a failed round is undone by itself: its
variables go back to what they were and the same services deploy again.
Rounds of several rotations in one run are merged, so ten secrets need one
deploy of backend-django, not ten.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from .errors import Aborted, RotateError
from .http import Http
from .railway import SHARED, Held, Railway, is_reference
from .secretstr import Secret, scrub
from .store import Store

# Who deploys first inside a round. The default is the web tier; crons come last.
WAVE_STORE, WAVE_VERIFIER, WAVE_WEB, WAVE_CRON = 0, 1, 2, 3
SKIPPED = "(skipped)"  # a check that could not be made: not a failure, not a pass


@dataclass
class Hook:
    """A step outside Railway variables inside a round, with its undo."""

    title: str
    run: Callable[[], None]
    undo: Callable[[], None] | None = None


@dataclass
class Round:
    title: str
    # (service, variable) -> new value; None deletes the variable.
    writes: dict[tuple[str, str], Secret | None] = field(default_factory=dict)
    # Services that only follow a reference: not written, but deployed.
    follow: set[str] = field(default_factory=set)
    waves: dict[str, int] = field(default_factory=dict)
    build: set[str] = field(default_factory=set)
    before: list[Hook] = field(default_factory=list)
    hooks: list[Hook] = field(default_factory=list)
    checks: list[tuple[str, Callable[[], str | None]]] = field(default_factory=list)

    def merge(self, other: "Round") -> None:
        for key, value in other.writes.items():
            if key in self.writes and self.writes[key] != value:
                raise RotateError(f"two rotations write {key[1]} on {key[0]}: run them separately")
            self.writes[key] = value
        self.title = f"{self.title}; {other.title}"
        self.follow |= other.follow
        for service, wave in other.waves.items():
            self.waves[service] = min(wave, self.waves.get(service, wave))
        self.build |= other.build
        for mine, theirs in (
            (self.before, other.before),
            (self.hooks, other.hooks),
            (self.checks, other.checks),
        ):
            seen = {h.title if isinstance(h, Hook) else h[0] for h in mine}
            mine += [h for h in theirs if (h.title if isinstance(h, Hook) else h[0]) not in seen]

    def services(self) -> list[str]:
        return sorted(({s for s, _ in self.writes} | self.follow) - {SHARED})


class Context:
    """What a rotation may use: Railway, HTTP, the operator's terminal, the local record."""

    def __init__(
        self,
        *,
        environment: str,
        apply: bool,
        out: Callable[[str], None],
        ask: Callable[[str], str],
        ask_secret: Callable[[str], Secret],
        railway: Railway | None,
        http: Http,
        store: Store,
        config: dict,
        options,
    ) -> None:
        self.environment, self.apply = environment, apply
        self._out, self.ask, self._ask_secret = out, ask, ask_secret
        self.railway, self.http, self.store = railway, http, store
        self.config, self.options = config, options
        self._held: list[Held] | None = None
        self._old: dict[tuple[str, str], Secret | None] = {}

    def say(self, text: str = "") -> None:
        self._out(scrub(text))

    def confirm(self, question: str, *, always: bool = False) -> None:
        """Ask before going on. `--yes` answers for a test environment, never for production."""
        if self.options.yes and self.environment != "production":
            return
        if not always and not self.options.step:
            return
        if self.ask(f"{question} [y/N] ").strip().lower() not in ("y", "yes"):
            raise Aborted("stopped by the operator")

    def ask_secret(self, prompt: str) -> Secret:
        return self._ask_secret(prompt)

    # ---- what is live
    def held(self) -> list[Held]:
        if self._held is None:
            self._held = self.railway.held() if self.railway else []
        return self._held

    def holders(self, variables: set[str]) -> list[Held]:
        return sorted(
            (h for h in self.held() if h.name in variables), key=lambda h: (h.service, h.name)
        )

    def is_held(self, service: str, name: str) -> bool:
        return any(h.service == service and h.name == name for h in self.held())

    def old(self, service: str, name: str) -> Secret | None:
        """The value now on Railway, as written there (a reference stays a reference)."""
        key = (service, name)
        if key not in self._old:
            self._old[key] = self.railway.values(service, {name}, unrendered=True).get(name)
        return self._old[key]

    def rendered(self, service: str, name: str) -> Secret | None:
        return self.railway.values(service, {name}, unrendered=False).get(name)

    def plain(self, service: str, names: set[str]) -> dict[str, str]:
        """Settings that are not secrets (a model name, a project id)."""
        if not self.railway or service not in self.railway.service_ids:
            return {}
        found = self.railway.values(service, names, unrendered=False, plain=True)
        return {k: v.reveal() for k, v in found.items()}

    def forget_held(self) -> None:
        self._held = None

    def forget_old(self) -> None:
        self._old.clear()

    def wave(self, service: str) -> int:
        return WAVE_CRON if self.railway and service in self.railway.crons else WAVE_WEB

    # ---- checks
    def probe(self, url: str, attempts: int) -> tuple[int | None, str]:
        """(HTTP status, "") when the server answered, (None, why) when no attempt got an answer."""
        answered, why = None, "no answer"
        for attempt in range(attempts):
            if attempt:
                time.sleep(self.config.get("health_pause", 5))
            try:
                status, _ = self.http.call("GET", url)
            except RotateError as exc:
                why = str(exc)
                continue
            if status == 200:
                return status, ""
            answered = status
        return answered, "" if answered else why

    def health(self, services: list[str]) -> None:
        urls = self.config.get("health", {})
        attempts, unchecked = self.config.get("health_attempts", 12), ""
        for service in services:
            if service not in urls:
                continue
            status, why = self.probe(urls[service], attempts)
            if status is None:
                # Ask the others too, briefly: one of them may answer that it is unhealthy.
                unchecked = unchecked or f"could not check the health of {service}: {why}"
                attempts = min(attempts, 3)
                continue
            if status != 200:
                raise RotateError(f"health check failed: {service} is unhealthy: HTTP {status}")
            self.say(f"    healthy {service}")
        if unchecked:
            raise HealthUnchecked(unchecked)


class Engine:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx

    # ---- dry run
    def show_round(self, number: int, total: int, rnd: Round) -> None:
        say = self.ctx.say
        say(f"  Round {number} of {total}: {rnd.title}")
        for hook in rnd.before:
            say(f"    first: {hook.title}")
        by_var: dict[tuple[str, str], list[str]] = {}
        for (service, name), value in sorted(rnd.writes.items()):
            by_var.setdefault((name, "delete" if value is None else "set"), []).append(service)
        for (name, verb), services in by_var.items():
            say(f"    {verb} {name} on {_list(services)}")
        for wave in self._waves(rnd):
            say(f"    deploy {_list(wave)}")
        for hook in rnd.hooks:
            say(f"    then: {hook.title}")
        checks = [s for s in rnd.services() if s in self.ctx.config.get("health", {})]
        if checks:
            say(f"    health: {_list(checks)}")
        for title, _ in rnd.checks:
            say(f"    check: {title}")

    def _waves(self, rnd: Round) -> list[list[str]]:
        waves: dict[int, list[str]] = {}
        for service in rnd.services():
            waves.setdefault(rnd.waves.get(service, self.ctx.wave(service)), []).append(service)
        return [waves[w] for w in sorted(waves)]

    # ---- apply
    def run_round(self, rnd: Round) -> None:
        ctx = self.ctx
        missing = sorted({s for s, _ in rnd.writes} - set(ctx.railway.service_ids))
        if missing:
            raise RotateError(f"no such service in {ctx.environment}: {', '.join(missing)}")
        for hook in rnd.before:
            ctx.say(f"    {hook.title}")
            hook.run()
        ctx.forget_old()
        # Everything needed to undo, read before anything is written.
        sealed = {(h.service, h.name) for h in ctx.held() if h.sealed}
        previous = {key: ctx.old(*key) for key in rnd.writes}
        blind = sorted(k for k in rnd.writes if k in sealed)
        if blind:
            ctx.say("    Sealed, so the old value cannot be read and this round has no rollback:")
            for service, name in blind:
                ctx.say(f"      {name} on {service}")
            ctx.confirm("    Go on without a rollback?", always=True)
        ran: list[Hook] = []
        try:
            self._write(rnd.writes)
            self._deploy(rnd)
            for hook in rnd.hooks:
                ctx.say(f"    {hook.title}")
                ran.append(hook)
                hook.run()
            ctx.health(rnd.services())
            for title, check in rnd.checks:
                problem = check()
                if problem == SKIPPED:
                    ctx.say(f"    NOT CHECKED: {title}")
                    continue
                if problem:
                    raise RotateError(f"check failed: {title}: {problem}")
                ctx.say(f"    ok: {title}")
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - undo first, whatever it was
            self._rollback(rnd, previous, blind, ran, exc)
            raise

    def _write(self, writes: dict[tuple[str, str], Secret | None]) -> None:
        grouped: dict[str, dict[str, Secret]] = {}
        for (service, name), value in writes.items():
            if value is not None:
                grouped.setdefault(service, {})[name] = value
        for service in sorted(grouped):
            self.ctx.railway.set(service, grouped[service])
        for (service, name), value in writes.items():
            if value is None and (
                self.ctx.old(service, name) is not None or self.ctx.is_held(service, name)
            ):
                self.ctx.railway.unset(service, name)

    def _unset_if_there(self, service: str, name: str) -> None:
        if self.ctx.railway.values(service, {name}, unrendered=True):
            self.ctx.railway.unset(service, name)

    def _deploy(self, rnd: Round) -> None:
        for wave in self._waves(rnd):
            self.ctx.railway.deploy(wave, build=rnd.build, say=self.ctx.say)

    def _rollback(self, rnd, previous, blind, ran, cause) -> None:
        ctx = self.ctx
        ctx.say("")
        ctx.say(f"  FAILED: {describe(cause)}")
        ctx.say("  Rolling this round back.")
        problems: list[str] = []

        def attempt(step: Callable[[], None]) -> None:
            """One failing step must not stop the others: every service that can go back, does."""
            try:
                step()
            except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
                problems.append(describe(exc))
                ctx.say(f"    undo problem: {describe(exc)}")

        ctx.railway.patient = True
        grouped: dict[str, dict[str, Secret]] = {}
        for (service, name), value in previous.items():
            if (service, name) not in blind and value is not None:
                grouped.setdefault(service, {})[name] = value
        for service in sorted(grouped):
            attempt(lambda service=service: ctx.railway.set(service, grouped[service]))
        for (service, name), value in previous.items():
            if (service, name) not in blind and value is None:
                attempt(lambda service=service, name=name: self._unset_if_there(service, name))
        for wave in self._waves(rnd):
            attempt(lambda wave=wave: ctx.railway.deploy(wave, build=rnd.build, say=ctx.say))
        for hook in reversed(ran):
            if hook.undo:
                ctx.say(f"    undo: {hook.title}")
                attempt(hook.undo)
        unchecked = ""

        def health() -> None:
            nonlocal unchecked
            try:
                ctx.health(rnd.services())
            except HealthUnchecked as exc:  # not the same as an undo that failed
                unchecked = str(exc)
                ctx.say(f"    {unchecked}")

        attempt(health)
        ctx.railway.patient = False
        if problems:
            problems += [unchecked] if unchecked else []
            ctx.say(f"  ROLLBACK NOT COMPLETE: {'; '.join(problems)}")
            ctx.say(f"  Look at: {_list(rnd.services())}. The runbook's 'When it goes wrong' is next.")
            raise RollbackFailed(describe(cause)) from None
        if blind:
            raise RollbackFailed(f"{describe(cause)} (sealed variables keep the new value)") from None
        if unchecked:
            urls = ctx.config.get("health", {})
            look = ", ".join(urls[s] for s in rnd.services() if s in urls)
            ctx.say("  Rolled back, but NOT CHECKED: the variables of this round are what they were and")
            ctx.say(f"  the services deployed again. Open {look} to see that the server answers.")
            raise RollbackUnchecked(describe(cause)) from None
        ctx.say("  Rolled back: the variables of this round are what they were.")


def describe(exc: BaseException) -> str:
    """Our own errors are written to be read; another one's text may quote a value: its type only."""
    return str(exc) if isinstance(exc, RotateError) else type(exc).__name__


class RollbackFailed(RotateError):
    """The round failed and so did its undo: keep both the old and the new key alive."""


class RollbackUnchecked(RollbackFailed):
    """The undo was made, but this machine could not ask the server: keep both keys too."""


class HealthUnchecked(RotateError):
    """No answer at all, so it is not known whether the server is healthy."""


def _list(services: list[str], limit: int = 6) -> str:
    if len(services) <= limit:
        return ", ".join(services)
    return ", ".join(services[:limit]) + f" and {len(services) - limit} more ({len(services)})"


def merge_rounds(groups: list[list[Round]]) -> list[Round]:
    merged: list[Round] = []
    for rounds in groups:
        for i, rnd in enumerate(rounds):
            if i < len(merged):
                merged[i].merge(rnd)
            else:
                merged.append(rnd)
    return merged


__all__ = [
    "Context", "Engine", "Hook", "Held", "Round", "RollbackFailed", "RollbackUnchecked",
    "HealthUnchecked", "merge_rounds", "is_reference",
    "WAVE_CRON", "WAVE_STORE", "WAVE_VERIFIER", "WAVE_WEB",
]  # fmt: skip
