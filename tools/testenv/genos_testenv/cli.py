"""testenv up | check | down | status, and the same three in Docker with `local`."""

from __future__ import annotations

import argparse
import os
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
from .plan import FORBIDDEN, PLATFORM, REPOS, build, load

MAX_HOURS = 6
PUBLIC = ("backend-django", "backend-flask", "backend-collab", "frontend")


def say(text: str = "") -> None:
    print(scrub(text), flush=True)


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
    p.add_argument("--url", action="append", default=[], metavar="SERVICE=ADDRESS", help="instead of asking Railway")
    p.add_argument("--origin", help="the web app's address, as a browser would send it")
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
    if not 0.25 <= args.hours <= MAX_HOURS:
        raise Stop(f"--hours must be between 0.25 and {MAX_HOURS}")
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
    try:
        project = railway.TestProject.create(account, label)
        project = _start(account, project, services, commits, production)
    except BaseException as problem:  # Ctrl-C and a kill too: something may be running
        say(f"\nthe start failed: {problem or type(problem).__name__}")
        if args.keep_failed:
            say("kept for its logs. It costs until its end time: `testenv down --apply --yes` removes it")
        else:
            _remove_after_failure()
        raise Stop("not started") from None
    say(f"\nready until {ends:%H:%M} UTC. Next: testenv check, then testenv down --apply --yes")
    for service in PUBLIC:
        say(f"  {service:15} https://{project.domains[service]}")
    return 0


def _start(account, project, services, commits, production) -> railway.TestProject:
    say("creating the services, empty")
    ids = {s.name: project.add(s) for s in services}
    project = railway.TestProject.own(account, project.id)
    if project.volumes or project.triggers:
        raise Stop("Railway added a disk or an automatic deploy to a service; neither may be there")
    never = [n for n, i in project.instances.items() if i["restartPolicyType"] != "NEVER"]
    if never or set(ids) != set(project.instances):
        raise Stop(f"Railway did not keep the settings of: {', '.join(never) or 'a service'}")
    for s in services:
        project.set_variables(ids[s.name], s.values)
    say("comparing again, with the references filled in, before anything starts")
    seen = {s.name: project.rendered(ids[s.name]) for s in services}
    for s in services:
        extra = set(seen[s.name]) ^ set(s.values)
        if extra:
            raise Stop(f"{s.name}: not the variables that were set: {', '.join(sorted(extra))}")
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
    return project


def _remove_after_failure() -> None:
    say("removing it")
    try:
        account = railway.account()
        for left in account.leftovers:
            railway.delete(account, left["id"], say=say)
        if not account.leftovers:
            say("  Railway lists no test project. Look again in a minute: testenv status")
    except Stop as stop:
        say(f"COULD NOT REMOVE IT: {stop}\nRun `testenv down --apply --yes` now. It ends by itself at its end time.")


def check(args) -> int:
    if args.url:
        urls = dict(u.split("=", 1) for u in args.url)
    else:
        account = railway.account()
        if len(account.leftovers) != 1:
            raise Stop("no test environment is on")
        domains = railway.TestProject.own(account, account.leftovers[0]["id"]).domains
        urls = {s: f"https://{domains[s]}" for s in PUBLIC if s in domains}
    missing = [s for s in PUBLIC if s not in urls]
    if missing:
        raise Stop(f"no address for {', '.join(missing)}")
    checks.refuse_production(urls)
    return 0 if checks.Check(urls, args.origin or urls["frontend"]).run(say) else 1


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
            latest = instance["latestDeployment"] or {}
            ended = " (ended)" if latest.get("deploymentStopped") else ""
            say(f"  {name:15} {latest.get('status', 'never started')}{ended}")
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
    for number in (signal.SIGTERM, signal.SIGHUP):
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
