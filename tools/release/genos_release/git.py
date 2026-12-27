"""Git, on the tool's own bare copies: the operator's checkouts are never read or changed."""

from __future__ import annotations

import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .common import MAIN, RELEASE, ReleaseError, run

_MERGE = re.compile(r"Merge pull request #(\d+) from [^/:\s]+[/:](\S+)")
_SQUASH = re.compile(r"(.*) \(#(\d+)\)")
_MIGRATION = re.compile(r"(?:^|/)migrations/\d{4}_\w+\.py$")
_PICKED = re.compile(r"\(cherry picked from commit ([0-9a-f]{40})\)")


@dataclass
class Pull:
    number: int
    title: str
    branch: str = ""


class Git:
    """One repository."""

    def __init__(self, slug: str, remote: str, root: Path):
        self.slug, self.remote = slug, remote
        self.dir = root / (slug.split("/")[1] + ".git")

    def git(self, *args: str, **kwargs) -> str:
        return run(["git", "--git-dir", str(self.dir), *args], **kwargs).stdout.strip()

    def fetch(self) -> None:
        if not self.dir.exists():
            self.dir.mkdir(parents=True)
            self.git("init", "--bare", "-q")
            self.git("remote", "add", "origin", self.remote)
            # File contents come only when needed: genos-frontend is large.
            self.git("config", "remote.origin.promisor", "true")
            self.git("config", "remote.origin.partialclonefilter", "blob:none")
        self.git("fetch", "-q", "--prune", "--no-tags", "origin", "+refs/heads/*:refs/remotes/origin/*",
                 timeout=900)  # fmt: skip

    def tip(self, branch: str) -> str | None:
        ref = f"refs/remotes/origin/{branch}"
        done = run(["git", "--git-dir", str(self.dir), "rev-parse", "-q", "--verify", ref], ok=(0, 1))
        return done.stdout.strip() or None

    def main(self) -> str:
        tip = self.tip(MAIN)
        if not tip:
            raise ReleaseError(f"{self.slug} has no branch {MAIN}")
        return tip

    def release(self) -> str | None:
        return self.tip(RELEASE)

    def commit(self, sha: str) -> str:
        done = run(
            ["git", "--git-dir", str(self.dir), "rev-parse", "-q", "--verify", f"{sha}^{{commit}}"],
            ok=(0, 1, 128),
        )
        if done.returncode:
            raise ReleaseError(f"{self.slug} has no commit {sha}")
        return done.stdout.strip()

    def has(self, sha: str) -> bool:
        args = ["git", "--git-dir", str(self.dir), "cat-file", "-e", f"{sha}^{{commit}}"]
        return bool(sha) and run(args, ok=(0, 1, 128)).returncode == 0

    def contains(self, tip: str, commit: str) -> bool:
        args = ["git", "--git-dir", str(self.dir), "merge-base", "--is-ancestor", commit, tip]
        return run(args, ok=(0, 1)).returncode == 0

    def waiting(self, live: str, target: str) -> tuple[list[Pull], list[str]]:
        """Merged pull requests in `target` that are not in `live`, oldest first, and the commits
        that came without one. A pull request merged into another one's branch counts too."""
        hotfixed = set(_PICKED.findall(self.git("log", "-n", "500", "--grep=cherry picked from",
                                                "--format=%B", live)))  # fmt: skip
        pulls, bare = {}, []
        first = set(self.git("rev-list", "--first-parent", f"{live}..{target}").split())
        out = self.git("log", "--reverse", "--format=%H%x00%P%x00%s%x00%b%x00", f"{live}..{target}")
        # A commit message cannot hold a NUL, so nobody's text can shift the fields.
        fields = out.split("\0")
        records = [(sha.strip(), *rest) for sha, *rest in zip(*[iter(fields)] * 4, strict=False)]
        new = {record[0] for record in records}
        for sha, parents, subject, body in records:
            merge, squash = _MERGE.fullmatch(subject), _SQUASH.fullmatch(subject)
            if sha in hotfixed or (merge and not new & set(parents.split()[1:])):
                continue  # live already: a hotfix, or the pull request that brought one back
            if merge:
                title = next((line for line in body.splitlines() if line.strip()), merge[2])
                pulls[int(merge[1])] = Pull(int(merge[1]), title, merge[2])
            elif squash and sha in first:
                pulls[int(squash[2])] = Pull(int(squash[2]), squash[1])
            elif sha in first:
                bare.append(f"{sha[:9]} {subject}")
        return list(pulls.values()), bare

    def migrations(self, live: str, target: str) -> list[str]:
        out = self.git("diff", "--name-only", "--no-renames", "--diff-filter=A", live, target)
        return sorted(p.rsplit("/", 1)[1][:-3] for p in out.splitlines() if _MIGRATION.search(p))

    def push(self, commit: str, branch: str) -> None:
        """Never forced: git itself refuses anything but a step forward."""
        self.git("push", "-q", "origin", f"{commit}:refs/heads/{branch}", timeout=300)
        self.git("update-ref", f"refs/remotes/origin/{branch}", commit)

    @contextmanager
    def worktree(self, commit: str, near: Path | None = None):
        with tempfile.TemporaryDirectory(prefix=".genos-release-", dir=near) as tmp:
            path = Path(tmp) / self.slug.split("/")[1]
            self.git("worktree", "add", "-q", "--detach", str(path), commit)
            try:
                yield path
            finally:
                self.git("worktree", "remove", "--force", str(path))

    def cherry_pick(self, commit: str) -> str:
        """The new commit on top of `release`. Nothing is pushed."""
        parents = self.git("rev-list", "--parents", "-n", "1", commit).split()[1:]
        with self.worktree(self.release()) as path:
            pick = ["git", "cherry-pick", "-x", *(["-m", "1"] if len(parents) > 1 else []), commit]
            if run(pick, cwd=path, ok=(0, 1)).returncode:
                raise ReleaseError(
                    f"{commit[:9]} does not fit on what is live: it needs something that waits. Release "
                    "everything (`go`), or make a branch from `release` by hand and use --branch"
                )
            return run(["git", "rev-parse", "HEAD"], cwd=path).stdout.strip()
