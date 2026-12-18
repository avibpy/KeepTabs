"""Authlib owns OAuth and OIDC validation; transport reaches only configured URLs."""

import asyncio
import importlib
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, cast

import httpx
import httpx2
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from keeptabs.auth.transport import BoundedOAuthTransport, BoundedTransport, ProviderResponseInvalid
from keeptabs.config import Settings

EXCHANGE_DEADLINE_SECONDS = 15.0


@dataclass(frozen=True)
class AuthenticatedIdentity:
    subject: str
    authenticated_at: datetime


class AuthenticationFailed(Exception):
    """Intentionally carries no provider response or credentials."""


# Authlib is untyped. These minimal interfaces keep that third-party boundary
# explicit without disabling strict typing for application code.
class OAuthClient(Protocol):
    async def __aenter__(self) -> "OAuthClient": ...
    async def __aexit__(self, *args: object) -> None: ...
    def create_authorization_url(self, url: str, **kwargs: object) -> tuple[str, str]: ...
    async def fetch_token(self, url: str, **kwargs: object) -> Mapping[str, Any]: ...


class ClaimsValidator(Protocol):
    def validate(self, now: float | None = None, leeway: int = 0) -> None: ...


class OAuthFactory(Protocol):
    def __call__(self, **kwargs: object) -> OAuthClient: ...


class ClaimsFactory(Protocol):
    def __call__(self, *args: object, **kwargs: object) -> ClaimsValidator: ...


CLIENT_AUTH_METHOD = "client_secret_basic"
AuthlibError = cast(
    type[Exception], importlib.import_module("authlib.common.errors").AuthlibBaseError
)

OAuth = cast(
    OAuthFactory,
    importlib.import_module("authlib.integrations.httpx_client").AsyncOAuth2Client,
)
CodeIDToken = cast(ClaimsFactory, importlib.import_module("authlib.oidc.core").CodeIDToken)


class OIDC:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.context = settings.tls_context()

    def client(self, state: str) -> OAuthClient:
        return OAuth(
            client_id=self.settings.oidc_client_id,
            client_secret=self.settings.oidc_client_secret.get_secret_value(),
            redirect_uri=self.settings.redirect_uri,
            scope="openid",
            state=state,
            code_challenge_method="S256",
            token_endpoint_auth_method=CLIENT_AUTH_METHOD,
            transport=BoundedOAuthTransport(self.context),
            trust_env=False,
            follow_redirects=False,
            timeout=10.0,
        )

    async def authorization_url(self, state: str, nonce: str, verifier: str) -> str:
        async with self.client(state) as client:
            url, _ = client.create_authorization_url(
                self.settings.oidc_authorization_endpoint,
                state=state,
                nonce=nonce,
                code_verifier=verifier,
                prompt="login",
                max_age=0,
            )
        return url

    async def exchange(
        self, code: str, state: str, nonce: str, verifier: str, started_at: datetime
    ) -> AuthenticatedIdentity:
        try:
            async with asyncio.timeout(EXCHANGE_DEADLINE_SECONDS), self.client(state) as client:
                token = await client.fetch_token(
                    self.settings.oidc_token_endpoint,
                    code=code,
                    code_verifier=verifier,
                    grant_type="authorization_code",
                )
                encoded = token.get("id_token")
                if not isinstance(encoded, str) or len(encoded) > 16384:
                    raise AuthenticationFailed
                async with (
                    httpx.AsyncClient(
                        transport=BoundedTransport(self.context),
                        trust_env=False,
                        follow_redirects=False,
                        timeout=10.0,
                    ) as transport,
                    transport.stream("GET", self.settings.oidc_jwks_uri) as response,
                ):
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 131072:
                            raise AuthenticationFailed
                return self.validate_identity(
                    encoded,
                    KeySet.import_key_set(json.loads(body)),
                    nonce,
                    token.get("access_token"),
                    started_at=started_at,
                )
        except (
            AuthlibError,
            JoseError,
            httpx.HTTPError,
            httpx2.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
            TimeoutError,
            ProviderResponseInvalid,
        ) as error:
            raise AuthenticationFailed from error

    def validate_identity(
        self,
        encoded: str,
        keys: KeySet,
        nonce: str,
        access_token: object = None,
        *,
        started_at: datetime,
    ) -> AuthenticatedIdentity:
        try:
            if not encoded or len(encoded) > 16384:
                raise AuthenticationFailed
            decoded = jwt.decode(encoded, keys, algorithms=["RS256"])
            claims = CodeIDToken(
                decoded.claims,
                decoded.header,
                options={
                    "iss": {"essential": True, "value": self.settings.oidc_issuer},
                    "aud": {"essential": True, "value": self.settings.oidc_client_id},
                },
                params={
                    "nonce": nonce,
                    "client_id": self.settings.oidc_client_id,
                    "access_token": access_token,
                    "max_age": 1,
                },
            )
            claims.validate(leeway=30)
            subject = decoded.claims.get("sub")
            if (
                not isinstance(subject, str)
                or not subject
                or len(subject) > 255
                or any(ord(character) < 32 for character in subject)
            ):
                raise AuthenticationFailed
            authenticated_at = decoded.claims.get("auth_time")
            now = time.time()
            lower_bound = started_at.timestamp() - 30
            if (
                type(authenticated_at) is not int
                or authenticated_at < lower_bound
                or authenticated_at > now + 30
            ):
                raise AuthenticationFailed
            return AuthenticatedIdentity(subject, datetime.fromtimestamp(authenticated_at, UTC))
        except (AuthlibError, JoseError, ValueError, KeyError, TypeError) as error:
            raise AuthenticationFailed from error

    def validate_token(
        self, encoded: str, keys: KeySet, nonce: str, access_token: object = None
    ) -> str:
        return self.validate_identity(
            encoded, keys, nonce, access_token, started_at=datetime.now(UTC)
        ).subject
