"""A secret value that cannot be printed by accident, and the scrubber behind every line of output.

Every value this tool reads, generates or is given becomes a `Secret`. Creating
one registers the value with the scrubber, so even a message that quotes it
(a vendor's error body, a CLI's stderr) comes out as `[secret]`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re

MASK = "[secret]"
_MIN = 6  # shorter strings ("true", "HS256") are switches, and masking them would hide words
_known: set[str] = set()
_PEM_LINE = re.compile(r"-----[A-Z0-9 ]+-----")  # a header line is not secret


def _register(value: str) -> None:
    forms = {value, value.strip(), value.replace("\n", "\\n"), value.strip().replace("\n", "\\n")}
    # A keyring is several secrets in one string, and a PEM is printed line by line.
    for part in re.split(r"\\n|[\n,]", value):
        forms.add(part.strip())
    forms |= {json.dumps(f)[1:-1] for f in forms}  # as a JSON error body would quote it
    for form in list(forms):
        if len(form) >= _MIN:
            forms.add(base64.b64encode(form.encode()).decode())
    _known.update(f for f in forms if len(f) >= _MIN and not _PEM_LINE.fullmatch(f))


def scrub(text: object) -> str:
    out = str(text)
    for value in sorted(_known, key=len, reverse=True):
        if value in out:
            out = out.replace(value, MASK)
    return out


def reset_for_tests() -> None:
    _known.clear()


class Secret:
    """Use `.reveal()` only where the value leaves for its destination."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value
        _register(value)

    def reveal(self) -> str:
        return self._value

    def fp(self) -> str:
        """Short SHA-256 of the exact value: says "same" or "different", nothing else.

        Only used for random keys and vendor keys, which are too long to guess.
        """
        return hashlib.sha256(self._value.encode()).hexdigest()[:12]

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other._value == self._value

    def __hash__(self) -> int:
        return hash(self._value)

    def __bool__(self) -> bool:
        return bool(self._value)

    def __repr__(self) -> str:
        return "<Secret>"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return "<Secret>"


class Plain(Secret):
    """A value that is set like a secret but is not one (a switch, a public key)."""

    __slots__ = ()

    def __init__(self, value: str) -> None:
        self._value = value
