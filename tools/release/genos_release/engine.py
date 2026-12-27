"""plan, go, hotfix and rollback."""

from __future__ import annotations

import datetime as dt
import fcntl
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from . import records
from .common import BY_KEY, MAIN, RELEASE, REPOS, ReleaseError, Repo, branch_arg, one_line, sha_arg
from .git import Git, Pull
from .github import Cancelled, GitHub
from .railway import WAS_LIVE, Railway, State

OFF = "Releases are switched off: every merge to main goes live by itself, so there is nothing to release."


def probe(url: str) -> bool:
    """One answer 200 from outside. Redirects count as an answer elsewhere, so they are refused."""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    request = urllib.request.Request(url, headers={"User-Agent": "genos-release"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=15) as answer:
            return answer.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


@dataclass
class Tools:
    """Everything outside this program, so the tests can stand in for it."""

    railway: Railway
    github: GitHub
    gits: dict[str, Git]
    state_dir: Path
    say: object = print
    probe: object = probe
    probe_poll: float = 5
    probe_timeout: float = 180
    now: object = lambda: dt.datetime.now(dt.UTC)
    records: records.Records = field(init=False)

    def __post_init__(self):
        self.records = records.Records(self.state_dir)

    @contextmanager
    def only_me(self):
        """One run at a time on this machine."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / "lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ReleaseError("another release command is running on this machine") from None
            yield

    def healthy(self, repo: Repo) -> None:
        """Three good answers in a row: during a swap one answer can still come from the old version."""
        good, end = 0, time.monotonic() + self.probe_timeout
        while good < 3:
            good = good + 1 if self.probe(repo.health) else 0
            if good < 3:
                if time.monotonic() > end:
                    raise ReleaseError(f"{repo.title}: {repo.health} does not answer 200")
                time.sleep(self.probe_poll)
        self.say(f"  {repo.health} answers")


@dataclass
class Waiting:
    repo: Repo
    live: str
    target: str
    pulls: list[Pull]
    bare: list[str]
    migrations: list[str]


def waiting(tools: Tools, state: State, repo: Repo, target: str | None = None) -> Waiting:
    git = tools.gits[repo.key]
    live = git.commit(state.live(repo))
    target = git.commit(target) if target else git.main()
    pulls, bare = git.waiting(live, target)
    return Waiting(repo, live, target, pulls, bare, git.migrations(live, target))


def show(tools: Tools, item: Waiting) -> None:
    say = tools.say
    say(f"\n{item.repo.title} ({item.repo.name}): live {item.live[:9]}")
    if item.live == item.target:
        say("  Nothing waits.")
        return
    say(f"  {len(item.pulls)} merged and not live, up to {item.target[:9]}:")
    for pull in item.pulls:
        say(f"  - #{pull.number} {one_line(pull.title)}")
    for commit in item.bare:
        say(f"  - without a pull request: {one_line(commit)}")
    if item.migrations:
        say(f"  Database migrations: {', '.join(item.migrations)}")


def plan(tools: Tools) -> int:
    state = tools.railway.state()
    mode = state.mode()
    tools.say(f"Releases are {mode.upper()}." + (" Every merge to main goes live by itself." if mode == "off" else ""))
    for repo in REPOS:
        tools.gits[repo.key].fetch()
        try:
            item = waiting(tools, state, repo)
        except ReleaseError as error:  # one service that is down must not hide the others
            tools.say(f"\n{repo.title} ({repo.name}): {error}")
            continue
        show(tools, item)
        busy = state.busy(repo)
        if busy:
            tools.say(f"  Railway is deploying now: {', '.join(busy)}")
        behind = [s.name for s in state.of(repo)[1:] if s.live and s.live.commit != item.live]
        if behind:
            tools.say(f"  Scheduled jobs on another version: {', '.join(behind)}")
        release = tools.gits[repo.key].release()
        if mode == "on" and release and release != item.live:
            tools.say(f"  NOTE: the release branch is at {release[:9]}, which is not live: the last "
                      "release failed or was rolled back.")  # fmt: skip
    return 0


def _switched_on(state: State) -> None:
    mode = state.mode()
    if mode == "off":
        raise ReleaseError(OFF)
    if mode == "mixed":
        raise ReleaseError("Some services follow main and some follow release: finish the switch first (`mode` lists them).")


def _ready(tools: Tools, state: State, repo: Repo, target: str, after_rollback: bool) -> None:
    """What must be true before `release` may move to `target`."""
    git, live = tools.gits[repo.key], state.live(repo)
    release = git.release()
    if not release:
        raise ReleaseError(f"{repo.name} has no branch {RELEASE}")
    if state.busy(repo):
        raise ReleaseError(f"{repo.name}: Railway is deploying now ({', '.join(state.busy(repo))}): try again after it")
    if not git.contains(target, release):
        raise ReleaseError(
            f"{repo.name}: {RELEASE} holds a hotfix that is not in {target[:9]}: merge {RELEASE} into "
            f"{MAIN} with a merge commit (not a squash) first, or the hotfix is lost"
        )
    if release != live and not after_rollback:
        raise ReleaseError(
            f"{repo.name}: {live[:9]} is live but {RELEASE} is at {release[:9]}, so the last release "
            "failed or was rolled back. When the fault is fixed on main, run this again with --after-rollback"
        )


def _move(tools: Tools, repo: Repo, before: str, target: str) -> None:
    """Move `release`, wait until it is live, look at it from outside."""
    tools.say(f"\n{repo.title} ({repo.name}) {before[:9]} -> {target[:9]}")
    tools.gits[repo.key].push(target, RELEASE)
    tools.railway.wait(repo, target, tools.say)
    tools.healthy(repo)


def _record(tools: Tools, record: dict, item: Waiting) -> None:
    """Right after a service is live: a later failure must not lose it."""
    slug = item.repo.slug
    tasks = tools.github.tasks(slug, item.pulls, tools.say)
    record["live"][item.repo.key] = records.entry(slug, item.live, item.target, item.pulls, tasks, item.migrations)
    tools.records.save(record)


def _record_if_live(tools: Tools, record: dict, item: Waiting) -> None:
    """After a failure: a scheduled job or the health check can fail when people have the change."""
    try:
        if tools.railway.state().live(item.repo) == item.target:
            _record(tools, record, item)
    except ReleaseError as error:
        tools.say(f"  Could not see what is live: {error}")


def _still_true(tools: Tools, item: Waiting) -> State:
    """Checks and earlier deploys take long: look again right before `release` moves."""
    state = tools.railway.state()
    tools.gits[item.repo.key].fetch()
    if state.live(item.repo) != item.live:
        raise ReleaseError(f"another version went live meanwhile ({state.live(item.repo)[:9]}): start again")
    return state


def _green(tools: Tools, item: Waiting, fixed: bool) -> Waiting:
    """The item, or the same with a newer commit when a newer merge cancelled this one's checks."""
    for _ in range(5):
        try:
            tools.github.wait_green(item.repo.slug, item.target, tools.say)
            return item
        except Cancelled:
            git = tools.gits[item.repo.key]
            git.fetch()
            if fixed or git.main() == item.target:
                raise
            tools.say(f"  {item.repo.name}: a newer merge cancelled the checks of {item.target[:9]}. Taking the newer one:")
            item = waiting(tools, tools.railway.state(), item.repo)
            show(tools, item)
    raise ReleaseError(f"{item.repo.name}: merges keep cancelling the checks. Stop merging, then start again")


def _finish(tools: Tools, record: dict) -> None:
    if not record["live"]:
        return
    tools.say("\n--- Release notes\n" + records.notes(record))
    if records.comments(record):
        tools.say(f"\nNext: post the comments of `release comments` on the Genos tasks, then "
                  f"`release comments --posted {record['id']}`.")  # fmt: skip


def go(tools: Tools, keys: list[str], to: dict[str, str], *, apply: bool, after_rollback=False,
       skip_checks=False) -> int:  # fmt: skip
    state = tools.railway.state()
    _switched_on(state)
    repos = [r for r in REPOS if not keys or r.key in keys]
    items = []
    with tools.only_me():
        for repo in REPOS:
            tools.gits[repo.key].fetch()
        for repo in repos:
            git = tools.gits[repo.key]
            target = git.commit(sha_arg(to[repo.key])) if repo.key in to else git.main()
            if not git.contains(git.main(), target):
                raise ReleaseError(f"{repo.name}: {target[:9]} is not on main")
            if git.release() == target == state.live(repo):
                behind = [s.name for s in state.of(repo) if not s.live or s.live.commit != target]
                if behind:
                    tools.say(f"{repo.name} is live, but not in: {', '.join(behind)}. Redeploy those in Railway.")
                continue
            _ready(tools, state, repo, target, after_rollback)
            if git.release() == target:
                raise ReleaseError(f"{repo.name}: {target[:9]} was released and is not live. Merge the fix first")
            items.append(waiting(tools, state, repo, target))
        if not items:
            tools.say("Nothing waits: no release.")
            return 0
        for item in items:
            show(tools, item)
        left = [r for r in REPOS if r not in repos and state.live(r) != tools.gits[r.key].main()]
        if left:
            tools.say(f"\nNOT in this release, but waiting: {', '.join(r.name for r in left)}. Is anything above "
                      "of use only together with them?")  # fmt: skip
        if not apply:
            tools.say("\nDry run: nothing changed. To release: the same command with --apply --yes")
            return 0
        tools.say("\nChecks")
        if skip_checks:
            tools.say("  NOT LOOKED AT (--skip-checks)")
        else:
            items = [_green(tools, item, item.repo.key in to) for item in items]
        for repo in REPOS:
            if repo not in [item.repo for item in items]:
                tools.healthy(repo)  # nothing goes out on top of a service that is down
        record = records.new("go", tools.now())
        for at, item in enumerate(items):
            try:
                _ready(tools, _still_true(tools, item), item.repo, item.target, after_rollback)
                _move(tools, item.repo, item.live, item.target)
            except (ReleaseError, KeyboardInterrupt) as error:
                _record_if_live(tools, record, item)
                rest = [i.repo.name for i in items[at + 1 :]]
                tools.say(f"\nSTOPPED at {item.repo.name}: {str(error) or 'interrupted'}")
                tools.say(f"  Live: {', '.join(BY_KEY[k].name for k in record['live']) or 'nothing new'}. "
                          f"Not started: {', '.join(rest) or 'none'}.")  # fmt: skip
                tools.say(f"  Look: railway logs --service {item.repo.service}. Go back: release rollback "
                          f"{item.repo.key} (genos-docs operations/ROLLBACK.md)")  # fmt: skip
                _finish(tools, record)
                return 1
            _record(tools, record, item)
        _finish(tools, record)
    return 0


def hotfix(tools: Tools, key: str, commit: str | None, branch: str | None, *, apply: bool,
           skip_checks=False) -> int:  # fmt: skip
    """One change goes live without the rest: `commit` of main, or a `branch` made from release."""
    state = tools.railway.state()
    _switched_on(state)
    repo, git = BY_KEY[key], tools.gits[key]
    with tools.only_me():
        git.fetch()
        live = state.live(repo)
        if not git.release():
            raise ReleaseError(f"{repo.name} has no branch {RELEASE}")
        if state.busy(repo):
            raise ReleaseError(f"{repo.name}: Railway is deploying now: try again after it")
        if git.release() != live:
            raise ReleaseError(f"{repo.name}: {live[:9]} is live but {RELEASE} is at {git.release()[:9]}: a hotfix "
                               "would bring that version back. Merge the fix and use `go --after-rollback`")  # fmt: skip
        if commit:
            source = git.commit(sha_arg(commit))
            if not git.contains(git.main(), source):
                raise ReleaseError(f"{source[:9]} is not on main: give its branch with --branch")
            if git.contains(live, source):
                raise ReleaseError(f"{source[:9]} is live already")
            branch = f"hotfix-{source[:9]}"
            tip = git.tip(branch)  # there when an earlier try stopped, for example at a red check
            if tip and not git.contains(tip, live):
                raise ReleaseError(f"{repo.name} has an old branch {branch}, made from another version: delete it first")
            tip = tip or git.cherry_pick(source)
            pulls = [p for p in git.waiting(f"{source}^1", source)[0]][-1:]
        else:
            tip = git.tip(branch_arg(branch))
            if not tip:
                raise ReleaseError(f"{repo.name} has no branch {branch} on GitHub: push it first")
            if tip == live or not git.contains(tip, live):
                raise ReleaseError(f"{branch} must start at {RELEASE} and add at least one commit")
            pulls = []
        added = git.git("log", "--reverse", "--format=%h %s", f"{live}..{tip}").splitlines()
        files = git.git("diff", "--name-only", live, tip).splitlines()
        migrations = git.migrations(live, tip)
        tools.say(f"Hotfix for {repo.title} ({repo.name}), on top of {live[:9]}: {len(added)} commit(s), {len(files)} file(s)")
        for line in added:
            tools.say(f"  - {one_line(line)}")
        if migrations:
            tools.say(f"  Database migrations: {', '.join(migrations)}. They must not need one that still waits.")
        if not apply:
            tools.say("\nDry run: nothing changed. To release it: the same command with --apply --yes")
            return 0
        if commit:
            git.push(tip, branch)
        url = tools.github.open_pull(
            repo.slug, branch, f"Bring the hotfix {branch} back to main",
            f"This hotfix goes live alone, from `{RELEASE}`. **Merge it with a merge commit, not a squash:** "
            f"until `{MAIN}` holds these same commits, the next release refuses to start.\n",
        )  # fmt: skip
        number = int(url.rsplit("/", 1)[1])
        tools.say(f"  Pull request that brings it back to main: {url}")
        if repo.key == "api":
            tools.say("  It may start the billed job agent-evals: cancel it unless it is needed.")
        if skip_checks:
            tools.say("  Checks NOT LOOKED AT (--skip-checks)")
        else:
            if tools.github.conflicts(repo.slug, number):
                raise ReleaseError(
                    f"{url} conflicts with main, so GitHub starts no checks. Run the tests of {branch} yourself, then the "
                    f"same command with --skip-checks. To bring it back: a branch from main, merge {branch} into it"
                )
            tools.github.wait_green(repo.slug, tip, tools.say)
        record = records.new("hotfix", tools.now())
        item = Waiting(repo, live, tip, pulls or [Pull(number, f"Hotfix {branch}", branch)], [], migrations)
        try:
            _ready(tools, _still_true(tools, item), repo, tip, False)
            _move(tools, repo, live, tip)
        except (ReleaseError, KeyboardInterrupt) as error:
            _record_if_live(tools, record, item)
            tools.say(f"\nSTOPPED: {str(error) or 'interrupted'}\n  Go back: release rollback {repo.key}")
            _finish(tools, record)
            return 1
        _record(tools, record, item)
        _finish(tools, record)
        tools.say(f"\nNow merge {url} with a merge commit.")
    return 0


def rollback(tools: Tools, key: str, to: str | None, *, jobs: bool, apply: bool) -> int:
    """Back to the version before, with Railway's stored image. Works in both modes."""
    repo, git = BY_KEY[key], tools.gits[key]
    with tools.only_me():
        state = tools.railway.state()
        mode, web = state.mode(), state.web(repo)
        # A crashed version is not live, and is the one to leave.
        leave = web.live or web.newest
        if not leave or not leave.commit:
            raise ReleaseError(f"{repo.service} never had a version: look at Railway")
        live = leave.commit
        if not web.live:
            tools.say(f"{repo.service} is DOWN: its newest version is {leave.status}.")
        if state.busy(repo):
            raise ReleaseError(f"{repo.name}: Railway is deploying now: wait for it, or its end undoes the rollback")
        git.fetch()
        history = tools.railway.history(web)
        # Only what the live version was built on: after a rollback, the version that was left is
        # newer than the live one, and a second rollback must not bring it back.
        before = [d for d in history if d.status in WAS_LIVE and d.commit != live
                  and git.has(d.commit) and git.contains(live, d.commit)]  # fmt: skip
        if to:
            want = sha_arg(to)
            before = [d for d in before if d.commit.startswith(want)]
        chosen = next((d for d in before if d.can_roll_back), None)
        if not chosen:
            raise ReleaseError(
                f"{repo.service}: Railway has no stored version to go back to. Its images are kept for 120 "
                "hours. Revert the pull request instead (genos-docs operations/ROLLBACK.md)"
            )
        pulls, _ = git.waiting(chosen.commit, live)
        stay = git.migrations(chosen.commit, live)
        tools.say(f"{repo.title} ({repo.service}): {live[:9]} -> {chosen.commit[:9]}, deployed {chosen.created[:16]} UTC")
        older = list(dict.fromkeys(d.commit[:9] for d in before if d.can_roll_back and d.commit != chosen.commit))
        if older and not to:
            tools.say(f"  Further back, with --to: {', '.join(older[:4])}")
        for pull in pulls:
            tools.say(f"  - leaves production: #{pull.number} {one_line(pull.title)}")
        tools.say("  The variables go back to that version's values too: if a secret was rotated since, do not do this.")
        if stay:
            tools.say(f"  The database does NOT go back: {', '.join(stay)} stay. Can the older version work with them?")
        others = [s for s in state.of(repo)[1:]]
        if others and not jobs:
            tools.say(f"  {len(others)} scheduled job(s) stay on the new version (--jobs takes them back too).")
        if not apply:
            tools.say("\nDry run: nothing changed. To go back: the same command with --apply --yes")
            return 0
        targets = [(web, chosen)]
        for job in others if jobs else []:
            past = [d for d in tools.railway.history(job) if d.commit == chosen.commit and d.can_roll_back]
            if past:
                targets.append((job, past[0]))
            else:
                tools.say(f"  {job.name} has no stored version of {chosen.commit[:9]}: it stays")
        old = frozenset(d.id for d in history) | {d.id for _, d in targets} | {
            d.id for s in state.of(repo) for d in (s.live, s.newest) if d}  # fmt: skip
        started = time.monotonic()
        for service, deployment in targets:
            tools.railway.roll_back(deployment)
            if service is web:
                # The server first: people wait for it. The jobs can follow.
                tools.railway.wait(repo, chosen.commit, tools.say, only={web.name}, not_these=old)
                tools.healthy(repo)
                tools.say(f"  Back on {chosen.commit[:9]} after {time.monotonic() - started:.0f} s")
        if len(targets) > 1:
            tools.railway.wait(repo, chosen.commit, tools.say, only={s.name for s, _ in targets[1:]}, not_these=old)
        told = records.withdraw(tools.records, repo.key, lambda commit: git.contains(chosen.commit, commit))
        if told:
            tools.say(f"  These tasks were told \"live\" and are not now: {', '.join(told)}. Say so on each.")
        if mode == "on":
            tools.say("\nThe daily release now refuses this repository until someone says --after-rollback.")
        else:
            tools.say(f"\nmain still holds the fault: the next merge to {repo.name} puts it back live. Revert it on main now.")
    return 0
