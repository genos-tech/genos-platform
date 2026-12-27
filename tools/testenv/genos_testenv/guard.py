"""Refuses a test environment that shares a value with production.

Only keyed hashes are compared. The key is random, lives in this process and is thrown away with it,
so a hash is of no use to anyone. No value and no hash is ever printed, logged or written to disk.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from genos_rotate.errors import RotateError as Stop

from .plan import REFERENCE, SWITCH, Service, plain

_KEY = secrets.token_bytes(32)


def _hash(text: str) -> bytes:
    return hmac.new(_KEY, text.encode(), hashlib.sha256).digest()


def pieces(value: str) -> set[str]:
    """A value and its parts: a ring of keys is several secrets, and a URL holds a password."""
    parts = {value.strip()} | {p.strip() for p in value.split(",")}
    parts |= set(re.findall(r"://[^:/@\s]*:([^@\s]+)@", value))
    parts.add(value.replace("\\n", "\n").strip())
    return {p for p in parts if p and not SWITCH.fullmatch(p)}


def hashes(values) -> set[bytes]:
    return {_hash(piece) for value in values for piece in pieces(value)}


def same_as_production(ours: dict[str, dict[str, str]], production: set[bytes]) -> list[str]:
    """The names ("service: NAME") whose value, or a part of it, production has too."""
    if not production:
        raise Stop("production's values could not be read, so nothing was compared")
    return sorted(
        f"{service}: {name}"
        for service, values in ours.items()
        for name, value in values.items()
        if hashes([value]) & production
    )


# Written in this repository for everyone to read, and production may well have the same: commands, a
# script, a folder, Java's memory, the port. Not somebody's value.
PUBLIC_NAMES = {"TESTENV_RUN", "ONE_ADDRESS_JS", "FIRST_INDEX_PY", "PGDATA", "OPENSEARCH_JAVA_OPTS", "PORT", "STOP_AT"}


def comparable(services: list[Service]) -> dict[str, dict[str, str]]:
    """What must differ from production. A pure reference is left out here: it is filled in from the
    test project, and the filled-in value is compared before anything starts (`railway.rendered`)."""
    return {
        s.name: {n: plain(v) for n, v in s.values.items() if n not in PUBLIC_NAMES and not REFERENCE.search(plain(v))}
        for s in services
    }


def refuse_if_shared(ours: dict[str, dict[str, str]], production: set[bytes]) -> None:
    shared = same_as_production(ours, production)
    if shared:
        raise Stop("same value as production, so nothing starts: " + ", ".join(shared))
