"""OAuth resource authentication using the configured AS's live RFC 7662 decision.

No JWT parsing, custom signature verification, token storage or caller-selected
metadata fetching occurs here. The AS owns token cryptography and lifecycle.
"""

import asyncio
import json
import re
import time
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from keeptabs.config import Settings
from keeptabs.mcp.deadline import EXCHANGES, AuthenticationBusy, run_async_exchange
from keeptabs.records.authorization import AccessDenied

INTROSPECTION_DEADLINE_SECONDS = 5.0
MAX_TOKEN_BYTES = 8192
MAX_INTROSPECTION_BYTES = 32768
TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*", re.ASCII)


class Introspection(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    active: StrictBool
    iss: str = Field(min_length=1, max_length=2048)
    sub: str = Field(min_length=1, max_length=255)
    client_id: str = Field(min_length=1, max_length=200)
    aud: str | list[str]
    iat: StrictInt
    exp: StrictInt
    nbf: StrictInt | None = None
    scope: str = Field(max_length=2048)
    token_type: str = Field(max_length=32)
    typ: str | None = Field(default=None, max_length=32)


@dataclass(frozen=True)
class TokenIdentity:
    issuer: str
    subject: str
    client_id: str
    scopes: frozenset[str]
    expires_at: int
    issued_at: int


def validate_claims(settings: Settings, claims: object, *, now: int) -> TokenIdentity:
    """Validate the authenticated AS response, including a resource-specific audience."""
    configuration = settings.mcp
    if configuration is None:
        raise AccessDenied
    try:
        value = Introspection.model_validate(claims)
    except ValidationError:
        raise AccessDenied from None
    audiences = [value.aud] if isinstance(value.aud, str) else value.aud
    if (
        not value.active
        or value.iss != settings.oidc_issuer
        or value.client_id not in configuration.public_client_ids
        or settings.app_origin + "/mcp" not in audiences
        or configuration.resource_client_id not in audiences
        or value.exp <= now
        or value.exp > now + 600
        or value.token_type.lower() != "bearer"
        or (value.typ is not None and value.typ != "Bearer")
        or not value.sub.isascii()
        or not value.scope.isascii()
        or any(char.isspace() and char != " " for char in value.scope)
        or value.iat <= 0
        or value.iat > now
        or not 0 < value.exp - value.iat <= 600
        or (value.nbf is not None and value.nbf > now)
        or any(ord(char) < 32 or ord(char) == 127 for char in value.sub)
    ):
        raise AccessDenied
    return TokenIdentity(
        value.iss, value.sub, value.client_id, frozenset(value.scope.split()), value.exp, value.iat
    )


class Introspector:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def verify(self, token: str) -> TokenIdentity:
        configuration = self.settings.mcp
        if (
            configuration is None
            or not 1 <= len(token) <= MAX_TOKEN_BYTES
            or TOKEN.fullmatch(token) is None
        ):
            raise AccessDenied
        try:
            return EXCHANGES.run(
                lambda: run_async_exchange(lambda: self._verify(token)),
                INTROSPECTION_DEADLINE_SECONDS,
            )
        except (
            httpx.HTTPError,
            ValueError,
            RecursionError,
            UnicodeError,
            TimeoutError,
            AuthenticationBusy,
        ):
            raise AccessDenied from None

    async def _verify(self, token: str) -> TokenIdentity:
        configuration = self.settings.mcp
        if configuration is None:
            raise AccessDenied
        async with asyncio.timeout(INTROSPECTION_DEADLINE_SECONDS):
            async with (
                httpx.AsyncClient(
                    verify=self.settings.tls_context(),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(3),
                ) as client,
                client.stream(
                    "POST",
                    configuration.introspection_endpoint,
                    auth=(
                        configuration.resource_client_id,
                        configuration.resource_client_secret.get_secret_value(),
                    ),
                    data={"token": token, "token_type_hint": "access_token"},
                    headers={"accept": "application/json", "accept-encoding": "identity"},
                ) as response,
            ):
                if (
                    response.status_code != 200
                    or response.headers.get("content-encoding", "identity") != "identity"
                    or response.headers.get("content-type", "").split(";", 1)[0]
                    != "application/json"
                ):
                    raise AccessDenied
                declared = response.headers.get("content-length")
                if declared is not None and not 0 <= int(declared) <= MAX_INTROSPECTION_BYTES:
                    raise AccessDenied
                body = bytearray()
                async for chunk in response.aiter_raw(chunk_size=4096):
                    if len(body) + len(chunk) > MAX_INTROSPECTION_BYTES:
                        raise AccessDenied
                    body.extend(chunk)
                claims = json.loads(body, object_pairs_hook=unique_members)
            return validate_claims(self.settings, claims, now=int(time.time()))


def unique_members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate introspection member")
        result[key] = value
    return result
