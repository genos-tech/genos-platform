"""`rotate plan | due | check | run | finish`. Dry run unless --apply."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import getpass
import json
import os
import re
import signal
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import inventory
from .engine import (
    Context,
    Engine,
    RollbackFailed,
    RollbackUnchecked,
    Round,
    describe,
    merge_rounds,
)
from .errors import Aborted, RotateError, Unconfirmed
from .http import Http
from .railway import Railway
from .rotations import API, CLASSES, Rotation
from .secretstr import Secret, scrub
from .store import Store, default_dir

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
# The same rule as tools/railway-env-allowlist/check.mjs.
SECRET_NAME = re.compile(
    r"(SECRET|PASSWORD|TOKEN|PRIVATE_KEY|API_KEY|ENCRYPTION_KEYS|BLIND_INDEX_KEYS|_SA_BASE64|SIGNING)"
)


# Railway's own database services hold their own PG*/REDIS* variables: not ours to list.
RAILWAY_OWN = {"Postgres", "Redis"}
# Variables that must hold a keyring (32 url-safe base64 bytes each, comma-separated) or a reference.
KEYRINGS = ("FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS")


def keyring_problem(value: str) -> str | None:
    """Why `value` is not a keyring, or None. A reference (`${{svc.VAR}}`) is fine. Never echoes it."""
    if "${{" in value:
        return None
    parts = [p.strip() for p in value.split(",") if p.strip()]
    if not parts:
        return "is empty"
    for part in parts:
        try:
            raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
        except ValueError:
            return "is not a key or a reference (not base64)"
        if len(raw) != 32:
            return "is not a key or a reference (a key is 32 bytes)"
    return None


def key_problems(railway: Railway, held_all: list) -> list[str]:
    """A key variable that holds placeholder text instead of a key or a reference (MIP-2701).

    Reads only the variables named in KEYRINGS, only as far as the shape: a value is never printed.
    """
    problems = []
    for service in sorted({h.service for h in held_all if h.name in KEYRINGS and h.service in railway.service_ids}):
        names = {h.name for h in held_all if h.service == service and h.name in KEYRINGS}
        for name, value in railway.values(service, names, unrendered=True).items():
            why = keyring_problem(value.reveal())
            if why:
                problems.append(f"{name} on {service} {why}: set a valid key or a reference to backend-django")
    return problems


def catalogue() -> dict:
    return json.loads((HERE / "catalogue.json").read_text(encoding="utf-8"))


def find(entries: list[dict], name: str) -> dict:
    wanted = name.upper().replace("-", "_")
    for entry in entries:
        if wanted == entry["name"] or wanted in entry.get("covers", []) or wanted in entry.get("also", []):
            return entry
    near = [e["name"] for e in entries if wanted.split("_")[0] in e["name"]]
    raise RotateError(f"no secret named {name}" + (f" (near: {', '.join(near)})" if near else ""))


def inventory_path(given: str | None) -> Path:
    if given:
        return Path(given)
    return REPO.parent / "genos-docs/operations/SECRETS_INVENTORY.md"


def open_store(args) -> Store:
    return Store(args.state_dir, args.project or "no-project", args.environment or "production")


def last_dates(args, store: Store) -> tuple[dict[str, dt.date], str]:
    """Last rotation per name: the newer of the inventory and this machine's audit log."""
    dates, warning = dict(store.last_done()), ""
    try:
        for row in inventory.load(inventory_path(args.inventory)):
            for name in row.names:
                if row.last and row.last > dates.get(name, dt.date.min):
                    dates[name] = row.last
    except RotateError as exc:
        warning = str(exc)
    return dates, warning


def due_of(entry: dict, dates: dict[str, dt.date], default: int, today: dt.date) -> dict:
    """The entry's oldest date decides: a pair is as old as its older half."""
    names = entry.get("due_from") or entry.get("covers", [entry["name"]])
    found = [dates.get(n) for n in names]
    # A name that does not exist yet (JWT_PRIVATE_KEY before the switch) counts as never.
    last = min(found) if all(found) else None
    days = entry.get("due_days", default)
    if entry.get("absent"):
        return {"last": last, "due": None, "text": "not set anywhere"}
    if days is None:
        return {"last": last, "due": None, "text": entry.get("due_why", "only after a leak")}
    if last is None:
        return {"last": None, "due": today, "text": "DUE NOW (never recorded)"}
    due = last + dt.timedelta(days=days)
    late = (today - due).days
    text = f"DUE, {late} days late" if late >= 0 else f"in {-late} days ({due.isoformat()})"
    return {"last": last, "due": due, "text": text}


def cmd_plan(args, out) -> int:
    cat, store = catalogue(), open_store(args)
    dates, warning = last_dates(args, store)
    if not args.project:
        warning = (warning + " " if warning else "") + (
            "no --project (or GENOS_RAILWAY_PROJECT): this machine's own record is not read"
        )
    today = args.today
    rows = []
    for entry in cat["secrets"]:
        info = due_of(entry, dates, cat["default_due_days"], today)
        rows.append((entry, info, store.get(entry["name"])))
    if args.only_due:
        rows = [r for r in rows if (r[1]["due"] and r[1]["due"] <= today) or r[2]]
    if args.json:
        out(
            json.dumps(
                [
                    {
                        "name": e["name"],
                        "tier": e["tier"],
                        "covers": e.get("covers", [e["name"]]),
                        "last_rotated": i["last"].isoformat() if i["last"] else None,
                        "due": i["due"].isoformat() if i["due"] else None,
                        "status": i["text"],
                        "open_step": s or None,
                    }
                    for e, i, s in rows
                ],
                indent=2,
            )
        )
        return 0
    if warning:
        out(f"Warning: {warning}\n")
    width = max((len(r[0]["name"]) for r in rows), default=4)
    out(f"{'SECRET':<{width}}  TIER  {'LAST ROTATED':<12}  DUE")
    for entry, info, state in rows:
        last = info["last"].isoformat() if info["last"] else "unknown"
        out(f"{entry['name']:<{width}}  {entry['tier']:<4}  {last:<12}  {info['text']}")
        for line in _open_step(entry["name"], state):
            out(f"{'':<{width}}        {line}")
    if args.only_due and not rows:
        out("Nothing is due.")
    out("")
    out("A = automatic, B = vendor API (your login), C = guided. `rotate run NAME` shows the steps.")
    return 0


def _open_step(name: str, state: dict) -> list[str]:
    if not state:
        return []
    if state.get("pending") == "finish":
        return [f"OPEN: `rotate finish {name}` from {state['after']}"]
    if state.get("pending") == "revoke":
        return [f"OPEN: the old value is not revoked yet; then `rotate finish {name}`"]
    if state.get("pending") == "old_expires":
        return ["OPEN: the OLD value ends at the vendor soon and is still the live one: run it again"]
    if state.get("pending") == "in_progress":
        return [f"OPEN: a run ended without a result on {state['started']} {state.get('trace') or ''}"]
    return [f"OPEN: half-done since {state.get('started', '?')}; `rotate run {name} --apply` resumes"]


def cmd_check(args, out) -> int:
    """The inventory, the catalogue and (with --environment) the live names must agree."""
    cat = catalogue()
    covered = {n for e in cat["secrets"] for n in e.get("covers", [e["name"]])}
    also = {n for e in cat["secrets"] for n in (*e.get("also", []), *e.get("aliases", []), *e.get("services", {}))}
    listed = {n for row in inventory.load(inventory_path(args.inventory)) for n in row.names}
    ignore = set(cat["not_secrets"])
    problems = [
        f"in the inventory, not in the catalogue: {n}"
        for n in sorted(listed - covered - also - ignore)
        if SECRET_NAME.search(n) or n.endswith("_KEY")
    ]
    problems += [f"in the catalogue, not in the inventory: {n}" for n in sorted(covered - listed)]
    if args.environment:
        railway = connect(args)
        live: dict[str, set[str]] = {}
        held_all = railway.held()
        for held in held_all:
            if held.service in RAILWAY_OWN:
                continue
            if SECRET_NAME.search(held.name) and held.name not in ignore:
                live.setdefault(held.name, set()).add(held.service)
        for name in sorted(set(live) - covered - also):
            problems.append(f"on Railway, not in the catalogue: {name} ({', '.join(sorted(live[name]))})")
        for entry in cat["secrets"]:
            for name, services in entry.get("services", {}).items():
                extra = sorted(live.get(name, set()) - set(services))
                if extra:
                    problems.append(f"{name} is also on: {', '.join(extra)}")
        problems += key_problems(railway, held_all)
    for problem in problems:
        out(problem)
    agree = "inventory, catalogue and live names" if args.environment else "inventory and catalogue"
    out(f"ok: {agree} agree" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def connect(args) -> Railway:
    if not args.project:
        raise RotateError("--project (or GENOS_RAILWAY_PROJECT): the Railway project id")
    railway = Railway(args.project, args.environment, poll=args.poll)
    railway.connect()
    return railway


def _local(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "http" and parts.hostname == "127.0.0.1" and not parts.username


def settings(args, cat: dict) -> dict:
    config = dict(cat["environments"].get(args.environment or "", {}))
    if args.config:
        config.update(json.loads(Path(args.config).read_text()))
        if config.get("endpoints") and args.environment == "production":
            # A fake vendor address would receive real keys.
            raise RotateError("a config with `endpoints` is for tests: refused for production")
        if any(not _local(v) for v in config.get("endpoints", {}).values()):
            raise RotateError("`endpoints` may only point at this machine")
    return config


def declared(service: str) -> set[str] | None:
    """Variables `.railway/railway.ts` declares for a web service; None when it is not its file."""
    text = (REPO / ".railway/railway.ts").read_text(encoding="utf-8")
    found = re.search(rf'service\("{re.escape(service)}",[\s\S]*?\n\s*env:\s*\{{((?:"[^"\n]*"|[^"}}])*)\}}', text)
    # preserve() or a "${{service.NAME}}" reference (which holds a `}`, hence the quoted part above).
    return set(re.findall(r'([A-Z][A-Z0-9_]*):\s*(?:preserve\(\)|"[^"\n]*")', found.group(1))) if found else None


def check_declared(ctx: Context, rounds: list[Round]) -> str:
    """A variable set on Railway but not declared is deleted by the next `railway config apply`."""
    live = {(h.service, h.name) for h in ctx.held()}
    for rnd in rounds:
        for (service, name), value in rnd.writes.items():
            names = declared(service)
            if value is not None and (service, name) not in live and names is not None and name not in names:
                return (
                    f"{name} is new on {service} and not declared in .railway/railway.ts: the next "
                    "`railway config apply` would delete it. Declare it with preserve() first."
                )
    return ""


def how_to_reach(why: str, url: str) -> str:
    if "CERTIFICATE_VERIFY_FAILED" in why:
        return (
            f"Fix: run 'Install Certificates.command' for {sys.executable} (a Mac: /Applications/"
            f"Python 3.x), or use another python3. If a browser refuses {url} too, the server's "
            "certificate is what is wrong."
        )
    return f"Fix: check the network (Wi-Fi, VPN, DNS) and open {url} in a browser."


def health_before(ctx: Context, rounds: list[Round]) -> tuple[str, list[str]]:
    """Ask every server the run will check, before anything changes.

    Returns why this machine cannot check (the run must not start), and the servers that answered
    that they are unhealthy already (the operator decides: a rotation can be the repair).
    """
    urls = ctx.config.get("health", {})
    attempts = min(3, ctx.config.get("health_attempts", 3))
    unhealthy = []
    for service in sorted({s for rnd in rounds for s in rnd.services()} & set(urls)):
        status, why = ctx.probe(urls[service], attempts)
        if status is None:
            return (
                f"this machine cannot check the health of {service}.\n    {why}\n    "
                f"{how_to_reach(why, urls[service])}",
                unhealthy,
            )
        if status != 200:
            unhealthy.append(f"{service} (HTTP {status})")
    return "", unhealthy


def make_context(args, cat: dict, out, *, apply: bool, railway: Railway | None) -> Context:
    config = settings(args, cat)

    def ask(prompt: str) -> str:
        try:
            return args.input(prompt)
        except EOFError:
            raise Aborted("no answer") from None

    def ask_secret(prompt: str) -> Secret:
        try:
            return Secret(args.getpass(prompt))
        except EOFError:
            raise Aborted("no answer") from None

    return Context(
        environment=args.environment or "(offline)",
        apply=apply,
        out=out,
        ask=ask,
        ask_secret=ask_secret,
        railway=railway,
        http=Http(config.get("endpoints")),
        store=open_store(args),
        config=config,
        options=args,
    )


def preview(args, cat, out, entries, railway, *, finish: bool) -> tuple[str, list[str]]:
    """Show the whole plan. Returns a reason not to run it (or ""), and the servers already unhealthy."""
    ctx = make_context(args, cat, out, apply=False, railway=railway)
    engine = Engine(ctx)
    rotations = [CLASSES[e["handler"]](e, ctx) for e in entries]
    for rotation in rotations:
        entry = rotation.entry
        out(f"{rotation.name}  (tier {rotation.tier if entry['tier'] == '?' else entry['tier']})")
        out(f"  Breaks: {entry['breaks']}")
        if entry.get("needs"):
            out(f"  Needs: {entry['needs']}")
        if not finish:
            for line in rotation.prepare_lines():
                out(f"  Prepare: {line}")
    groups = []
    for rotation in rotations:
        if finish and ctx.store.get(rotation.name).get("pending") == "revoke":
            out("  Finish: you confirm that the old value is revoked at its issuer")
        else:
            groups.append(rotation.finish_rounds() if finish else rotation.rounds())
    merged = merge_rounds(groups)
    for number, rnd in enumerate(merged, 1):
        engine.show_round(number, len(merged), rnd)
    if not finish:
        for rotation in rotations:
            for line in rotation.retire_lines():
                out(f"  Retire {rotation.name}: {line}")
    if railway is None:
        out("  (services from the catalogue; add --environment to read the live names)")
    unreachable, unhealthy = health_before(ctx, merged) if railway is not None else ("", [])
    problems = [p for p in (check_declared(ctx, merged), unreachable) if p]
    for problem in problems:
        out(f"  REFUSED with --apply: {problem}")
    if unhealthy:
        out(f"  WARNING: already unhealthy, before any change: {', '.join(unhealthy)}")
    return (problems[0] if problems and railway is not None else ""), unhealthy


def cmd_run(args, out, *, finish: bool = False) -> int:
    cat = catalogue()
    entries: list[dict] = []
    for name in args.names:
        entry = find(cat["secrets"], name)
        if entry not in entries:
            entries.append(entry)
    for entry in entries:
        if entry.get("absent"):
            raise RotateError(f"{entry['name']} is on no service. {entry['steps'][0]}")
    if args.apply and not args.environment:
        raise RotateError("--apply needs --environment (there is no default)")
    if finish and not args.environment:
        raise RotateError("finish needs --environment")
    railway = connect(args) if args.environment else None
    out(f"{'APPLY' if args.apply else 'DRY RUN'}: {', '.join(e['name'] for e in entries)}"
        f" in {args.environment or '(offline)'}")
    out("")
    problem, unhealthy = preview(args, cat, out, entries, railway, finish=finish)
    if problem and args.apply:
        raise RotateError("nothing was changed: see REFUSED above")
    if not args.apply:
        out("")
        out("Nothing was written. Add --apply to do it.")
        return 0
    return apply(args, cat, out, entries, railway, finish=finish, unhealthy=unhealthy)


def apply(args, cat, out, entries, railway, *, finish: bool, unhealthy: list[str]) -> int:
    names = ", ".join(e["name"] for e in entries)
    args.step = args.step or args.environment == "production"
    if args.environment == "production":
        if not args.isatty():
            raise RotateError("production needs a person at a terminal (Ken's go): refused")
        out("")
        phrase = f"rotate {names} in production"
        if args.input(f"To go on, type: {phrase}\n> ").strip() != phrase:
            raise Aborted("stopped by the operator")
    ctx = make_context(args, cat, out, apply=True, railway=railway)
    if unhealthy:
        ctx.confirm(
            f"Already unhealthy: {', '.join(unhealthy)}. A round that deploys it is undone unless it "
            "is healthy by then. Go on?",
            always=True,
        )
    engine, started = Engine(ctx), time.monotonic()
    # A key whose old value starts to expire when the new one is made is prepared last.
    entries = sorted(entries, key=lambda e: bool(e.get("old_expires")))
    rotations = [CLASSES[e["handler"]](e, ctx) for e in entries]
    if finish:
        rotations = _confirm_revoked(args, ctx, out, rotations, started)
        if not rotations:
            return 0
        for rotation in rotations:
            state = ctx.store.get(rotation.name)
            if state.get("pending") != "finish":
                if args.leaked:  # another machine's record, or none: end the overlap now
                    continue
                raise RotateError(
                    f"{rotation.name} has nothing to finish on this machine (--leaked ends an overlap "
                    "now, without a record; people on old tokens sign in again)"
                )
            if state["after"] > args.today.isoformat() and not args.leaked:
                raise RotateError(
                    f"{rotation.name}: wait until {state['after']} (tokens signed by the old key "
                    "still come back), or --leaked to end it now and sign people out"
                )
    out("")
    results: dict[str, str] = {}
    prepared: list[Rotation] = []
    ready: list[Rotation] = []
    done: list[Rotation] = []
    error: BaseException | None = None
    number, clean = 0, True
    groups: dict[str, list[Round]] = {}
    try:
        if not finish:
            for rotation in rotations:
                out(f"Prepare {rotation.name}")
                _ask_about_killed_run(rotation, ctx, out)
                prepared.append(rotation)
                rotation.prepare()
                ready.append(rotation)
                if rotation.entry["tier"] != "A" and not rotation.whole:
                    ctx.store.put(
                        rotation.name,
                        {"pending": "in_progress", "started": args.today.isoformat(), "trace": rotation.trace()},
                    )
        groups = {r.name: (r.finish_rounds() if finish else r.rounds()) for r in rotations}
        merged = merge_rounds([_copy(g) for g in groups.values()])
        for number, rnd in enumerate(merged):
            out("")
            engine.show_round(number + 1, len(merged), rnd)
            ctx.confirm("  Run this round now?")
            engine.run_round(rnd)
            ctx.forget_held()
        done = rotations
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - record it, whatever it was
        error, clean = exc, not isinstance(exc, RollbackFailed)
        # Its rounds all stand. One without rounds has done nothing yet, and a stopped run stops it.
        done = [r for r in rotations if groups and 0 < len(groups[r.name]) <= number]
        done += [r for r in ready if r.whole and r not in done]
        for rotation in rotations:
            if rotation in done:
                continue
            if rotation not in prepared and not finish:
                results[rotation.name] = "not_started"
                continue
            # A rotation with no rounds (its value is set in retire) has set nothing yet: a failure
            # later in the run is a first-round failure for it.
            first = number == 0 or not groups or (not groups[rotation.name] and not rotation.whole)
            if first and clean and finish:
                results[rotation.name] = "finish_rolled_back"
            elif first and clean:
                results[rotation.name] = "failed_rolled_back"
                _undo_prepare(rotation, out)
                if rotation in ready and rotation.entry.get("old_expires"):
                    _old_value_ends(rotation, ctx, out)
                elif ctx.store.get(rotation.name).get("pending") == "in_progress":
                    ctx.store.put(rotation.name, None)
                    if not groups.get(rotation.name) and not rotation.whole:
                        out(f"  {rotation.name}: nothing was set. Delete the new value at its issuer.")
            else:
                if isinstance(exc, RollbackUnchecked):
                    results[rotation.name] = "failed_rollback_unchecked"
                    # The variables are back on the old value, so its end at the vendor matters.
                    if first and rotation in ready and rotation.entry.get("old_expires"):
                        _old_value_ends(rotation, ctx, out)
                elif not clean:
                    results[rotation.name] = "failed_rollback_incomplete"
                else:
                    results[rotation.name] = f"stopped_after_round_{number}"
    for rotation in done:
        if finish:
            results[rotation.name] = "done"
            ctx.store.put(rotation.name, None)
        elif not clean and not rotation.whole:
            # Some service may have gone back to an older deployment: both values stay alive.
            ctx.store.put(rotation.name, {"pending": "revoke", "started": args.today.isoformat()})
            results[rotation.name] = "done_revoke_pending"
        else:
            results[rotation.name] = _retire(rotation, ctx, out)
    _record(args, ctx, out, rotations, results, started, finish=finish)
    if error is not None:
        out("")
        out(f"NOT finished: {describe(error)}")
        for rotation in rotations:
            if results[rotation.name].startswith("stopped_after"):
                out(f"  {rotation.name}: earlier rounds stand and are safe to leave. "
                    f"`rotate {'finish' if finish else 'run'} {rotation.name} --apply` goes on.")
            elif results[rotation.name] == "failed_rollback_incomplete":
                out(f"  {rotation.name}: the undo did not finish. Revoke NOTHING yet, and follow "
                    "SECRET_ROTATION.md 'When it goes wrong'.")
            elif results[rotation.name] == "failed_rollback_unchecked":
                out(f"  {rotation.name}: the round was undone, but the server could not be checked from "
                    "here. Revoke NOTHING until you have seen it answer; then run this again.")
        return 1
    return 0 if all(r in ("done", "done_overlap_open") for r in results.values()) else 1


def _old_value_ends(rotation: Rotation, ctx: Context, out) -> None:
    ctx.store.put(rotation.name, {"pending": "old_expires", "started": ctx.options.today.isoformat()})
    out(f"  {rotation.name}: THE OLD VALUE ENDS when its overlap at the vendor ends, and it is "
        "still the live one. Keep the new value you copied and run this again before then.")


def _ask_about_killed_run(rotation: Rotation, ctx: Context, out) -> None:
    state = ctx.store.get(rotation.name)
    if state.get("pending") == "in_progress":
        out(f"  An earlier run of {rotation.name} ended without a result ({state['started']}). "
            f"Ids it knew: {state.get('trace') or 'none'}. A key it made may still exist at the issuer, "
            "and so may the one before it: look there, and revoke both by hand after this run.")
        ctx.confirm("  Go on with a fresh key?", always=True)


def _confirm_revoked(args, ctx, out, rotations: list[Rotation], started) -> list[Rotation]:
    """`finish` for a value that only waited for its issuer. Returns the rotations that are left."""
    left = []
    for rotation in rotations:
        if ctx.store.get(rotation.name).get("pending") != "revoke":
            left.append(rotation)
            continue
        ctx.confirm(f"Is the OLD {rotation.name} revoked at its issuer now?", always=True)
        ctx.store.put(rotation.name, None)
        _record(args, ctx, out, [rotation], {rotation.name: "done"}, started, finish=True)
    return left


def _copy(rounds: list[Round]) -> list[Round]:
    """Merging changes a round in place: keep each rotation's own list as it was."""
    out = []
    for rnd in rounds:
        fresh = Round(rnd.title)
        fresh.merge(rnd)
        fresh.title = rnd.title
        out.append(fresh)
    return out


def _undo_prepare(rotation: Rotation, out) -> None:
    try:
        rotation.undo_prepare()
    except Exception as exc:  # noqa: BLE001
        out(f"  {rotation.name}: the unused new key could not be deleted: {describe(exc)}")


def _retire(rotation: Rotation, ctx: Context, out) -> str:
    lines = rotation.retire_lines()
    try:
        if lines:
            out("")
            out(f"Retire {rotation.name}")
        if rotation.unproven and lines:
            ctx.confirm(
                "  The api could not say that it loaded the new value. Retire the old one anyway?",
                always=True,
            )
        rotation.retire()
    except Unconfirmed as exc:
        # The in_progress record stays, so `due` shows it and the next run says so.
        out(f"  {rotation.name}: {exc}")
        out("  Revoke NOTHING: keep both the old and the new value, and run this again.")
        return "failed_rollback_incomplete"
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
        out(f"  {rotation.name}: the new value is live; the old one is NOT revoked: {describe(exc)}")
        ctx.store.put(rotation.name, {"pending": "revoke", "started": ctx.options.today.isoformat()})
        return "done_revoke_pending"
    if ctx.store.get(rotation.name).get("pending") in ("revoke", "old_expires", "in_progress"):
        ctx.store.put(rotation.name, None)
    return rotation.outcome()


def _record(args, ctx, out, rotations, results, started, *, finish: bool) -> None:
    out("")
    for rotation in rotations:
        outcome = results[rotation.name]
        ctx.store.audit(
            event="secret_rotation",
            environment=args.environment,
            secret=rotation.name,
            covers=rotation.covers,
            tier=rotation.entry["tier"],
            action="finish" if finish else "rotate",
            leaked=bool(args.leaked),
            outcome=outcome,
            seconds=round(time.monotonic() - started),
        )
        out(f"{rotation.name}: {outcome}")
        if args.environment == "production" or args.container_audit:
            try:
                ctx.railway.container(API, f"python manage.py record_rotation {rotation.name} {outcome}")
            except RotateError as exc:
                out(f"  (not written to the app's audit log: {scrub(exc)[-160:]})")
    out(f"Audit: {ctx.store.audit_path}")
    rotated = {n for r in rotations if results[r.name].startswith("done") and not finish for n in r.covers}
    path = inventory_path(args.inventory)
    if not rotated or not args.write_inventory:
        if rotated:
            out(f"Set Last rotated to {args.today.isoformat()} in SECRETS_INVENTORY.md for: "
                f"{', '.join(sorted(rotated))} (or run with --write-inventory)")
        return
    text, count = inventory.with_date(path.read_text(encoding="utf-8"), rotated, args.today, "`rotate`")
    path.write_text(text, encoding="utf-8")
    out(f"Updated {count} row(s) in {path}. Commit it in genos-docs.")


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="rotate", description="Rotate production secrets. Dry run unless --apply."
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--inventory", help="genos-docs operations/SECRETS_INVENTORY.md")
    common.add_argument("--environment", "-e", help="Railway environment. No default.")
    common.add_argument("--project", default=os.environ.get("GENOS_RAILWAY_PROJECT"), help="Railway project id")
    common.add_argument("--state-dir", type=Path, default=default_dir(), help=argparse.SUPPRESS)
    common.add_argument("--config", help="JSON: health addresses (and, outside production, fake vendors)")
    common.add_argument("--poll", type=float, default=5, help=argparse.SUPPRESS)
    sub = top.add_subparsers(dest="command", required=True)
    for name, text in (("plan", "every secret, its tier and due date"), ("due", "only what is due")):
        p = sub.add_parser(name, parents=[common], help=text)
        p.add_argument("--json", action="store_true")
    sub.add_parser("check", parents=[common], help="inventory = catalogue = live names?")
    for name, text in (("run", "rotate one or more secrets"), ("finish", "end an overlap")):
        p = sub.add_parser(name, parents=[common], help=text)
        p.add_argument("names", nargs="+", metavar="NAME")
        p.add_argument("--apply", action="store_true", help="write (default: dry run)")
        p.add_argument("--step", action="store_true", help="ask before each round (always on in production)")
        p.add_argument("--yes", action="store_true", help="answer yes; ignored for production")
        p.add_argument("--leaked", action="store_true", help="the old value may be known: no overlap")
        p.add_argument("--escrow-command", help="gets the new keyring on stdin (a password manager, pbcopy)")
        p.add_argument("--no-escrow", action="store_true")
        p.add_argument("--ring-new", choices=["first", "second"], help="resume a keyring without its record")
        p.add_argument("--no-container-check", action="store_true", help=argparse.SUPPRESS)
        p.add_argument("--container-audit", action="store_true", help=argparse.SUPPRESS)
        p.add_argument("--write-inventory", action="store_true", help="set Last rotated in the inventory file")
    return top


def main(argv: list[str] | None = None, *, out=None, ask=input, ask_secret=None, isatty=None, today=None) -> int:
    args = parser().parse_args(argv)
    args.input, args.getpass = ask, ask_secret or getpass.getpass
    args.isatty = isatty or (lambda: sys.stdin.isatty() and sys.stdout.isatty())
    args.today = today or dt.datetime.now(dt.timezone.utc).date()
    args.only_due = args.command == "due"

    def write(text: str = "") -> None:
        (out or print)(scrub(text))

    _stop_on_signals()
    try:
        if args.command in ("plan", "due"):
            return cmd_plan(args, write)
        if args.command == "check":
            return cmd_check(args, write)
        return cmd_run(args, write, finish=args.command == "finish")
    except RotateError as exc:
        write(f"error: {exc}")
        return 1
    except KeyboardInterrupt:
        write("\nstopped")
        return 1
    except Exception as exc:  # noqa: BLE001 - a traceback can quote a value
        write(f"error: {type(exc).__name__} in {_where(exc)} (a bug in this tool)")
        return 2


def _stop_on_signals() -> None:
    """A closed terminal stops the run like Ctrl-C does: with the rollback and the record."""

    def stop(*_):
        raise KeyboardInterrupt

    for number in (signal.SIGTERM, signal.SIGHUP):
        try:
            signal.signal(number, stop)
        except ValueError:
            pass  # not the main thread (tests)


def _where(exc: BaseException) -> str:
    frame = exc.__traceback__
    while frame and frame.tb_next:
        frame = frame.tb_next
    return f"{Path(frame.tb_frame.f_code.co_filename).name}:{frame.tb_lineno}" if frame else "?"
