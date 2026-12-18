"""Real reference-AS code/PKCE exchanges; no direct-password grant or token files."""

import importlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
import httpx2

from keeptabs.config import MCPSettings, Settings
from tests.security.oidc_helpers import LoginForm


class OAuthClient(Protocol):
    def __enter__(self) -> "OAuthClient": ...
    def __exit__(self, *args: object) -> None: ...
    def create_authorization_url(self, url: str, **kwargs: object) -> tuple[str, str]: ...
    def fetch_token(self, url: str, **kwargs: object) -> dict[str, Any]: ...
    def refresh_token(self, url: str, **kwargs: object) -> dict[str, Any]: ...
    def revoke_token(self, url: str, **kwargs: object) -> httpx2.Response: ...


class OAuthFactory(Protocol):
    def __call__(self, *args: object, **kwargs: object) -> OAuthClient: ...


# Authlib's untyped third-party boundary is explicit, like the application adapter.
OAuth2Client = cast(
    OAuthFactory, importlib.import_module("authlib.integrations.httpx_client").OAuth2Client
)


class ConsentForm(LoginForm):
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "form":
            assert self.action is None
            self.action = dict(attrs).get("action")
        super().handle_starttag(tag, attrs)


def configured(settings: Settings) -> Settings:
    local = json.loads(Path(".context/local/settings.json").read_text())
    return settings.model_copy(update={"mcp": MCPSettings.model_validate(local["mcp"])})


@contextmanager
def live_oauth(
    settings: Settings, client_id: str, scopes: str, account: str = "alice"
) -> Iterator[tuple[OAuthClient, dict[str, Any]]]:
    if settings.mcp is None:
        raise RuntimeError("MCP reference configuration required")
    callback = settings.mcp.public_client_redirects[client_id]
    endpoint = settings.oidc_issuer + "/protocol/openid-connect/"
    credentials = json.loads(Path(".context/local/test-accounts.json").read_text())[account]
    verifier = str(importlib.import_module("authlib.common.security").generate_token(64))
    public_auth_method = "none"  # Registered public-client auth method, not a password.
    with OAuth2Client(
        client_id,
        token_endpoint_auth_method=public_auth_method,
        revocation_endpoint_auth_method="none",
        redirect_uri=callback,
        scope=scopes,
        code_challenge_method="S256",
        verify=settings.tls_context(),
        trust_env=False,
        follow_redirects=False,
        timeout=5,
    ) as oauth:
        url, state = oauth.create_authorization_url(
            endpoint + "auth", code_verifier=verifier, resource=settings.app_origin + "/mcp"
        )
        with httpx.Client(
            verify=settings.tls_context(), trust_env=False, follow_redirects=False, timeout=5
        ) as browser:
            response = browser.get(url)
            assert response.status_code == 200
            form = LoginForm()
            form.feed(response.text)
            assert form.action is not None
            action = urljoin(url, form.action)
            assert urlsplit(action).netloc == urlsplit(settings.oidc_issuer).netloc
            response = browser.post(
                action,
                data={**form.fields, **credentials, "credentialId": ""},
            )
            assert response.status_code == 302
            destination = response.headers["location"]
            if not destination.startswith(callback + "?"):
                assert urlsplit(destination).netloc == urlsplit(settings.oidc_issuer).netloc
                response = browser.get(destination)
                assert response.status_code == 200
                # The reference consent page uses the same form parser's inputs.
                consent = ConsentForm()
                consent.feed(response.text)
                assert consent.action is not None
                action = urljoin(destination, consent.action)
                assert urlsplit(action).netloc == urlsplit(settings.oidc_issuer).netloc
                response = browser.post(action, data={**consent.fields, "accept": "Yes"})
                assert response.status_code == 302
                destination = response.headers["location"]
            assert destination.startswith(callback + "?")
            assert parse_qs(urlsplit(destination).query)["state"] == [state]
        token = oauth.fetch_token(
            endpoint + "token",
            authorization_response=destination,
            state=state,
            code_verifier=verifier,
            resource=settings.app_origin + "/mcp",
        )
        yield oauth, dict(token)
