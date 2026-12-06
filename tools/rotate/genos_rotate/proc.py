"""Run other programs. A secret may go in on stdin, never in the arguments."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .errors import RotateError
from .secretstr import Secret, _known, scrub


def run(
    argv: list[str],
    *,
    stdin: bytes | str | None = None,
    timeout: int = 120,
    with_stderr: bool = False,
    cwd: Path | None = None,
) -> str:
    """stdout of `argv`. The output is the caller's to wrap in `Secret` when it holds one."""
    for arg in argv:
        if any(value in arg for value in _known):
            # A bug guard, not an input check: arguments are readable by every user of the machine.
            raise RotateError(f"refused: a secret would be in the arguments of {argv[0]}")
    if shutil.which(argv[0]) is None:
        raise RotateError(f"{argv[0]} is not installed or not on PATH")
    data = stdin.encode() if isinstance(stdin, str) else stdin
    kwargs = {"input": data} if data is not None else {"stdin": subprocess.DEVNULL}
    try:
        done = subprocess.run(argv, capture_output=True, timeout=timeout, check=False, cwd=cwd, **kwargs)
    except subprocess.TimeoutExpired:
        raise RotateError(f"{argv[0]} did not answer in {timeout} s") from None
    if done.returncode != 0:
        detail = scrub(done.stderr.decode(errors="replace").strip())[-600:]
        raise RotateError(f"{argv[0]} failed (exit {done.returncode}): {detail}")
    out = done.stdout.decode(errors="replace")
    return out + "\n" + done.stderr.decode(errors="replace") if with_stderr else out


def run_bytes(argv: list[str], *, stdin: bytes | None = None, timeout: int = 60) -> bytes:
    try:
        done = subprocess.run(
            argv, input=stdin or b"", capture_output=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RotateError(f"{argv[0]} failed: {type(exc).__name__}") from None
    if done.returncode != 0:
        raise RotateError(
            f"{argv[0]} failed (exit {done.returncode}): {scrub(done.stderr.decode(errors='replace'))[-300:]}"
        )
    return done.stdout


def secret_stdin(value: Secret) -> bytes:
    return value.reveal().encode()
