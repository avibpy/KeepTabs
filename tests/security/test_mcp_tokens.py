"""Strict validation of authenticated introspection responses, without JWT code."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from keeptabs.config import MCPSettings, Settings
from keeptabs.mcp import tokens
from keeptabs.mcp.tokens import Introspector, validate_claims
from keeptabs.records.authorization import AccessDenied


@pytest.fixture
def mcp_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "mcp": MCPSettings(
                introspection_endpoint=settings.oidc_issuer
                + "/protocol/openid-connect/token/introspect",
                resource_client_id="synthetic-resource",
                resource_client_secret=SecretStr("synthetic-introspection-secret"),
                public_client_ids=("synthetic-claude", "synthetic-codex"),
                public_client_redirects={
                    "synthetic-claude": "http://localhost:55123/callback",
                    "synthetic-codex": "http://127.0.0.1:55124/callback",
                },
            )
        }
    )


def claims(settings: Settings) -> dict[str, Any]:
    return {
        "active": True,
        "iss": settings.oidc_issuer,
        "sub": "synthetic-subject",
        "aud": [settings.app_origin + "/mcp", "synthetic-resource"],
        "client_id": "synthetic-claude",
        "scope": "openid memory:read",
        "token_type": "Bearer",
        "iat": 1000,
        "exp": 1600,
    }


def test_valid_resource_identity_and_default_disabled(
    mcp_settings: Settings, settings: Settings
) -> None:
    value = validate_claims(mcp_settings, claims(mcp_settings), now=1100)
    assert value.subject == "synthetic-subject"
    assert value.scopes == frozenset({"openid", "memory:read"})
    assert value.client_id == "synthetic-claude"
    with pytest.raises(AccessDenied):
        validate_claims(
            Settings.model_validate(settings.model_dump(exclude={"mcp"})),
            claims(settings),
            now=1100,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("active", False),
        ("active", "true"),
        ("iss", "https://untrusted.invalid"),
        ("sub", ""),
        ("sub", "bad\nidentity"),
        ("sub", "a" * 256),
        ("client_id", "unregistered"),
        ("client_id", "synthetic-resource"),
        ("aud", ["synthetic-resource"]),
        ("aud", ["https://other.invalid/mcp"]),
        ("aud", "synthetic-resource"),
        ("aud", [False]),
        ("exp", 1100),
        ("exp", 1099),
        ("exp", "1600"),
        ("exp", True),
        ("exp", 1601),
        ("exp", 0),
        ("iat", 0),
        ("iat", 1131),
        ("iat", 1101),
        ("token_type", "Refresh"),
        ("token_type", "ID"),
        ("typ", "Refresh"),
        ("typ", "ID"),
        ("iat", False),
        ("nbf", 1101),
        ("nbf", "1000"),
        ("scope", ["memory:read"]),
    ],
)
def test_invalid_identity_denied(mcp_settings: Settings, field: str, value: object) -> None:
    with pytest.raises(AccessDenied):
        validate_claims(mcp_settings, {**claims(mcp_settings), field: value}, now=1100)


@pytest.mark.parametrize(
    "field", ["active", "iss", "sub", "aud", "client_id", "exp", "iat", "scope", "token_type"]
)
def test_missing_identity_denied(mcp_settings: Settings, field: str) -> None:
    value = claims(mcp_settings)
    value.pop(field)
    with pytest.raises(AccessDenied):
        validate_claims(mcp_settings, value, now=1100)


@pytest.mark.parametrize(
    "token", ["", "a" * 8193, "token\nheader", "Bearer token", "token?key=secret", "ü"]
)
def test_invalid_token_never_reaches_network(mcp_settings: Settings, token: str) -> None:
    with pytest.raises(AccessDenied):
        Introspector(mcp_settings).verify(token)


def test_no_request_selected_introspection(settings: Settings) -> None:
    for endpoint in (
        "http://127.0.0.1/token",
        "https://untrusted.invalid/token",
        settings.oidc_issuer + "/token?next=elsewhere",
    ):
        with pytest.raises(ValidationError):
            Settings.model_validate(
                {
                    **settings.model_dump(),
                    "mcp": {
                        "introspection_endpoint": endpoint,
                        "resource_client_id": "fixed-resource",
                        "resource_client_secret": "synthetic",
                        "public_client_ids": ["fixed-client"],
                        "public_client_redirects": {
                            "fixed-client": "http://localhost:55123/callback"
                        },
                    },
                }
            )


class Chunks(httpx.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"a" * 32768
        yield b"x"


@pytest.mark.parametrize(
    "case",
    [
        "redirect",
        "compressed",
        "oversized",
        "chunked",
        "bad-json",
        "offline",
        "inactive",
        "duplicate",
    ],
)
def test_bad_introspection_fails_closed(
    mcp_settings: Settings, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    original = httpx.AsyncClient
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url == mcp_settings.mcp.introspection_endpoint if mcp_settings.mcp else False
        assert request.headers["accept-encoding"] == "identity"
        assert "synthetic-token" not in str(request.url)
        if case == "offline":
            raise httpx.ConnectError("synthetic offline")
        headers = {"content-type": "application/json"}
        if case == "redirect":
            return httpx.Response(302, headers={"location": "https://untrusted.invalid"})
        if case == "compressed":
            headers["content-encoding"] = "gzip"
        if case == "oversized":
            headers["content-length"] = "32769"
        if case == "chunked":
            return httpx.Response(200, headers=headers, stream=Chunks())
        if case == "duplicate":
            return httpx.Response(
                200, headers=headers, stream=httpx.ByteStream(b'{"active":true,"active":false}')
            )
        return httpx.Response(
            200,
            headers=headers,
            stream=httpx.ByteStream(b'{"active": false}' if case == "inactive" else b"bad-json"),
        )

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return original(**kwargs, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    with pytest.raises(AccessDenied):
        Introspector(mcp_settings).verify("synthetic-token")
    assert len(calls) == 1


def test_introspection_has_a_total_deadline(
    mcp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = httpx.AsyncClient

    async def stall(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        raise AssertionError("The total deadline must interrupt the exchange")

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        return original(**kwargs, transport=httpx.MockTransport(stall))

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    monkeypatch.setattr(tokens, "INTROSPECTION_DEADLINE_SECONDS", 0.01)
    with pytest.raises(AccessDenied):
        Introspector(mcp_settings).verify("synthetic-token")
