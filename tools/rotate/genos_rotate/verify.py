"""One real, free call per vendor: does this key work? Returns None when it does, else why not."""

from __future__ import annotations

import base64
import json
import time

from . import keys
from .errors import RotateError
from .http import Http, error_text
from .secretstr import Secret


def _status(status: int, body: object) -> str | None:
    return None if 200 <= status < 300 else f"HTTP {status}: {error_text(body)}"


def openai(http: Http, key: Secret, info: dict) -> str | None:
    return _status(*http.call("GET", "https://api.openai.com/v1/models", bearer=key))


def anthropic(http: Http, key: Secret, info: dict) -> str | None:
    return _status(
        *http.call(
            "GET",
            "https://api.anthropic.com/v1/models",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
    )


def gemini(http: Http, key: Secret, info: dict) -> str | None:
    return _status(
        *http.call(
            "GET",
            "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
            headers={"x-goog-api-key": key},
        )
    )


def cohere(http: Http, key: Secret, info: dict) -> str | None:
    status, body = http.call("POST", "https://api.cohere.com/v1/check-api-key", bearer=key)
    if status == 200 and isinstance(body, dict) and body.get("valid") is True:
        return None
    return f"HTTP {status}: {error_text(body)}"


def tavily(http: Http, key: Secret, info: dict) -> str | None:
    return _status(*http.call("GET", "https://api.tavily.com/usage", bearer=key))


def giphy(http: Http, key: Secret, info: dict) -> str | None:
    # Giphy takes the key only in the query string.
    return _status(
        *http.call(
            "GET", f"https://api.giphy.com/v1/gifs/trending?limit=1&api_key={key.reveal()}"
        )
    )


def resend(http: Http, key: Secret, info: dict) -> str | None:
    status, body = http.call("GET", "https://api.resend.com/domains", bearer=key)
    if status == 401 and isinstance(body, dict) and body.get("name") == "restricted_api_key":
        return None  # a sending-only key: valid, and what production should hold
    return _status(status, body)


def stripe(http: Http, key: Secret, info: dict) -> str | None:
    status, body = http.call("GET", "https://api.stripe.com/v1/prices?limit=1", bearer=key)
    if status == 403:
        return None  # a restricted key without that permission still authenticated
    return _status(status, body)


def github_app_key(http: Http, key: Secret, info: dict) -> str | None:
    app_id = info.get("GITHUB_APP_ID", "")
    if not app_id:
        return "GITHUB_APP_ID is not readable"
    return _status(
        *http.call("GET", "https://api.github.com/app", bearer=keys.github_app_jwt(app_id, key))
    )


def _github_client(http: Http, key: Secret, client_id: str) -> str | None:
    """Ask about a token that does not exist: 404 = the client secret is right, 401 = it is not."""
    if not client_id:
        return "the client id is not readable"
    status, body = http.call(
        "POST",
        f"https://api.github.com/applications/{client_id}/token",
        basic=(client_id, key),
        json_body={"access_token": "0" * 40},
    )
    return None if status in (404, 422) else f"HTTP {status}: {error_text(body)}"


def github_oauth(http: Http, key: Secret, info: dict) -> str | None:
    return _github_client(http, key, info.get("GITHUB_OAUTH_CLIENT_ID", ""))


def github_app_client(http: Http, key: Secret, info: dict) -> str | None:
    return _github_client(http, key, info.get("GITHUB_APP_CLIENT_ID", ""))


def google_oauth(http: Http, key: Secret, info: dict) -> str | None:
    """Exchange a code that does not exist: `invalid_grant` = the client is right."""
    client_id = info.get("GOOGLE_OAUTH_CLIENT_ID", "")
    if not client_id:
        return "the client id is not readable"
    _, body = http.call(
        "POST",
        "https://oauth2.googleapis.com/token",
        form={
            "grant_type": "authorization_code",
            "code": "rotate-check",
            "client_id": client_id,
            "client_secret": key,
            "redirect_uri": "https://api.genosai.dev/rotate-check",
        },
    )
    error = body.get("error") if isinstance(body, dict) else ""
    # `redirect_uri_mismatch` is also only answered to an authenticated client.
    return None if error in ("invalid_grant", "redirect_uri_mismatch") else f"answer: {error}"


def plugin_repo(http: Http, key: Secret, info: dict) -> str | None:
    return _status(
        *http.call(
            "GET", "https://api.github.com/repos/genos-tech/genos-claude-plugin", bearer=key
        )
    )


def uptime_workflow(http: Http, key: Secret, info: dict) -> str | None:
    """Reads the workflow the token starts. It cannot prove the write permission without a run."""
    return _status(
        *http.call(
            "GET",
            "https://api.github.com/repos/genos-tech/genos-frontend/actions/workflows/uptime.yml",
            bearer=key,
        )
    )


def vertex(http: Http, key: Secret, info: dict, *, attempts: int = 8, pause: float = 5) -> str | None:
    """Sign in as the service account and count tokens (free). A new key needs a minute to work."""
    try:
        account = json.loads(base64.b64decode(key.reveal()))
        private = Secret(account["private_key"])
        email, kid = account["client_email"], account["private_key_id"]
    except (ValueError, KeyError, TypeError):
        return "not a base64 service-account JSON"
    project = info.get("GEMINI_PROJECT") or account.get("project_id", "")
    region = info.get("GEMINI_LOCATION") or "us-central1"
    model = info.get("GEMINI_MODEL", "")
    problem: str | None = "no answer"
    for attempt in range(attempts):
        if attempt:
            time.sleep(pause)
        now = int(time.time())
        assertion = keys.rs256_jwt(
            {
                "iss": email,
                "scope": "https://www.googleapis.com/auth/cloud-platform",
                "aud": "https://oauth2.googleapis.com/token",
                "iat": now,
                "exp": now + 600,
            },
            private,
            header={"kid": kid},
        )
        try:
            status, body = http.call(
                "POST",
                "https://oauth2.googleapis.com/token",
                form={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
        except RotateError as exc:
            problem = str(exc)
            continue
        if status != 200 or not isinstance(body, dict):
            problem = f"sign-in HTTP {status}: {error_text(body)}"
            continue
        token = Secret(body["access_token"])
        if not model:
            return None
        host = "aiplatform.googleapis.com" if region == "global" else f"{region}-aiplatform.googleapis.com"
        status, body = http.call(
            "POST",
            f"https://{host}/v1/projects/{project}/locations/{region}/publishers/google/models/{model}:countTokens",
            bearer=token,
            json_body={"contents": [{"role": "user", "parts": [{"text": "ping"}]}]},
        )
        problem = _status(status, body)
        if problem is None:
            return None
    return problem


CHECKS = {
    "openai": openai,
    "anthropic": anthropic,
    "gemini": gemini,
    "cohere": cohere,
    "tavily": tavily,
    "giphy": giphy,
    "resend": resend,
    "stripe": stripe,
    "github_app_key": github_app_key,
    "github_oauth": github_oauth,
    "github_app_client": github_app_client,
    "google_oauth": google_oauth,
    "plugin_repo": plugin_repo,
    "uptime_workflow": uptime_workflow,
    "vertex": vertex,
}
