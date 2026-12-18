"""Real issuer/code exchange plus real PostgreSQL session/authorization tests."""

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from keeptabs.app import LOGIN_COOKIE, SESSION_COOKIE, create_app, digest
from keeptabs.config import Settings
from keeptabs.db.store import authenticate, bind_context
from tests.security.conftest import Account
from tests.security.oidc_helpers import authorize, begin_login


def signed_in(client: TestClient, settings: Settings, account: str = "alice") -> str:
    location = authorize(begin_login(client, settings), settings, account)
    response = client.get(location, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert client.get("/api/me").status_code == 200
    return location


def test_real_oidc_login_logout_and_replay(client: TestClient, settings: Settings) -> None:
    callback = signed_in(client, settings)
    identity = client.get("/api/me").json()
    raw = client.cookies.get(SESSION_COOKIE)
    assert raw
    cookie_header = client.get("/api/preflight").headers["set-cookie"].lower()
    for attribute in ("secure", "httponly", "samesite=lax", "path=/"):
        assert attribute in cookie_header
    assert "domain=" not in cookie_header
    replay = client.get(callback, follow_redirects=False)
    assert replay.status_code == 303
    assert replay.headers["location"] == "/?error=signin"
    assert (
        client.post(
            "/auth/logout",
            headers={"Origin": settings.app_origin, "X-CSRF-Token": identity["csrf_token"]},
        ).status_code
        == 204
    )
    assert client.get("/api/me").status_code == 401
    client.cookies.set(SESSION_COOKIE, raw, domain="localhost.local", path="/")
    assert client.get("/api/me").status_code == 401


def test_actual_two_user_login_has_different_workspaces(settings: Settings) -> None:
    identities = []
    for account in ("alice", "bob"):
        with TestClient(create_app(settings), base_url=settings.app_origin) as browser:
            signed_in(browser, settings, account)
            identities.append(browser.get("/api/me").json())
    assert identities[0]["user_id"] != identities[1]["user_id"]
    assert identities[0]["workspace_id"] != identities[1]["workspace_id"]


def test_real_oidc_bad_pkce_rejected(
    client: TestClient, settings: Settings, operator: Engine
) -> None:
    url = begin_login(client, settings)
    state = parse_qs(urlsplit(url).query)["state"][0]
    location = authorize(url, settings)
    with operator.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth.login_transactions SET verifier = :verifier WHERE state_hash = :state"
            ),
            {"state": digest(state), "verifier": "synthetic-wrong-verifier" * 3},
        )
    response = client.get(location, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/?error=signin"
    assert client.get("/api/me").status_code == 401


def test_real_oidc_bad_nonce_rejected(
    client: TestClient, settings: Settings, operator: Engine
) -> None:
    url = begin_login(client, settings)
    state = parse_qs(urlsplit(url).query)["state"][0]
    location = authorize(url, settings)
    with operator.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth.login_transactions SET nonce = 'synthetic-wrong-nonce' "
                "WHERE state_hash = :state"
            ),
            {"state": digest(state)},
        )
    response = client.get(location, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/?error=signin"
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("failure", ["expired", "wrong-browser", "missing-state", "wrong-issuer"])
def test_login_transaction_denials(
    client: TestClient, settings: Settings, operator: Engine, failure: str
) -> None:
    url = begin_login(client, settings)
    state = parse_qs(urlsplit(url).query)["state"][0]
    query = f"/auth/callback?code=obviously-fake-code&state={state}"
    if failure == "expired":
        with operator.begin() as connection:
            connection.execute(
                text(
                    "UPDATE auth.login_transactions SET expires_at = clock_timestamp() "
                    "- interval '1 second' WHERE state_hash = :state"
                ),
                {"state": digest(state)},
            )
    elif failure == "wrong-browser":
        client.cookies.clear()
        client.cookies.set(
            LOGIN_COOKIE, "obviously-fake-browser", domain="localhost.local", path="/"
        )
    elif failure == "missing-state":
        query = "/auth/callback?code=obviously-fake-code"
    else:
        query += "&iss=https://invalid.example/issuer"
    failure_response = client.get(query, follow_redirects=False)
    assert failure_response.status_code == 303
    assert failure_response.headers["location"] == "/?error=signin"
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize(
    "failure", ["idle", "absolute", "revoked", "user-disabled", "workspace-disabled"]
)
def test_session_denials_from_current_database_state(
    client: TestClient,
    runtime: Engine,
    operator: Engine,
    accounts: tuple[Account, Account],
    failure: str,
) -> None:
    alice, _ = accounts
    client.cookies.set(SESSION_COOKIE, alice.token, domain="localhost.local", path="/")
    assert client.get("/api/me").status_code == 200
    with operator.begin() as connection:
        bind_context(connection, alice.principal)
        if failure == "idle":
            connection.execute(
                text(
                    "UPDATE auth.sessions SET last_seen_at = clock_timestamp() "
                    "- interval '60 minutes' WHERE token_hash = :h"
                ),
                {"h": digest(alice.token)},
            )
        elif failure == "absolute":
            connection.execute(
                text(
                    "UPDATE auth.sessions SET expires_at = clock_timestamp() WHERE token_hash = :h"
                ),
                {"h": digest(alice.token)},
            )
        elif failure == "revoked":
            connection.execute(
                text("SELECT auth.revoke_session(:h, gen_random_uuid())"),
                {"h": digest(alice.token)},
            )
        elif failure == "user-disabled":
            connection.execute(
                text("UPDATE auth.users SET active = false WHERE id = :id"), {"id": alice.user_id}
            )
        else:
            connection.execute(
                text("UPDATE public.workspaces SET active = false WHERE id = :id"),
                {"id": alice.tenant_id},
            )
    assert client.get("/api/me").status_code == 401
    with runtime.begin() as connection:
        assert authenticate(connection, digest(alice.token)) is None


def test_delivery_rechecks_revocation(runtime: Engine, accounts: tuple[Account, Account]) -> None:
    alice, _ = accounts
    with runtime.begin() as connection:
        assert authenticate(connection, digest(alice.token)) == alice.principal
    with runtime.begin() as connection:
        connection.execute(
            text("SELECT auth.revoke_session(:h, gen_random_uuid())"), {"h": digest(alice.token)}
        )
    with runtime.begin() as connection:
        assert authenticate(connection, digest(alice.token)) is None


def test_identity_headers_do_not_override_session(
    client: TestClient, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    client.cookies.set(SESSION_COOKIE, alice.token, domain="localhost.local", path="/")
    response = client.get(
        "/api/me",
        headers={
            "X-User-Id": str(bob.user_id),
            "X-Tenant-Id": str(bob.tenant_id),
            "X-Forwarded-User": str(bob.user_id),
        },
    )
    assert response.status_code == 200
    assert response.json()["user_id"] == str(alice.user_id)
    assert response.json()["workspace_id"] == str(alice.tenant_id)
    assert client.get("/api/me", params={"tenant_id": str(bob.tenant_id)}).status_code == 422


@pytest.mark.parametrize(
    ("origin", "csrf"), [(None, True), ("https://invalid.example", True), ("valid", False)]
)
def test_logout_csrf_denied(
    client: TestClient,
    settings: Settings,
    accounts: tuple[Account, Account],
    origin: str | None,
    csrf: bool,
) -> None:
    alice, _ = accounts
    client.cookies.set(SESSION_COOKIE, alice.token, domain="localhost.local", path="/")
    headers = {"X-CSRF-Token": alice.csrf if csrf else "obviously-fake-csrf"}
    if origin:
        headers["Origin"] = settings.app_origin if origin == "valid" else origin
    assert client.post("/auth/logout", headers=headers).status_code == 403
    assert client.get("/api/me").status_code == 200


def test_login_csrf_and_unknown_fields_denied(client: TestClient, settings: Settings) -> None:
    assert client.get("/api/me").status_code == 401
    assert client.post("/auth/login").status_code == 403
    assert client.post("/auth/login", headers={"Origin": settings.app_origin}).status_code == 403
    preflight = client.get("/api/preflight").json()
    assert (
        client.post(
            "/auth/login",
            headers=[(b"origin", settings.app_origin.encode()), (b"x-csrf-token", b"\xff")],
        ).status_code
        == 403
    )
    headers = {"Origin": settings.app_origin, "X-CSRF-Token": preflight["csrf_token"]}
    assert (
        client.post("/auth/login", json={"tenant_id": "fake"}, headers=headers).status_code == 422
    )
    assert client.get("/auth/logout").status_code == 405
    assert client.get("/auth/login").status_code == 405
    response = client.get("/api/me", headers={"Origin": "https://invalid.example"})
    assert "access-control-allow-origin" not in response.headers


def test_no_admin_mcp_or_task_routes(client: TestClient) -> None:
    assert client.get("/api/records").status_code == 401
    for route in ("/mcp", "/api/admin", "/api/users", "/openapi.json"):
        assert client.get(route).status_code == 404


def test_private_security_headers_and_generic_errors(client: TestClient) -> None:
    response = client.get("/api/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-request-id" in response.headers
    assert client.get("/api/me?" + "a" * 4097).status_code == 413
    assert client.post("/auth/login", content="a" * 1025).status_code == 413
    assert client.get("/api/me", headers={"Host": "invalid.example"}).status_code == 400
