"""Turn releases on or off: which branch Railway deploys from. Off is today's way (main)."""

from __future__ import annotations

import difflib
import json
import re
import time
from pathlib import Path

from .common import MAIN, RELEASE, REPOS, ReleaseError, one_line, run
from .engine import Tools, show, waiting
from .git import Git
from .railway import WAS_LIVE, State

FILE = ".railway/railway.ts"
PLATFORM, API = "genos-tech/genos-platform", "genos-tech/genos-api"
CHECKLIST = "https://genosai.dev/workspace/tasks/project/1/task/6553"
_SOURCE = re.compile(
    r'(github\("(?:%s)",\s*\{\s*branch:\s*")(?:main|release)(")' % "|".join(re.escape(r.slug) for r in REPOS)
)


def edited(text: str, branch: str) -> str:
    """The Railway file with every source of the four repositories on `branch`. OpenSearch, built
    from genos-platform, is in neither file and stays on main."""
    count = len(re.findall(r'github\("(?:%s)"' % "|".join(re.escape(r.slug) for r in REPOS), text))
    new, changed = _SOURCE.subn(rf"\g<1>{branch}\g<2>", text)
    if not count or changed != count:
        raise ReleaseError(f"{FILE}: {count} sources, {changed} understood. Read the file: its shape changed")
    return new


def problems(plan: dict, branch: str) -> list[str]:
    """Everything in a Railway plan that is not `this service's branch becomes <branch>`."""
    changes = (plan.get("changeSet") or {}).get("changes")
    if plan.get("ok") is not True or not isinstance(changes, list):
        return ["the plan could not be read"]
    wanted = re.compile(r"source\.branch \(.* → (?:\"%s\"%s)\)" % (branch, "|null" if branch == MAIN else ""))
    return [
        one_line(change.get("summary", "a change without a summary"))
        for change in changes
        if not re.fullmatch(r"Update [\w-]+ source\.branch", str(change.get("summary")))
        or change.get("severity") != "safe"
        or not all(wanted.fullmatch(str(detail)) for detail in change.get("details") or [""])
    ]


class Iac:
    """Railway's own `config plan` and `config apply`, in a throwaway copy of the repository."""

    def __init__(self, project: str, environment: str):
        self.project, self.environment = project, environment
        self.linked: set[Path] = set()

    def prepare(self, folder: Path) -> None:
        run(["npm", "ci", "--ignore-scripts", "--silent"], cwd=folder / ".railway", timeout=600)
        status = run(["railway", "status", "--json"], cwd=folder, ok=(0, 1)).stdout
        if self.project in status:
            return  # a folder above is linked to this project already
        self.linked.add(folder)
        run(["railway", "link", "--project", self.project, "--environment", self.environment], cwd=folder)

    def plan(self, folder: Path) -> dict:
        # The answer holds the whole live setup: only `problems` and a count are ever shown.
        try:
            return json.loads(run(["railway", "config", "plan", "--json"], cwd=folder).stdout)
        except (ReleaseError, ValueError):
            return {}

    def apply(self, folder: Path) -> None:
        try:
            run(["railway", "config", "apply", "--yes"], cwd=folder, timeout=900)
        except ReleaseError:
            raise ReleaseError("`railway config apply` failed. `release mode` shows what moved; the same command again goes on") from None

    def close(self, folder: Path) -> None:
        if folder in self.linked:
            run(["railway", "unlink", "--yes"], cwd=folder, ok=(0, 1, 2))


def mode(tools: Tools) -> int:
    state = tools.railway.state()
    now = state.mode()
    tools.say({"off": "OFF: every merge to main goes live by itself.",
               "on": "ON: a merge waits; only a release goes live.",
               "mixed": "MIXED: a switch stopped half way. Run it again, on or off."}[now])  # fmt: skip
    for repo in REPOS:
        services = state.of(repo)
        by_branch = {b: [s.name for s in services if s.branch == b] for b in {s.branch for s in services}}
        for branch, names in by_branch.items():
            jobs = [n for n in names if n != repo.service]
            text = f" {repo.service}" if repo.service in names else ""
            text += f" + {len(jobs)} scheduled job(s)" if jobs else ""
            tools.say(f"  {repo.name}: {branch or 'NO BRANCH (automatic deploys are off)'} <-{text}")
    return 0


def switch(tools: Tools, on: bool, files: dict[str, Git], iac: Iac, *, apply: bool, check_plan: bool) -> int:
    state = tools.railway.state()
    branch = RELEASE if on else MAIN
    done = state.mode() == ("on" if on else "off")
    if done:
        tools.say(f"Releases are {'on' if on else 'off'} already.")
    with tools.only_me():
        for git in [*tools.gits.values(), *files.values()]:
            git.fetch()
        if done:
            _bring_files(tools, files, branch, apply)
            return 0
        steps = _branches(tools, state) if on else _what_goes_live(tools, state)
        tools.say("\nRailway files (genos-platform: the four web services; genos-api: every scheduled job)")
        texts = {}
        for slug, git in files.items():
            old = _file(git)
            texts[slug] = edited(old, branch)
            name = slug.split("/")[1]
            diff = list(difflib.unified_diff(old.splitlines(), texts[slug].splitlines(),
                                             f"{name}/{FILE}", f"{name}/{FILE}", lineterm="", n=0))  # fmt: skip
            for line in diff or [f"{name}/{FILE}: says {branch} already"]:
                tools.say("  " + line)
        tools.say("\nThen: `railway config plan` must show only branch changes; `railway config apply`; look that every "
                  f"service follows {branch}; one pull request per file, so main says the same.")  # fmt: skip
        tools.say(f"By hand, the same day: {CHECKLIST}")
        if check_plan or apply:
            _railway(tools, files, texts, iac, branch, steps if apply else None)
        if not apply:
            tools.say(f"\nDry run: nothing changed. To switch: release switch {'on' if on else 'off'} --apply --yes")
    return 0


def _file(git: Git) -> str:
    return git.git("show", f"{git.main()}:{FILE}") + "\n"


def _bring_files(tools: Tools, files: dict[str, Git], branch: str, apply: bool) -> None:
    """Production is switched. When a file on main still says otherwise (an earlier run stopped
    before its pull request), the next `railway config apply` from main would switch it back."""
    for slug, git in files.items():
        text = edited(_file(git), branch)
        if text == _file(git):
            continue
        tools.say(f"  {slug}: {FILE} on main does not say {branch} yet.")
        if not apply:
            tools.say("    Its pull request is missing or not merged. --apply --yes opens it")
            continue
        with git.worktree(git.main()) as folder:
            (folder / FILE).write_text(text, encoding="utf-8")
            _pull(tools, slug, git, folder, branch)


def _branches(tools: Tools, state: State) -> list:
    """`release` starts at the version that is live, so the switch itself brings nothing new."""
    steps = []
    tools.say(f"The {RELEASE} branches start at what is live")
    for repo in REPOS:
        git, live = tools.gits[repo.key], state.live(repo)
        if state.busy(repo):
            raise ReleaseError(f"{repo.name}: Railway is deploying now: switch when it is quiet")
        for d in tools.railway.history(state.web(repo)):
            newer = d.status in WAS_LIVE and d.commit != live and git.has(d.commit) and git.contains(d.commit, live)
            if newer and git.contains(git.main(), d.commit):
                raise ReleaseError(f"{repo.name} was rolled back from {d.commit[:9]}, which main still holds: the first "
                                   "release would bring it back. Merge the fix or the revert, let it go live, then switch")  # fmt: skip
        tip = git.release()
        if tip and not git.contains(live, tip):
            raise ReleaseError(f"{repo.name}: {RELEASE} is at {tip[:9]}, which is not part of the live version")
        tools.say(f"  {repo.name}: {live[:9]}" + (" (there already)" if tip == live else ""))
        if tip != live:
            steps.append((f"{repo.name}: {RELEASE} is at {live[:9]}", lambda g=git, c=live: g.push(c, RELEASE)))
        if not tools.github.has_rule(repo.slug):
            tools.say("    + branch rule: it cannot be deleted or forced back")
            steps.append((f"{repo.name}: branch rule added", lambda s=repo.slug: tools.github.add_rule(s)))
    return steps


def _what_goes_live(tools: Tools, state: State) -> list:
    tools.say("After this, everything that waits goes live, at once or with the next merge, in no order:")
    for repo in REPOS:
        git = tools.gits[repo.key]
        if state.busy(repo):
            raise ReleaseError(f"{repo.name}: Railway is deploying now: switch when it is quiet")
        if git.release() and not git.contains(git.main(), git.release()):
            raise ReleaseError(f"{repo.name}: a hotfix is live that main does not have, and this would undo it. Merge "
                               f"{RELEASE} into {MAIN} with a merge commit first")  # fmt: skip
        show(tools, waiting(tools, state, repo))
    tools.say("\nTo keep the order and the checks: `release go` first, then this.")
    return []


def _railway(tools: Tools, files, texts, iac: Iac, branch: str, steps: list | None) -> None:
    folders, open_trees = {}, []
    try:
        for slug, git in files.items():
            tree = git.worktree(git.main())
            folders[slug] = tree.__enter__()
            open_trees.append((tree, folders[slug]))
            (folders[slug] / FILE).write_text(texts[slug], encoding="utf-8")
            iac.prepare(folders[slug])
            plan = iac.plan(folders[slug])
            bad = problems(plan, branch)
            if bad:
                raise ReleaseError(f"{slug}: the Railway plan holds more than the branch, so nothing was applied: " + "; ".join(bad[:8]))
            tools.say(f"  {slug}: the plan shows {len(plan['changeSet']['changes'])} branch change(s) and nothing else")
        if steps is None:
            return
        tools.say("")
        for text, step in steps:
            step()
            tools.say(f"  {text}")
        for slug, folder in folders.items():
            iac.apply(folder)
            tools.say(f"  {slug}: applied")
        _wait_mode(tools, branch)
        for slug, git in files.items():
            _pull(tools, slug, git, folders[slug], branch)
    finally:
        for tree, folder in reversed(open_trees):
            iac.close(folder)
            tree.__exit__(None, None, None)


def _wait_mode(tools: Tools, branch: str) -> None:
    want, end = {RELEASE: "on", MAIN: "off"}[branch], time.monotonic() + 120
    while tools.railway.state().mode() != want:
        if time.monotonic() > end:
            raise ReleaseError(f"Railway took the files, but not every service follows {branch}. `release mode` lists "
                               "them: set those in the dashboard (service, Settings, Source, Branch)")  # fmt: skip
        time.sleep(tools.railway.poll)
    tools.say(f"  Every service follows {branch}")


def _pull(tools: Tools, slug: str, git: Git, folder: Path, branch: str) -> None:
    if not run(["git", "status", "--porcelain", "--", FILE], cwd=folder).stdout.strip():
        return
    head = f"railway-deploys-from-{branch}-{git.main()[:7]}"
    title = f"Railway deploys from {branch}"
    if not git.tip(head):  # there when an earlier run stopped right after the push
        run(["git", "commit", "-q", "-m", title, "--", FILE], cwd=folder)
        git.push(run(["git", "rev-parse", "HEAD"], cwd=folder).stdout.strip(), head)
    body = f"`tools/release switch` applied this to production already. Merge it today: the daily drift check compares {MAIN} with production.\n"
    tools.say(f"  Merge today: {tools.github.open_pull(slug, head, title, body)}")
