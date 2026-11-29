"""Make new secret material. Nothing here touches the disk except a file of public bytes."""

from __future__ import annotations

import base64
import json
import os
import secrets
import tempfile
import time

from .errors import RotateError
from .proc import run_bytes
from .secretstr import Plain, Secret


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def random_token(nbytes: int = 48) -> Secret:
    return Secret(secrets.token_urlsafe(nbytes))


def keyring_key() -> Secret:
    """32 url-safe base64 bytes: both a Fernet key and a blind-index key (RAILWAY_DEPLOY §3.2)."""
    return Secret(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())


def rsa_private_key(bits: int = 3072) -> Secret:
    pem = run_bytes(
        ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", f"rsa_keygen_bits:{bits}"]
    )
    return Secret(pem.decode().strip())


def public_key(private: Secret) -> Plain:
    pem = run_bytes(["openssl", "pkey", "-pubout"], stdin=(private.reveal() + "\n").encode())
    return Plain(pem.decode().strip())


def key_id(public: Plain) -> Plain:
    return Plain(f"k-{public.fp()}")


def vapid_pair() -> tuple[Secret, Plain]:
    """(private, public) in the web-push form `generate_vapid_keys` prints."""
    der = run_bytes(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-outform", "DER"]
    )
    # ECPrivateKey ::= SEQUENCE { INTEGER 1, OCTET STRING (32), [0] curve, [1] BIT STRING (65) }
    marker = der.find(b"\x02\x01\x01\x04\x20")
    private, public = der[marker + 5 : marker + 37], der[-65:]
    if marker < 0 or len(private) != 32 or public[:1] != b"\x04":
        raise RotateError("openssl returned an EC key in a form this tool does not know")
    return Secret(b64url(private)), Plain(b64url(public))


def rs256_jwt(claims: dict, private: Secret, *, header: dict | None = None) -> Secret:
    """A JWT signed by `openssl`. The key goes in on stdin; the temporary file holds public bytes."""
    head = b64url(json.dumps({"alg": "RS256", "typ": "JWT", **(header or {})}).encode())
    body = b64url(json.dumps(claims).encode())
    pem = private.reveal().replace("\\n", "\n").strip() + "\n"
    fd, path = tempfile.mkstemp(prefix="rotate-")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(f"{head}.{body}")
        signature = run_bytes(
            ["openssl", "dgst", "-sha256", "-sign", "/dev/stdin", path], stdin=pem.encode()
        )
    finally:
        os.unlink(path)
    return Secret(f"{head}.{body}.{b64url(signature)}")


def github_app_jwt(app_id: str, private: Secret) -> Secret:
    now = int(time.time())
    return rs256_jwt({"iat": now - 60, "exp": now + 540, "iss": app_id}, private)
