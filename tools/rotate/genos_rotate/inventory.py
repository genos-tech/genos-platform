"""Read and update genos-docs `operations/SECRETS_INVENTORY.md`: the list of secrets and dates.

The catalogue (`catalogue.json`) says HOW a secret is rotated; this file says
WHICH secrets exist and WHEN each was last rotated. `rotate check` compares them.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from .errors import RotateError

_DATE = re.compile(r"^(20\d\d-\d\d-\d\d)\b")  # "Unknown (2026-11-24: ...)" is not a rotation
_NAME = re.compile(r"`([^`]+)`")
_CELL_SPLIT = re.compile(r"(?<!\\)\|")


@dataclass
class Row:
    line: int
    names: list[str]
    last: dt.date | None
    raw_last: str
    column: int


def _cells(line: str) -> list[str]:
    return [c.strip() for c in _CELL_SPLIT.split(line.strip().strip("|"))]


def row_names(cell: str) -> list[str]:
    """The secret names a first cell declares. `(clients: ...)`, `(old name: ...)` are aliases."""
    plain = re.sub(r"\([^)]*\)", "", cell)
    return [n for n in _NAME.findall(plain)]


def parse(text: str) -> list[Row]:
    rows: list[Row] = []
    column = None
    for number, line in enumerate(text.splitlines()):
        if not line.lstrip().startswith("|"):
            column = None
            continue
        cells = _cells(line)
        if "Last rotated" in cells:
            column = cells.index("Last rotated")
            continue
        if column is None or set("".join(cells)) <= set("-: ") or len(cells) <= column:
            continue
        names = row_names(cells[0])
        if names:
            found = _DATE.match(cells[column])
            date = dt.date.fromisoformat(found.group(1)) if found else None
            rows.append(Row(number, names, date, cells[column], column))
    return rows


def load(path: Path) -> list[Row]:
    try:
        return parse(path.read_text(encoding="utf-8"))
    except OSError:
        raise RotateError(
            f"cannot read the inventory at {path}. Pass --inventory PATH to genos-docs "
            "operations/SECRETS_INVENTORY.md."
        ) from None


def with_date(text: str, names: set[str], date: dt.date, note: str) -> tuple[str, int]:
    """`text` with Last rotated set on every row that declares one of `names`."""
    lines = text.splitlines(keepends=True)
    changed = 0
    for row in parse(text):
        if not names & set(row.names):
            continue
        raw = lines[row.line]
        ending = raw[len(raw.rstrip("\n")) :]
        # Keep the row's own spacing and escaped pipes: only one cell is replaced.
        parts = _CELL_SPLIT.split(raw.rstrip("\n"))
        offset = 1 if raw.lstrip().startswith("|") else 0
        parts[row.column + offset] = f" {date.isoformat()} ({note}) "
        lines[row.line] = "|".join(parts) + ending
        changed += 1
    return "".join(lines), changed
