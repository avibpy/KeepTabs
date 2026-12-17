"""Drive real Keycloak HTML login without password/direct-grant shortcuts."""

import json
from contextlib import nullcontext
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi.testclient import TestClient

from keeptabs.config import Settings


class LoginForm(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.action: str | None = None
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "form" and attributes.get("id") == "kc-form-login":
            self.action = attributes.get("action")
        if tag == "input" and attributes.get("name"):
            self.fields[str(attributes["name"])] = str(attributes.get("value") or "")


def begin_login(client: TestClient, settings: Settings) -> str:
    response = client.get("/api/preflight")
    assert response.status_code == 200
    response = client.post(
        "/auth/login",
        headers={"Origin": settings.app_origin, "X-CSRF-Token": response.json()["csrf_token"]},
    )
    assert response.status_code == 200
    return str(response.json()["authorization_url"])


def authorize(
    url: str, settings: Settings, account: str = "alice", *, provider: httpx.Client | None = None
) -> str:
    credentials = json.loads(Path(".context/local/test-accounts.json").read_text())[account]
    with (
        nullcontext(provider)
        if provider
        else httpx.Client(verify=settings.tls_context(), trust_env=False, follow_redirects=False)
    ) as agent:
        response = agent.get(url)
        assert response.status_code == 200
        form = LoginForm()
        form.feed(response.text)
        assert form.action is not None
        action = urljoin(url, form.action)
        assert urlsplit(action).netloc == urlsplit(settings.oidc_issuer).netloc
        fields = {
            **form.fields,
            "username": credentials["username"],
            "password": credentials["password"],
            "credentialId": "",
        }
        response = agent.post(action, data=fields)
        assert response.status_code == 302
        location = response.headers["location"]
        assert location.startswith(settings.redirect_uri + "?")
        return location
