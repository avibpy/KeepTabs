"""Focused independent-review regressions using real PostgreSQL and real TLS sockets."""

import asyncio
import gzip
import json
import ssl
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey
from sqlalchemy import Engine, text

from keeptabs.app import create_app, digest
from keeptabs.auth import oidc
from keeptabs.auth.oidc import OIDC, AuthenticationFailed
from keeptabs.auth.transport import BoundedTransport, ProviderResponseInvalid
from keeptabs.config import Settings
from keeptabs.db.store import authenticate
from tests.security.conftest import Account
from tests.security.oidc_helpers import authorize, begin_login
from tests.security.test_oidc_validation import claims


@pytest.mark.parametrize("auth_time", [None, "1", True, 1.5, 1, 9999999999])
def test_signed_stale_or_invalid_auth_time_denies(settings: Settings, auth_time: object) -> None:
    key = RSAKey.generate_key(2048)
    data = {**claims(settings), "auth_time": auth_time}
    if auth_time is None:
        data.pop("auth_time")
    token = jwt.encode({"alg": "RS256"}, data, key)
    with pytest.raises(AuthenticationFailed):
        OIDC(settings).validate_token(token, KeySet([key]), "obviously-fake-nonce")


def test_idp_freshness_deadline_cannot_be_extended_by_activity(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with operator.connect() as connection:
        before = connection.execute(
            text("SELECT reauthenticate_at FROM auth.sessions WHERE token_hash=:h"),
            {"h": digest(alice.token)},
        ).scalar_one()
    with runtime.begin() as connection:
        assert authenticate(connection, digest(alice.token), touch=True) is not None
    with operator.connect() as connection:
        assert (
            connection.execute(
                text("SELECT reauthenticate_at FROM auth.sessions WHERE token_hash=:h"),
                {"h": digest(alice.token)},
            ).scalar_one()
            == before
        )
    with operator.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth.sessions SET reauthenticate_at = clock_timestamp() "
                "WHERE token_hash = :h"
            ),
            {"h": digest(alice.token)},
        )
    with runtime.begin() as connection:
        assert authenticate(connection, digest(alice.token), touch=True) is None


def test_new_functions_do_not_inherit_public_execute(operator: Engine) -> None:
    with operator.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql(
                "CREATE FUNCTION auth.test_default_acl() RETURNS integer LANGUAGE sql AS 'SELECT 1'"
            )
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM pg_proc p JOIN pg_namespace n "
                        "ON n.oid=p.pronamespace "
                        "CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,"
                        "acldefault('f',p.proowner))) a "
                        "WHERE n.nspname='auth' AND p.proname='test_default_acl' AND a.grantee=0"
                    )
                ).scalar_one()
                == 0
            )
        finally:
            transaction.rollback()


def test_rate_limit_is_per_peer_and_ignores_forwarded_headers(
    settings: Settings, operator: Engine
) -> None:
    with operator.begin() as connection:
        connection.execute(text("DELETE FROM auth.request_limits"))
    with TestClient(
        create_app(settings), base_url=settings.app_origin, client=("192.0.2.10", 1234)
    ) as noisy:
        for _ in range(12):
            begin_login(noisy, settings)
        token = noisy.get("/api/preflight").json()["csrf_token"]
        assert (
            noisy.post(
                "/auth/login",
                headers={
                    "Origin": settings.app_origin,
                    "X-CSRF-Token": token,
                    "X-Forwarded-For": "192.0.2.99",
                },
            ).status_code
            == 429
        )
    with TestClient(
        create_app(settings), base_url=settings.app_origin, client=("192.0.2.11", 1234)
    ) as other:
        begin_login(other, settings)


def test_stale_sso_with_stripped_request_parameters_is_denied(
    client: TestClient, settings: Settings
) -> None:
    import httpx

    with httpx.Client(
        verify=settings.tls_context(), trust_env=False, follow_redirects=False
    ) as provider:
        callback = authorize(begin_login(client, settings), settings, provider=provider)
        assert client.get(callback, follow_redirects=False).headers["location"] == "/"
        identity = client.get("/api/me").json()
        assert (
            client.post(
                "/auth/logout",
                headers={"Origin": settings.app_origin, "X-CSRF-Token": identity["csrf_token"]},
            ).status_code
            == 204
        )
        # auth_time has integer-second resolution and the verifier allows 30s skew.
        time.sleep(31)
        parsed = urlsplit(begin_login(client, settings))
        query = parse_qs(parsed.query)
        query.pop("prompt")
        query.pop("max_age")
        stripped = parsed._replace(query=urlencode(query, doseq=True)).geturl()
        response = provider.get(stripped)
        assert response.status_code == 302
        assert "code" in parse_qs(urlsplit(response.headers["location"]).query)
        rejected = client.get(response.headers["location"], follow_redirects=False)
        assert rejected.headers["location"] == "/?error=signin"
        assert client.get("/api/me").status_code == 401


@contextmanager
def faulty_provider(mode: str, seen: list[str] | None = None) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            length = int(self.headers.get("content-length", "0"))
            self.rfile.read(length)
            self.respond(False)

        def do_GET(self) -> None:
            self.respond(True)

        def respond(self, jwks: bool) -> None:
            if seen is not None:
                seen.append(self.path)
            body = json.dumps(
                {
                    "access_token": "obviously-fake-token",
                    "token_type": "Bearer",
                    "id_token": "a.b.c",
                }
            ).encode()
            if mode == "array":
                body = b"[]"
            if mode == "nested" or (jwks and mode == "jwks_nested"):
                body = b"[" * 2000 + b"0" + b"]" * 2000
            if mode == "oversized":
                body = b"a" * 140000
            slow = mode == "drip_token" or (jwks and mode == "drip_jwks")
            if slow:
                body = b" " * 1000
            if mode in {"limit_exact", "limit_over", "chunked_over", "gzip_valid"}:
                size = 131072 if mode == "limit_exact" else 131073
                prefix, suffix = b'{"padding":"', b'"}'
                body = prefix + b"x" * (size - len(prefix) - len(suffix)) + suffix
            if mode == "gzip_valid":
                body = gzip.compress(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            if mode == "chunked_over":
                self.send_header("Transfer-Encoding", "chunked")
            else:
                self.send_header("Content-Length", str(len(body)))
            if mode in {"encoded", "gzip_valid"}:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            try:
                if mode == "chunked_over":
                    for position in range(0, len(body), 8192):
                        part = body[position : position + 8192]
                        self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n")
                    self.wfile.write(b"0\r\n\r\n")
                elif slow:
                    for byte in body:
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        time.sleep(0.02)
                else:
                    self.wfile.write(body)
            except OSError:
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(
        Path(".context/local/tls/server.crt"), Path(".context/local/tls/server.key")
    )
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"https://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    "mode", ["array", "nested", "oversized", "encoded", "drip_token", "drip_jwks", "jwks_nested"]
)
def test_faulty_provider_is_bounded_and_cannot_create_session(
    settings: Settings, operator: Engine, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    if mode in {"drip_token", "drip_jwks"}:
        monkeypatch.setattr(oidc, "EXCHANGE_DEADLINE_SECONDS", 0.25)
    with operator.begin() as connection:
        connection.execute(text("DELETE FROM auth.request_limits"))
        before = connection.execute(text("SELECT count(*) FROM auth.sessions")).scalar_one()
    seen: list[str] = []
    with faulty_provider(mode, seen) as origin:
        configuration = settings.model_copy(
            update={"oidc_token_endpoint": origin + "/token", "oidc_jwks_uri": origin + "/keys"}
        )
        with TestClient(create_app(configuration), base_url=settings.app_origin) as browser:
            state = parse_qs(urlsplit(begin_login(browser, configuration)).query)["state"][0]
            started = time.monotonic()
            rejected = browser.get(
                "/auth/callback",
                params={"code": "fake-code", "state": state},
                follow_redirects=False,
            )
            assert time.monotonic() - started < 2
            assert rejected.status_code == 303
            assert rejected.headers["location"] == "/?error=signin"
            assert browser.get("/api/me").status_code == 401
    with operator.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM auth.sessions")).scalar_one() == before


@pytest.mark.parametrize("mode", ["limit_over", "chunked_over", "gzip_valid"])
def test_transport_rejects_wire_limits_before_parsing(settings: Settings, mode: str) -> None:
    import httpx

    async def read(origin: str) -> None:
        async with httpx.AsyncClient(
            transport=BoundedTransport(settings.tls_context())
        ) as transport:
            with pytest.raises(ProviderResponseInvalid):
                await transport.get(origin + "/body")

    with faulty_provider(mode) as origin:
        asyncio.run(read(origin))


def test_transport_accepts_exactly_128_kib(settings: Settings) -> None:
    import httpx

    async def read(origin: str) -> int:
        async with httpx.AsyncClient(
            transport=BoundedTransport(settings.tls_context())
        ) as transport:
            response = await transport.get(origin + "/body")
            assert isinstance(response.json(), dict)
            return len(response.content)

    with faulty_provider("limit_exact") as origin:
        assert asyncio.run(read(origin)) == 131072


@pytest.mark.parametrize("age", [-1200, -900, 60, None])
def test_create_session_denies_invalid_authentication_age(
    runtime: Engine,
    operator: Engine,
    settings: Settings,
    accounts: tuple[Account, Account],
    age: int | None,
) -> None:
    import secrets
    from uuid import uuid4

    alice, _ = accounts
    with operator.connect() as connection:
        now = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
        before = connection.execute(text("SELECT count(*) FROM auth.sessions")).scalar_one()
    authenticated_at = None if age is None else now + timedelta(seconds=age)
    with runtime.begin() as connection:
        assert (
            connection.execute(
                text("SELECT * FROM auth.create_session(:issuer,:sub,:h,:csrf,:r,:a)"),
                {
                    "issuer": settings.oidc_issuer,
                    "sub": alice.subject,
                    "h": digest(secrets.token_urlsafe(48)),
                    "csrf": "synthetic",
                    "r": uuid4(),
                    "a": authenticated_at,
                },
            ).all()
            == []
        )
    with operator.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM auth.sessions")).scalar_one() == before


@pytest.mark.parametrize("age", [-600, 20])
def test_create_session_bounds_freshness_by_signed_time_and_server_time(
    runtime: Engine,
    operator: Engine,
    settings: Settings,
    accounts: tuple[Account, Account],
    age: int,
) -> None:
    import secrets
    from uuid import uuid4

    alice, _ = accounts
    token = digest(secrets.token_urlsafe(48))
    with operator.connect() as connection:
        now = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
    authenticated_at = now + timedelta(seconds=age)
    with runtime.begin() as connection:
        assert (
            connection.execute(
                text("SELECT * FROM auth.create_session(:issuer,:sub,:h,:csrf,:r,:a)"),
                {
                    "issuer": settings.oidc_issuer,
                    "sub": alice.subject,
                    "h": token,
                    "csrf": "synthetic",
                    "r": uuid4(),
                    "a": authenticated_at,
                },
            ).one()
            is not None
        )
    with operator.connect() as connection:
        created, deadline = connection.execute(
            text("SELECT created_at,reauthenticate_at FROM auth.sessions WHERE token_hash=:h"),
            {"h": token},
        ).one()
        if age < 0:
            assert deadline == authenticated_at + timedelta(minutes=15)
        else:
            assert (deadline - created).total_seconds() <= 900.01


def test_callback_without_login_cookie_cannot_consume_callback_quota(
    client: TestClient, settings: Settings
) -> None:
    for _ in range(12):
        assert (
            client.get("/auth/callback?state=fake&code=fake", follow_redirects=False).status_code
            == 303
        )
    callback = authorize(begin_login(client, settings), settings)
    assert client.get(callback, follow_redirects=False).headers["location"] == "/"


def test_fresh_float_auth_time_is_rejected(settings: Settings) -> None:
    key = RSAKey.generate_key(2048)
    token = jwt.encode(
        {"alg": "RS256"}, {**claims(settings), "auth_time": float(int(time.time()))}, key
    )
    with pytest.raises(AuthenticationFailed):
        OIDC(settings).validate_token(token, KeySet([key]), "obviously-fake-nonce")


def test_auth_time_is_bound_to_transaction_start(settings: Settings) -> None:
    key = RSAKey.generate_key(2048)
    now = int(time.time())
    token = jwt.encode({"alg": "RS256"}, {**claims(settings), "auth_time": now}, key)
    client = OIDC(settings)
    assert client.validate_identity(
        token,
        KeySet([key]),
        "obviously-fake-nonce",
        started_at=datetime.fromtimestamp(now + 29, UTC),
    ).subject
    with pytest.raises(AuthenticationFailed):
        client.validate_identity(
            token,
            KeySet([key]),
            "obviously-fake-nonce",
            started_at=datetime.fromtimestamp(now + 31, UTC),
        )
