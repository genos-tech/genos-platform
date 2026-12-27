"""The command line."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import engine, records, switch
from .common import BY_KEY, REPOS, ReleaseError
from .engine import Tools
from .git import Git
from .github import GitHub
from .railway import Railway, linked_project

STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "genos-release"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="release",
        description="Put what was merged live, once a day. Without --apply --yes nothing ever changes.",
    )
    parser.add_argument("--project", help="Railway project id (default: the one `railway link` chose)")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("plan", help="what is merged and not live (the default)")
    sub.add_parser("mode", help="does production follow main (off) or release (on)?")

    def change(name: str, text: str) -> argparse.ArgumentParser:
        command = sub.add_parser(name, help=text)
        command.add_argument("--apply", action="store_true", help="do it (needs --yes too)")
        command.add_argument("--yes", action="store_true")
        return command

    go = change("go", "release what waits: api, sockets, collab, web")
    go.add_argument("repo", nargs="*", metavar="REPO", help="only these: api, sockets, collab, web")
    go.add_argument("--to", action="append", default=[], metavar="REPO=COMMIT", help="stop at this commit of main")
    go.add_argument("--after-rollback", action="store_true", help="the fault of the last release is fixed on main")
    go.add_argument("--skip-checks", action="store_true", help="do not look at the CI checks")
    hot = change("hotfix", "release one change without the rest")
    hot.add_argument("repo", choices=BY_KEY)
    what = hot.add_mutually_exclusive_group(required=True)
    what.add_argument("--commit", help="a commit of main (a merge commit works)")
    what.add_argument("--branch", help="a pushed branch that was made from release")
    hot.add_argument("--skip-checks", action="store_true", help="do not wait for the CI checks")
    back = change("rollback", "go back to the version before (works in both modes)")
    back.add_argument("repo", choices=BY_KEY)
    back.add_argument("--to", metavar="COMMIT", help="an older version than the last one")
    back.add_argument("--jobs", action="store_true", help="the scheduled jobs too")
    turn = change("switch", "turn releases on or off")
    turn.add_argument("to", choices=["on", "off"])
    turn.add_argument("--check-plan", action="store_true", help="in a dry run, also ask Railway for its plan (reads only)")
    said = sub.add_parser("comments", help='the "live" comments that still have to be posted in Genos')
    said.add_argument("--posted", metavar="RELEASE", help="mark this release's comments as posted")
    return parser


def _targets(pairs: list[str], keys: list[str]) -> dict[str, str]:
    out = {}
    for pair in pairs:
        key, _, commit = pair.partition("=")
        if key not in BY_KEY or not commit or (keys and key not in keys):
            raise ReleaseError("--to takes REPO=COMMIT, for a repository of this release (api, sockets, collab, web)")
        out[key] = commit
    return out


def _tools(project: str) -> Tools:
    railway = Railway(project, "production", poll=10, timeout=1800)
    railway.connect()
    gits = {r.key: Git(r.slug, f"git@github.com:{r.slug}.git", STATE / "repos") for r in REPOS}
    return Tools(railway, GitHub(), gits, STATE)


def _comments(posted: str | None, store: records.Records) -> int:
    if posted:
        store.posted(posted)
        print("Marked as posted.")
        return 0
    for record in store.unposted():
        for comment in records.comments(record):
            print(json.dumps({"release": record["id"], **comment}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None, make=_tools, iac=switch.Iac) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "comments":
            return _comments(args.posted, records.Records(STATE))
        apply = getattr(args, "apply", False)
        if apply != getattr(args, "yes", False):
            raise ReleaseError("a change needs both --apply and --yes")
        project = args.project or (linked_project() if make is _tools else "")
        tools = make(project)
        match args.command:
            case "mode":
                return switch.mode(tools)
            case "go":
                unknown = set(args.repo) - set(BY_KEY)
                if unknown:
                    raise ReleaseError("go takes api, sockets, collab or web")
                return engine.go(tools, args.repo, _targets(args.to, args.repo), apply=apply,
                                 after_rollback=args.after_rollback, skip_checks=args.skip_checks)  # fmt: skip
            case "hotfix":
                return engine.hotfix(tools, args.repo, args.commit, args.branch, apply=apply, skip_checks=args.skip_checks)
            case "rollback":
                return engine.rollback(tools, args.repo, args.to, jobs=args.jobs, apply=apply)
            case "switch":
                files = {switch.PLATFORM: Git(switch.PLATFORM, _remote(tools, switch.PLATFORM), tools.state_dir / "repos"),
                         switch.API: tools.gits["api"]}  # fmt: skip
                return switch.switch(tools, args.to == "on", files, iac(project, "production"),
                                     apply=apply, check_plan=args.check_plan)  # fmt: skip
        return engine.plan(tools)
    except ReleaseError as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 1


def _remote(tools: Tools, slug: str) -> str:
    return tools.gits["api"].remote.replace("genos-api", slug.split("/")[1])
