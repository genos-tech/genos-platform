"""The operator's local record: one audit line per rotation, and what is half-done. No values.

Kept outside every repo, readable by the operator only. The state file holds
fingerprints (a short SHA-256), never a value: after a crash they tell which
key in a ring is the new one.
"""

from __future__ import annotations

import datetime as dt
import getpass
import json
import os
from pathlib import Path

from .errors import RotateError
from .secretstr import scrub


def default_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "genos-rotate"


class Store:
    def __init__(self, root: Path, project: str, environment: str) -> None:
        # By project too: a throwaway project also has an environment called production.
        self.dir = root / project / environment
        self.state_path = self.dir / "state.json"
        self.audit_path = self.dir / "audit.jsonl"

    def _write(self, path: Path, text: str, mode: str) -> None:
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = path if mode == "a" else path.with_suffix(".tmp")
        flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if mode == "a" else os.O_TRUNC)
        with os.fdopen(os.open(target, flags, 0o600), mode) as handle:
            handle.write(scrub(text))
        if target != path:
            os.replace(target, path)

    def audit(self, **fields: object) -> str:
        line = json.dumps(
            {
                "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "operator": getpass.getuser(),
                **fields,
            }
        )
        self._write(self.audit_path, line + "\n", "a")
        return line

    def audit_lines(self) -> list[dict]:
        try:
            raw = self.audit_path.read_text().splitlines()
        except OSError:
            return []
        out = []
        for line in raw:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def last_done(self) -> dict[str, dt.date]:
        done: dict[str, dt.date] = {}
        for entry in self.audit_lines():
            if entry.get("outcome") in ("done", "done_revoke_pending", "done_overlap_open"):
                for name in entry.get("covers", []):
                    done[name] = dt.datetime.fromisoformat(entry["ts"]).date()
        return done

    def state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise RotateError(f"cannot read {self.state_path}: it may hold a half-done rotation") from None

    def get(self, name: str) -> dict:
        return self.state().get(name, {})

    def put(self, name: str, value: dict | None) -> None:
        state = self.state()
        if value is None:
            state.pop(name, None)
        else:
            state[name] = value
        self._write(self.state_path, json.dumps(state, indent=2, sort_keys=True) + "\n", "w")
