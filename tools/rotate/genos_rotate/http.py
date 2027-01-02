"""Vendor HTTP calls. Returns (status, parsed body); never raises with a secret in the text."""

from __future__ import annotations

import base64
import http.client
import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request

from .errors import RotateError
from .secretstr import Secret, scrub

# Where macOS and Linux keep their certificates, for a Python that came without its own
# (python.org's on a Mac before "Install Certificates.command").
SYSTEM_CA_FILES = [
    "/etc/ssl/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
]


def tls_context() -> ssl.SSLContext:
    """Python's own certificates, and the system's when it has none. Verification stays on."""
    context = ssl.create_default_context()
    # An operator who names certificates in the environment has chosen what to trust: add nothing.
    chosen = os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR")
    if not chosen and not context.cert_store_stats()["x509_ca"]:
        for path in SYSTEM_CA_FILES:
            try:
                context.load_verify_locations(cafile=path)
                break
            except (OSError, ssl.SSLError):
                continue
    return context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """An Authorization header must never follow a redirect to another host."""

    def redirect_request(self, *args, **kwargs):  # noqa: D102
        return None


class Http:
    def __init__(self, bases: dict[str, str] | None = None, timeout: int = 20) -> None:
        # `bases` replaces a vendor's origin with a local fake (tests only; see cli.py).
        self.bases = bases or {}
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            _NoRedirect, urllib.request.HTTPSHandler(context=tls_context())
        )

    def call(
        self,
        method: str,
        url: str,
        *,
        bearer: Secret | None = None,
        headers: dict[str, str | Secret] | None = None,
        basic: tuple[str, Secret] | None = None,
        json_body: dict | None = None,
        form: dict[str, str | Secret] | None = None,
    ) -> tuple[int, object]:
        for origin, fake in self.bases.items():
            if url.startswith(origin):
                url = fake + url[len(origin) :]
        head = {"User-Agent": "genos-rotate", "Accept": "application/json"}
        for key, value in (headers or {}).items():
            head[key] = value.reveal() if isinstance(value, Secret) else value
        if bearer is not None:
            head["Authorization"] = f"Bearer {bearer.reveal()}"
        if basic is not None:
            pair = f"{basic[0]}:{basic[1].reveal()}".encode()
            head["Authorization"] = "Basic " + base64.b64encode(pair).decode()
        data = None
        if json_body is not None:
            data = json.dumps(
                {k: v.reveal() if isinstance(v, Secret) else v for k, v in json_body.items()}
            ).encode()
            head["Content-Type"] = "application/json"
        elif form is not None:
            data = urllib.parse.urlencode(
                {k: v.reveal() if isinstance(v, Secret) else v for k, v in form.items()}
            ).encode()
        try:
            request = urllib.request.Request(url, data=data, headers=head, method=method)
            with self._opener.open(request, timeout=self.timeout) as response:
                return response.status, _parse(response.read())
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except (OSError, http.client.HTTPException):  # the status came; the body was cut off
                raw = b""
            return exc.code, _parse(raw)
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
            host = urllib.parse.urlsplit(url).netloc
            raise RotateError(f"could not reach {host}: {_reason(exc)}") from None


def _reason(exc: BaseException) -> str:
    """The class and why: `URLError: CERTIFICATE_VERIFY_FAILED`, not only `URLError`.

    Never the request or its headers: only the library's own reason text, scrubbed.
    """
    inner = getattr(exc, "reason", None) or exc
    why = getattr(inner, "verify_message", None) or getattr(inner, "reason", None) or str(inner)
    # "unable to get local issuer certificate" alone does not say which kind of fault it is.
    if isinstance(inner, ssl.SSLCertVerificationError) and "CERTIFICATE_VERIFY_FAILED" not in str(why):
        why = f"CERTIFICATE_VERIFY_FAILED, {why}"
    text = scrub(" ".join(str(why).split()))[:120]
    name = type(exc).__name__
    return f"{name}: {text}" if text and text != name else name


def _parse(raw: bytes) -> object:
    try:
        return json.loads(raw.decode() or "null")
    except ValueError:
        return raw.decode(errors="replace")


def error_text(body: object) -> str:
    """A vendor's error, short and scrubbed. Never the raw body of a success."""
    if isinstance(body, dict):
        error = body.get("error", body)
        if isinstance(error, dict):
            body = error.get("message") or error.get("status") or error.get("code") or ""
        else:
            body = body.get("message") or error
    return scrub(str(body))[:200]
