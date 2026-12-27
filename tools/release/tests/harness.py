"""A made-up production: five git repositories in a folder, and a Railway that deploys them.

Git is real. Railway, GitHub and the health checks are stand-ins: nothing here can reach the real ones.
"""

import contextlib
import io
import itertools
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from genos_release import cli, records, switch
from genos_release import railway as rw
from genos_release.common import REPOS, ReleaseError
from genos_release.engine import Tools
from genos_release.git import Git
from genos_release.github import GitHub

HERE = Path(__file__).resolve().parent
JOBS = {"genos-api": ["schedule-tick", "email-notify"], "genos-collab": ["collab-orphan-sweep"]}
WEB_FILE = "".join(
    f'  const s{i} = service("{r.service}", {{\n    source: github("{r.slug}", {{ branch: "main", checkSuites: false }}),\n  }});\n'
    for i, r in enumerate(REPOS)
)
JOB_FILE = "".join(
    f'  const {job.replace("-", "_")} = service("{job}", {{\n'
    f'    source: github("genos-tech/{repo}", {{ branch: "main", checkSuites: false, rootDirectory: "/" }}),\n  }});\n'
    for repo, jobs in JOBS.items() for job in jobs
)  # fmt: skip


def git(cwd, *args):
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
    }  # fmt: skip
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


class Checkout:
    """A person's checkout of one made-up repository."""

    def __init__(self, root: Path, name: str):
        self.name, self.remote, self.path = name, root / f"{name}.git", root / "people" / name
        git(root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        git(root, "config", "--file", str(self.remote / "config"), "uploadpack.allowFilter", "true")
        self.path.mkdir(parents=True)
        git(self.path, "init", "-q", "-b", "main")
        git(self.path, "remote", "add", "origin", str(self.remote))
        self.write({"README.md": "start\n"}, "Start")
        git(self.path, "push", "-q", "origin", "main")

    def write(self, files: dict, message: str) -> str:
        for name, text in files.items():
            (self.path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.path / name).write_text(text)
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "-m", message)
        return git(self.path, "rev-parse", "HEAD")

    def merge(self, number: int, files: dict, title="A change", branch="a-change", squash=False) -> str:
        """Merge a pull request the way GitHub does, and push main."""
        git(self.path, "checkout", "-q", "-B", branch, "main")
        self.write(files, "work")
        git(self.path, "checkout", "-q", "main")
        if squash:
            git(self.path, "merge", "-q", "--squash", branch)
            git(self.path, "commit", "-q", "-m", f"{title} (#{number})")
        else:
            git(self.path, "merge", "-q", "--no-ff", branch, "-m",
                f"Merge pull request #{number} from genos-tech/{branch}", "-m", title)  # fmt: skip
        git(self.path, "push", "-q", "origin", "main")
        return git(self.path, "rev-parse", "HEAD")

    def merge_remote(self, number: int, branch: str) -> None:
        """Press "Merge" on a pull request whose branch is on GitHub."""
        git(self.path, "fetch", "-q", "origin")
        git(self.path, "merge", "-q", "--no-ff", f"origin/{branch}", "-m",
            f"Merge pull request #{number} from genos-tech/{branch}", "-m", "Bring it back")  # fmt: skip
        git(self.path, "push", "-q", "origin", "main")

    def tip(self, branch="main") -> str | None:
        done = subprocess.run(["git", "--git-dir", str(self.remote), "rev-parse", "-q", "--verify", branch],
                              capture_output=True, text=True)  # fmt: skip
        return done.stdout.strip() or None


class FakeRailway(rw.Railway):
    """Deploys whatever the followed branch points at. One deployment moves one step per look."""

    def __init__(self, people: dict[str, Checkout]):
        super().__init__("project", "production", poll=0, timeout=5)
        self.start_timeout, self.env_id, self.people = 0.3, "env", people
        self.fail: dict[str, str] = {}  # service -> status its next deployment ends in
        self.ignore_pushes = False
        self.steps = ["BUILDING", "DEPLOYING", "SUCCESS"]
        self.count = itertools.count(1)
        self.rolled: list[str] = []
        self.services = {}
        for repo in REPOS:
            for name in [repo.service, *JOBS.get(repo.name, [])]:
                self.services[name] = {"repo": repo.slug, "branch": "main", "seen": None, "list": []}
        self.services["opensearch"] = {"repo": "genos-tech/genos-platform", "branch": "main", "seen": None, "list": []}
        self.settle()

    def _start(self, service: dict, name: str, commit: str, **extra) -> None:
        n = next(self.count)
        service["list"].insert(0, {
            "id": f"d{n}", "status": "QUEUED", "createdAt": f"2026-12-27T00:{n // 60:02}:{n % 60:02}.000Z",
            "canRollback": False, "end": self.fail.pop(name, "SUCCESS"), "step": 0,
            "meta": {"commitHash": commit, "branch": service["branch"]}, **extra})  # fmt: skip

    def _advance(self) -> None:
        for name, service in self.services.items():
            tip = self.people[service["repo"].split("/")[1]].tip(service["branch"])
            if tip and tip != service["seen"] and not self.ignore_pushes:
                service["seen"] = tip
                if not service["list"] or service["list"][0]["meta"]["commitHash"] != tip:
                    self._start(service, name, tip)
                    continue
            newest = service["list"][0] if service["list"] else None
            if newest and newest["status"] in rw.BUSY:
                newest["status"] = self.steps[newest["step"]]
                newest["step"] += 1
                if newest["status"] == "SUCCESS":
                    newest["status"], newest["canRollback"] = newest["end"], True
                    if newest["end"] == "SUCCESS":
                        for old in service["list"][1:]:
                            old["status"] = "REMOVED" if old["status"] == "SUCCESS" else old["status"]

    def settle(self) -> None:
        for _ in range(6):
            self._advance()

    def commit(self, name: str) -> str:
        return next(d for d in self.services[name]["list"] if d["status"] == "SUCCESS")["meta"]["commitHash"]

    def connect(self):
        pass

    def _api(self, document, variables):
        if document == rw.Q_STATE:
            self._advance()
            triggers = [{"node": {"serviceId": n, "repository": s["repo"], "branch": s["branch"]}}
                        for n, s in self.services.items() if s["branch"]]  # fmt: skip
            crons = {j for jobs in JOBS.values() for j in jobs}
            nodes = [{"node": {
                "serviceId": n, "serviceName": n, "cronSchedule": "* * * * *" if n in crons else None,
                "source": {"repo": s["repo"]}, "latestDeployment": s["list"][0] if s["list"] else None,
                "activeDeployments": [d for d in s["list"] if d["status"] in rw.BUSY | {"SUCCESS"}],
            }} for n, s in self.services.items()]  # fmt: skip
            nodes.append({"node": {"serviceId": "pg", "serviceName": "Postgres", "cronSchedule": None,
                                   "source": {"repo": None}, "latestDeployment": None, "activeDeployments": []}})  # fmt: skip
            return {"environment": {"deploymentTriggers": {"edges": triggers}, "serviceInstances": {"edges": nodes}}}
        if document == rw.Q_HISTORY:
            deployments = self.services[variables["input"]["serviceId"]]["list"]
            return {"deployments": {"edges": [{"node": d} for d in deployments]}}
        if document == rw.M_ROLLBACK:
            for name, service in self.services.items():
                for d in service["list"]:
                    if d["id"] == variables["id"]:
                        assert d["canRollback"]
                        self.rolled.append(name)
                        self._start(service, name, d["meta"]["commitHash"])
                        return {"deploymentRollback": True}
        raise AssertionError("a query the fake does not know")


class FakeGitHub(GitHub):
    def __init__(self):
        super().__init__(poll=0, timeout=0.2)
        self.texts: dict[tuple[str, int], tuple[str, str, str]] = {}
        self.checks: dict[str, str] = {}  # commit -> conclusion or "pending"; the default is success
        self.missing: set[str] = set()  # commits whose main check is not there yet
        self.issues: set[tuple[str, int]] = set()
        self.rules: list[str] = []
        self.opened: list[dict] = []
        self.calls: list[tuple] = []
        self.broken = self.conflict = self.no_pulls = False

    def api(self, *args, ok=(0,)):
        self.calls.append(args)
        path = args[2] if args[0] == "-X" else args[0]
        fields = dict(a.split("=", 1) for a in args if "=" in a and not a.startswith("repos/"))
        if path == "graphql":
            if self.broken:
                return {"data": None}
            name = re.search(r'name: "([\w-]+)"', fields["query"])[1]
            out = {}
            for n in map(int, re.findall(r"number: (\d+)", fields["query"])):
                text = self.texts.get((name, n))
                if (name, n) in self.issues and 1 not in ok:
                    raise ReleaseError("gh api failed: Could not resolve to a PullRequest")
                out[f"p{n}"] = text and dict(zip(("headRefName", "title", "body"), text, strict=True))
            return {"data": {"repository": out}}
        if path.endswith("/rules/branches/main"):
            checks = [{"context": "tests"}, {"context": "quick"}, {"context": "migration-leaf"}]
            return [{"type": "deletion"}, {"type": "required_status_checks", "parameters": {"required_status_checks": checks}}]
        if "/check-runs" in path:
            result = self.checks.get(path.split("/")[4], "success")
            status = "in_progress" if result == "pending" else "completed"
            if path.split("/")[4] in self.missing:
                return {"check_runs": [{"name": "quick", "status": "completed", "conclusion": "success"},
                                       {"name": "tests shard 1", "status": "in_progress", "conclusion": None}]}  # fmt: skip
            return {"check_runs": [{"name": "quick", "status": "completed", "conclusion": "success"}, {"name": "tests", "status": status, "conclusion": result},
                                   {"name": "lint (report-only)", "status": "completed", "conclusion": "failure"}]}  # fmt: skip
        if path.endswith("/status"):
            return {"statuses": []}
        if path.endswith("/rulesets"):
            slug = path.split("/")[2]
            if args[0] == "-X":
                self.rules.append(slug)
                return {}
            return [{"name": "release-branch-rule"}] if slug in self.rules else []
        if "/pulls?" in path:
            head = path.rsplit(":", 1)[1]
            return [p for p in self.opened if p["head"] == head and f"/{p['repo']}/" in path]
        if re.search(r"/pulls/\d+$", path):
            return {"mergeable": not self.conflict}
        if path.endswith("/pulls"):
            if self.no_pulls:
                raise ReleaseError("gh api failed")
            repo = path.split("/")[2]
            pull = {"repo": repo, **fields, "html_url": f"https://github.com/genos-tech/{repo}/pull/{900 + len(self.opened)}"}
            self.opened.append(pull)
            return pull
        raise AssertionError(path)


class FakeIac(switch.Iac):
    """Reads the edited file the way Railway would: which branch each service asks for."""

    extra: list[dict] = []
    applied: list[str] = []
    railway: FakeRailway = None

    def _wanted(self, folder):
        text = (folder / switch.FILE).read_text()
        return dict(re.findall(r'service\("([\w-]+)", \{\s*source: github\("[^"]+", \{ branch: "(\w+)"', text))

    def prepare(self, folder):
        pass

    def close(self, folder):
        pass

    def plan(self, folder):
        changes = [{"kind": "resource.update", "severity": "safe", "summary": f"Update {n} source.branch",
                    "details": [f'source.branch (null → "{b}")']}
                   for n, b in self._wanted(folder).items() if self.railway.services[n]["branch"] != b]  # fmt: skip
        return {"ok": True, "changeSet": {"changes": changes + self.extra}}

    def apply(self, folder):
        self.applied.append(folder.name)
        for name, branch in self._wanted(folder).items():
            service = self.railway.services[name]
            service["branch"], service["seen"] = branch, None


class ReleaseTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="genos-release-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com"}  # fmt: skip
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k) if v is None else os.environ.update({k: v}) for k, v in old.items()])
        names = [r.name for r in REPOS] + ["genos-platform"]
        self.people = {n: Checkout(self.root, n) for n in names}
        self.api, self.sockets, self.collab, self.web, self.platform = (self.people[n] for n in names)
        self.platform.write({switch.FILE: WEB_FILE}, "Railway file")
        self.api.write({switch.FILE: JOB_FILE}, "Railway file")
        for p in (self.platform, self.api):
            git(p.path, "push", "-q", "origin", "main")
        self.railway, self.github = FakeRailway(self.people), FakeGitHub()
        self.down: set[str] = set()
        self.iac = type("Iac", (FakeIac,), {"railway": self.railway, "extra": [], "applied": []})
        state = self.root / "state"
        self._state, cli.STATE = cli.STATE, state
        self.addCleanup(lambda: setattr(cli, "STATE", self._state))
        self.records = records.Records(state)

    def make(self, project):
        gits = {r.key: Git(r.slug, str(self.people[r.name].remote), cli.STATE / "repos") for r in REPOS}
        return Tools(self.railway, self.github, gits, cli.STATE, probe=lambda url: url not in self.down,
                     probe_poll=0, probe_timeout=0.1)  # fmt: skip

    def run_it(self, *argv) -> int:
        """One command. Its output, errors included, is `self.text`."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(argv), make=self.make, iac=self.iac)
        self.text = out.getvalue()
        return code

    def do(self, *argv) -> int:
        return self.run_it(*argv, "--apply", "--yes")

    def turn_on(self) -> None:
        self.assertEqual(self.do("switch", "on"), 0, self.text)
        for p in self.people.values():  # the file pull requests are merged the same day
            for pull in self.github.opened:
                if pull["repo"] == p.name:
                    p.merge_remote(900, pull["head"])
        # Not in this story: what waits is what each test merges.
        self.railway.settle()
        self.assertEqual(self.do("go"), 0, self.text)
        self.github.opened.clear()

    def remotes(self) -> dict:
        return {n: git(p.remote, "for-each-ref") for n, p in self.people.items()}
