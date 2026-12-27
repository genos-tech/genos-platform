"""The four repositories, in release order, and the small helpers everything uses."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

OWNER = "genos-tech"
MAIN, RELEASE = "main", "release"


class ReleaseError(Exception):
    """A problem the operator can act on. Its text is shown without a traceback."""


@dataclass(frozen=True)
class Repo:
    key: str  # what the operator types
    name: str
    service: str  # the web service; every other service built from this repo is a scheduled job
    health: str
    title: str

    @property
    def slug(self) -> str:
        return f"{OWNER}/{self.name}"


# The order is the point: the database changes first (the api runs its migrations before it goes
# live), then what calls the api, and the web app last.
REPOS = (
    Repo("api", "genos-api", "backend-django", "https://api.genosai.dev/api/v2/health/", "Server"),
    Repo("sockets", "genos-sockets", "backend-flask", "https://app.genosai.dev/health", "Live messages"),
    Repo(
        "collab", "genos-collab", "backend-collab",
        "https://backend-collab-production.up.railway.app/", "Note editing",
    ),
    Repo("web", "genos-frontend", "frontend", "https://genosai.dev/", "Web app"),
)  # fmt: skip
BY_KEY = {repo.key: repo for repo in REPOS}

_SHA = re.compile(r"[0-9a-f]{7,40}")
_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")


def sha_arg(text: str) -> str:
    if not _SHA.fullmatch(text):
        raise ReleaseError(f"'{one_line(text)}' is not a commit: give 7 to 40 characters of its hash")
    return text


def branch_arg(text: str) -> str:
    if not _BRANCH.fullmatch(text) or ".." in text:
        raise ReleaseError(f"'{one_line(text)}' is not a branch name")
    return text


def one_line(text: str, limit: int = 140) -> str:
    """Text a person wrote (a title), made safe to print and to put in Markdown. It is data: it
    cannot move the cursor, start a line, make a link or mention anyone."""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]+", " ", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    text = text.translate(str.maketrans({"[": "(", "]": ")", "`": "'", "<": "(", ">": ")", "|": "/"}))
    text = text.replace("@", "@\u200b").replace("*", "\u2217")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def run(argv: list[str], *, cwd: Path | None = None, timeout: int = 300, ok: tuple[int, ...] = (0,)):
    """Run a program from a list of arguments, never through a shell."""
    try:
        done = subprocess.run(
            argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        raise ReleaseError(f"{argv[0]} is not installed or not on PATH") from None
    except subprocess.TimeoutExpired:
        raise ReleaseError(f"{argv[0]} {argv[1]} did not answer in {timeout} s") from None
    done.stdout = done.stdout.decode(errors="replace")
    done.stderr = done.stderr.decode(errors="replace")
    if done.returncode not in ok:
        raise ReleaseError(f"{argv[0]} {argv[1]} failed: {one_line(done.stderr[-400:], 400)}")
    return done
