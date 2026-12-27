"""testenv up | check | down | status, and the same three in Docker with `local`."""

from __future__ import annotations

import argparse
import os
import secrets
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from genos_rotate.errors import RotateError as Stop
from genos_rotate.proc import run
from genos_rotate.secretstr import scrub

from . import check as checks
from . import cost, guard, local, railway
from .plan import FORBIDDEN, PLATFORM, REPOS, build, fill, load, plain

MIN_HOURS, MAX_HOURS = 0.5, 6  # the builds alone take about 10 minutes
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def say(text: str = "") -> None:
    try:
        print(scrub(text), flush=True)
    except OSError:
        pass  # the terminal is gone; a removal must still go on


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="testenv", description=__doc__)
    sub = top.add_subparsers(dest="command", required=True)

    def commits(p):
        p.add_argument("--hours", type=float, default=3, help=f"ends by itself after this (at most {MAX_HOURS})")
        for name in REPOS:
            p.add_argument(f"--{name}", default="main", metavar="COMMIT", help=f"genos-{name} (default: main)")

    def real(p):
        p.add_argument("--apply", action="store_true", help="really do it; without it nothing changes")
        p.add_argument("--yes", action="store_true", help="needed next to --apply")

    p = sub.add_parser("up", help="start it (without --apply: show what would happen)")
    commits(p)
    real(p)
    p.add_argument("--keep-failed", action="store_true", help="leave a failed start in place, to read its logs")
    p = sub.add_parser("check", help="sign in, message, file, task, search: pass or fail")
    p.add_argument("--local", action="store_true", help=argparse.SUPPRESS)  # for `local check`
    real(sub.add_parser("down", help="stop and delete it (without --apply: show what would go)"))
    sub.add_parser("status", help="is it on, until when, and the month's use")
    p = sub.add_parser("local", help="the same in Docker on this machine, free")
    inner = p.add_subparsers(dest="action", required=True)
    p = inner.add_parser("up")
    commits(p)
    p.add_argument("--repos", type=Path, default=Path(os.environ.get("GENOS_REPOS", PLATFORM.parent)))
    for name in ("check", "usage", "down"):
        inner.add_parser(name)
    return top


def commit_of(repo: str, ref: str) -> str:
    """A branch, tag or short commit as the full commit, so that the run cannot move under us."""
    found = run(["gh", "api", f"repos/{REPOS[repo]}/commits/{ref}", "--jq", ".sha"]).strip()
    if len(found) != 40:
        raise Stop(f"{repo}: GitHub knows no commit '{ref}'")
    return found


def api_dockerfile(commit: str) -> str:
    path = f"repos/{REPOS['api']}/contents/Dockerfile?ref={commit}"
    return run(["gh", "api", path, "-H", "Accept: application/vnd.github.raw"])


def hours_of(args) -> float:
    least = 0.1 if args.command == "local" else MIN_HOURS
    if not least <= args.hours <= MAX_HOURS:
        raise Stop(f"--hours must be between {least} and {MAX_HOURS}")
    return args.hours


def agreed(args) -> bool:
    if args.apply and not args.yes:
        raise Stop("--apply needs --yes")
    return args.apply


def left_out() -> list[str]:
    """Names (no values) that production's file declares and this environment does not have."""
    import re

    source = (PLATFORM / ".railway/railway.ts").read_text()
    ours = {name for spec in load().values() for name in spec["env"]}
    declared = set(re.findall(r"\b([A-Z][A-Z0-9_]{3,}): (?:preserve\(\)|\")", source))
    return sorted(n for n in declared - ours if not FORBIDDEN.match(n))


def up(args) -> int:
    hours, real = hours_of(args), agreed(args)
    specs = load()
    account = railway.account()
    now = datetime.now(UTC)
    most = cost.at_most(specs, hours)
    say(f"Railway: {cost.refuse_near_limit(account.usage, most, now)}")
    if account.leftovers:
        raise Stop(f"'{railway.NAME}' is there already. See `testenv status`, then `testenv down --apply --yes`")
    commits = {repo: commit_of(repo, getattr(args, repo)) for repo in REPOS}
    dockerfile = api_dockerfile(commits["api"])
    stop_at = int(time.time() + hours * 3600)
    services = build(specs, stop_at=stop_at, api_dockerfile=dockerfile)
    fill(services)  # all but the web app's public address, which Railway has not given yet
    say(f"cost: about ${cost.expected(hours):.2f} for {hours:g} hours, at most ${most:.2f}")
    say("commits: " + ", ".join(f"{r} {c[:8]}" for r, c in commits.items()))
    say(f"project '{railway.NAME}', new and empty, ends by itself at {datetime.fromtimestamp(stop_at, UTC):%H:%M} UTC:")
    for s in services:
        say(f"  {s.name:15} {s.spec['memory_gb']:>4} GB  {s.spec['cpu']:>4} CPU  {len(s.values)} variables")
    say("switches production declares and this does not have: " + ", ".join(left_out()))
    if not real:
        say("\nDry run: nothing was created. For real: the same command with --apply --yes")
        return 0

    say("comparing with production (hashes, in memory only)")
    production = railway.production_hashes(account.production)
    guard.refuse_if_shared(guard.comparable(services), production)
    ends = datetime.fromtimestamp(stop_at, UTC)
    label = f"ends {ends:%Y-%m-%dT%H:%MZ} | " + " ".join(f"{r}={c[:12]}" for r, c in commits.items())
    label += f" | run {secrets.token_hex(4)}"  # so that a failed start removes its own project and no other
    try:
        project = railway.TestProject.create(account, label)
        project = _start(account, project, services, commits, production)
        say("waiting until every service answers")
        checks.wait_until_answering(f"https://{project.domains['frontend']}")
        if time.time() > stop_at - 300:
            raise Stop("the start took so long that the time is nearly up; try again with more --hours")
    except BaseException as problem:  # Ctrl-C and a kill too: something may be running
        say(f"\nthe start failed: {problem or type(problem).__name__}")
        if args.keep_failed:
            say("kept for its logs. It costs until its end time: `testenv down --apply --yes` removes it")
        else:
            _remove_after_failure(label)
        raise Stop("not started") from None
    say(f"\nready until {ends:%H:%M} UTC: https://{project.domains['frontend']}")
    say("Next: testenv check, then testenv down --apply --yes")
    return 0


def _start(account, project, services, commits, production) -> railway.TestProject:
    say("creating the services, empty")
    added = {s.name: project.add(s) for s in services}
    ids = {name: service_id for name, (service_id, _) in added.items()}
    address = next((domain for _, domain in added.values() if domain), "")
    if not address:
        raise Stop("Railway gave the web app no address")
    fill(services, address)
    project = railway.TestProject.own(account, project.id)
    if project.volumes or project.triggers:
        raise Stop("Railway added a disk or an automatic deploy to a service; neither may be there")
    never = [n for n, i in project.instances.items() if i["restartPolicyType"] != "NEVER"]
    if never or set(ids) != set(project.instances):
        raise Stop(f"Railway did not keep the settings of: {', '.join(never) or 'a service'}")
    for s in services:
        project.set_variables(ids[s.name], s.values)
    say("comparing again, with what Railway will hand out, before anything starts")
    seen = {s.name: project.rendered(ids[s.name]) for s in services}
    for s in services:
        extra = set(seen[s.name]) ^ set(s.values)
        if extra:
            raise Stop(f"{s.name}: not the variables that were set: {', '.join(sorted(extra))}")
        empty = [n for n, v in s.values.items() if plain(v).strip() and not seen[s.name][n].strip()]
        if empty:
            raise Stop(f"{s.name}: Railway would start it with these empty: {', '.join(sorted(empty))}")
    skip = guard.PUBLIC_NAMES
    guard.refuse_if_shared({s: {n: v for n, v in vs.items() if n not in skip} for s, vs in seen.items()}, production)
    for wave in sorted({s.spec["wave"] for s in services}):
        started = {
            s.name: project.deploy(ids[s.name], commits.get(s.spec.get("repo", "")))
            for s in services
            if s.spec["wave"] == wave
        }
        say(f"starting {', '.join(started)}")
        railway.wait(started, timeout=1500, say=say)
    project = railway.TestProject.own(account, project.id)
    ended = [n for n, i in project.instances.items() if not railway.runs(i["latestDeployment"])]
    if ended:
        raise Stop(f"started, and then ended again: {', '.join(ended)}")
    return project


def _remove_after_failure(label: str) -> None:
    for number in SIGNALS:  # a second Ctrl-C must not leave it running
        signal.signal(number, signal.SIG_IGN)
    say("removing it (Ctrl-C does not stop this)")
    try:
        account = railway.account()
        mine = [p for p in account.leftovers if p["description"] == f"{railway.MARK} {label}"]
        for left in mine:
            railway.delete(account, left["id"], say=say)
        if not mine:
            say("  Railway lists no project of this run. Look again in a minute: testenv status")
    except Exception as problem:  # noqa: BLE001  whatever it is, the person must hear it
        say(f"COULD NOT REMOVE IT: {problem or type(problem).__name__}\nRun `testenv down --apply --yes` now. It ends by itself at its end time.")


def check(args) -> int:
    """Only ever the test project's own address: this writes, so nobody may point it at production."""
    if args.local:
        return 0 if checks.Check(f"https://{local.ADDRESS}").run(say) else 1
    account = railway.account()
    if len(account.leftovers) != 1:
        raise Stop("no test environment is on")
    address = railway.TestProject.own(account, account.leftovers[0]["id"]).domains.get("frontend")
    if not address:
        raise Stop("the test environment has no address: its start did not get that far")
    return 0 if checks.Check(f"https://{address}").run(say) else 1


def down(args) -> int:
    real, account = agreed(args), railway.account()
    if not account.leftovers:
        say("nothing is on, and nothing is left over")
        return 0
    for left in account.leftovers:
        own = railway.TestProject.own(account, left["id"])
        say(f"'{railway.NAME}': {own.description}; {len(own.instances)} services, {own.volumes} disks")
        if real:
            railway.delete(account, left["id"], say=say)
    if not real:
        say("Dry run: nothing was deleted. For real: testenv down --apply --yes")
    return 0


def status(_args) -> int:
    account, now = railway.account(), datetime.now(UTC)
    usage = account.usage
    limit = f"of ${usage.limit:.0f}" if usage.limit else "(no limit)"
    say(f"Railway this period: ${usage.used:.2f} {limit}, about ${usage.by_period_end(now):.2f} by its end")
    if not account.leftovers:
        say("the test environment is off, nothing is left over")
        return 0
    for left in account.leftovers:
        own = railway.TestProject.own(account, left["id"])
        say(f"'{railway.NAME}' is there: {own.description}")
        for name, instance in own.instances.items():
            latest = instance["latestDeployment"] or {"status": "never started"}
            say(f"  {name:15} {latest['status']}{' (ended)' if latest.get('deploymentStopped') else ''}")
        if own.volumes:
            say(f"  {own.volumes} DISKS: they cost money until the project is deleted")
    return 0


def local_command(args) -> int:
    if args.action == "up":
        hours = hours_of(args)
        commits = {}
        for repo in REPOS:
            where = PLATFORM if repo == "platform" else args.repos / f"genos-{repo}"
            ref = "HEAD" if repo == "platform" and args.platform == "main" else getattr(args, repo)
            ref = "origin/main" if ref == "main" else ref
            commits[repo] = run(["git", "-C", str(where), "rev-parse", f"{ref}^{{commit}}"]).strip()
        where = args.repos / "genos-api"
        dockerfile = run(["git", "-C", str(where), "show", f"{commits['api']}:Dockerfile"])
        services = build(load(), stop_at=int(time.time() + hours * 3600), api_dockerfile=dockerfile)
        try:
            local.up(services, commits, args.repos, say=say)
        except Stop:
            say("left in place for `docker logs`; remove it with: testenv local down")
            raise
        return 0
    if args.action == "check":
        return local.check()
    if args.action == "usage":
        say(local.usage())
        return 0
    local.down(say=say)
    return 0


def _kill(_signum, _frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    for number in SIGNALS:
        signal.signal(number, _kill)
    commands = {"up": up, "check": check, "down": down, "status": status, "local": local_command}
    try:
        return commands[args.command](args)
    except (Stop, checks.Failed) as stop:
        print(f"testenv: {scrub(stop)}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("testenv: interrupted", file=sys.stderr)
        return 130
