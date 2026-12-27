"""What each run did: release notes for people, and one "live" comment per Genos task."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from .common import BY_KEY, REPOS, ReleaseError, one_line

JAPAN = dt.timezone(dt.timedelta(hours=9), "Japan time")
_ID = re.compile(r"\d{8}-\d{6}-(?:go|hotfix)")


class Records:
    """One JSON file per release under the state folder. They hold no secret."""

    def __init__(self, root: Path):
        self.dir = root / "releases"

    def save(self, record: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{record['id']}.json"
        part = path.with_suffix(".part")
        part.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
        part.replace(path)

    def all(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.dir.glob("*.json"))]

    def unposted(self) -> list[dict]:
        return [r for r in self.all() if not r["posted"] and comments(r)]

    def posted(self, record_id: str) -> None:
        if not _ID.fullmatch(record_id) or not (self.dir / f"{record_id}.json").exists():
            raise ReleaseError(f"no release '{one_line(record_id)}'")
        record = json.loads((self.dir / f"{record_id}.json").read_text(encoding="utf-8"))
        self.save(record | {"posted": True})


def withdraw(store: Records, key: str, still_live) -> list[str]:
    """After a rollback: forget the "live" comments that are not true any more. Returns the tasks
    that were told already."""
    told = []
    for record in store.all():
        part = record["live"].get(key)
        if not part or not part["pulls"] or part.get("withdrawn") or still_live(part["to"]):
            continue
        if record["posted"]:
            told += [task for pull in part["pulls"] for task in pull["tasks"]]
        store.save(record | {"live": record["live"] | {key: part | {"withdrawn": True}}})
    return sorted(set(told))


def new(kind: str, now: dt.datetime) -> dict:
    return {"id": now.astimezone(dt.UTC).strftime("%Y%m%d-%H%M%S-") + kind,
            "at": now.astimezone(JAPAN).strftime("%Y-%m-%d %H:%M"), "live": {}, "posted": False}  # fmt: skip


def entry(slug: str, before: str, commit: str, pulls, tasks: dict[int, dict[str, bool]], migrations) -> dict:
    return {
        "from": before,
        "to": commit,
        "migrations": migrations,
        "pulls": [{"number": p.number, "title": one_line(p.title), "tasks": tasks.get(p.number, {}),
                   "url": f"https://github.com/{slug}/pull/{p.number}"} for p in pulls],
    }  # fmt: skip


def notes(record: dict) -> str:
    lines = [f"Released {record['at']} (Japan time)"]
    for repo in REPOS:
        part = record["live"].get(repo.key)
        if part:
            lines += ["", f"**{repo.title}** ({repo.name} {part['to'][:9]})"]
            lines += [f"- {p['title']} ([{repo.name} #{p['number']}]({p['url']}))" for p in part["pulls"]]
            if part["migrations"]:
                lines.append(f"- Database: {len(part['migrations'])} migration(s), up to {part['migrations'][-1]}")
            if not part["pulls"]:
                lines.append("- No pull request of its own")
    return "\n".join(lines)


def comments(record: dict) -> list[dict]:
    """One comment per task, with links and fixed words only: a title someone wrote stays out."""
    by_task: dict[str, list[tuple[str, bool]]] = {}
    for key, part in record["live"].items():
        if part.get("withdrawn"):
            continue
        for pull in part["pulls"]:
            for task, is_part in pull["tasks"].items():
                link = f"[{BY_KEY[key].name} #{pull['number']}]({pull['url']})"
                by_task.setdefault(task, []).append((link, is_part))
    out = []
    for task, links in sorted(by_task.items()):
        text = f"**Live** since {record['at']} (Japan time): {', '.join(link for link, _ in links)}."
        if all(is_part for _, is_part in links):
            text += " This is one part of the task: its status stays as it is."
        out.append({"task": task, "text": text})
    return out
