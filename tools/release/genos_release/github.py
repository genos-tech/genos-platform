"""GitHub, through the operator's `gh` login. What people wrote there is data: it is matched for
task ids and shown as one clean line, and never run or followed."""

from __future__ import annotations

import json
import re
import tempfile
import time

from .common import MAIN, RELEASE, ReleaseError, run
from .git import Pull

# The task id is in the branch, in the title, or on a "Part of" line. An id anywhere else in the
# text is only a mention.
_TASK = re.compile(r"\bMIP-\d+\b", re.I)
_TASK_LINE = re.compile(r"^\W*(?:part of|closes|fixes|resolves)\b.*", re.I)
_GOOD = {"success", "neutral", "skipped"}
RULE = {
    "name": "release-branch-rule",
    "target": "branch",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": [f"refs/heads/{RELEASE}"], "exclude": []}},
    "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}],
}


class GitHub:
    def __init__(self, *, poll: float = 20, timeout: int = 2400):
        self.poll, self.timeout = poll, timeout

    def api(self, *args: str):
        out = run(["gh", "api", *args], timeout=60).stdout
        try:
            return json.loads(out) if out.strip() else None
        except ValueError:
            raise ReleaseError("gh api returned something that is not JSON") from None

    # ---- pull requests
    def tasks(self, slug: str, pulls: list[Pull]) -> dict[int, dict[str, bool]]:
        """For each pull request, its Genos tasks; True = it is only a part of that task."""
        owner, name = slug.split("/")
        texts: dict[int, tuple[str, str, str]] = {p.number: (p.branch, p.title, "") for p in pulls}
        for at in range(0, len(pulls), 40):
            fields = " ".join(
                f"p{p.number}: pullRequest(number: {p.number}) {{ headRefName title body }}"
                for p in pulls[at : at + 40]
            )
            query = f'query {{ repository(owner: "{owner}", name: "{name}") {{ {fields} }} }}'
            answer = self.api("graphql", "-f", f"query={query}")["data"]["repository"]
            for alias, pull in answer.items():
                if pull:
                    texts[int(alias[1:])] = (pull["headRefName"], pull["title"], pull["body"] or "")
        found = {}
        for number, (branch, title, body) in texts.items():
            part_of = {t.upper() for line in body.splitlines() if _TASK_LINE.match(line)
                       and "part of" in line.lower() for t in _TASK.findall(line)}  # fmt: skip
            lines = [branch, title, *(line for line in body.splitlines() if _TASK_LINE.match(line))]
            ids = {t.upper() for line in lines for t in _TASK.findall(line)}
            found[number] = {t: t in part_of for t in sorted(ids)}
        return found

    def open_pull(self, slug: str, branch: str, title: str, body: str) -> str:
        """Open a pull request to `main`, or find the one that is open for this branch."""
        found = self.api(f"repos/{slug}/pulls?state=open&base={MAIN}&head={slug.split('/')[0]}:{branch}")
        if found:
            return found[0]["html_url"]
        return self.api(f"repos/{slug}/pulls", "-f", f"title={title}", "-f", f"head={branch}",
                        "-f", f"base={MAIN}", "-f", f"body={body}")["html_url"]  # fmt: skip

    # ---- checks
    def required(self, slug: str) -> list[str]:
        """The checks `main`'s branch rule asks for: read, not kept in a list here."""
        rules = self.api(f"repos/{slug}/rules/branches/{MAIN}")
        return [check["context"] for rule in rules if rule["type"] == "required_status_checks"
                for check in rule["parameters"]["required_status_checks"]]  # fmt: skip

    def _results(self, slug: str, commit: str) -> dict[str, str]:
        runs = self.api(f"repos/{slug}/commits/{commit}/check-runs?per_page=100&filter=latest")["check_runs"]
        statuses = self.api(f"repos/{slug}/commits/{commit}/status")["statuses"]
        found = {s["context"]: s["state"] for s in statuses}
        for r in runs:
            found[r["name"]] = r["conclusion"] if r["status"] == "completed" else "pending"
        return found

    def wait_green(self, slug: str, commit: str, say) -> None:
        """The required checks of this commit. Waits for the running ones, stops at a red one."""
        required, told, deadline = self.required(slug), False, time.monotonic() + self.timeout
        while True:
            results = {k: v for k, v in self._results(slug, commit).items() if k in required}
            red = sorted(k for k, v in results.items() if v not in _GOOD | {"pending"})
            if red:
                raise ReleaseError(f"{slug} {commit[:9]} is not green: {', '.join(red)}")
            running = sorted(k for k, v in results.items() if v == "pending")
            if results and not running:
                missing = [k for k in required if k not in results]
                # Some required checks run on the pull request only (migration-leaf, CodeQL's own).
                note = f" (only on the pull request: {', '.join(missing)})" if missing else ""
                say(f"  {slug} {commit[:9]}: checks are green{note}")
                return
            if time.monotonic() > deadline:
                raise ReleaseError(f"{slug} {commit[:9]}: checks did not finish: {', '.join(running) or 'none started'}")
            if not told:
                say(f"  {slug} {commit[:9]}: waiting for its checks")
                told = True
            time.sleep(self.poll)

    # ---- the switch
    def has_rule(self, slug: str) -> bool:
        return any(r["name"] == RULE["name"] for r in self.api(f"repos/{slug}/rulesets"))

    def add_rule(self, slug: str) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json") as body:
            json.dump(RULE, body)
            body.flush()
            self.api("-X", "POST", f"repos/{slug}/rulesets", "--input", body.name)
