"""Real SDK/ASGI and PostgreSQL boundaries; only AS responses are synthetic here."""

import json
import secrets
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text

from keeptabs.app import create_app
from keeptabs.config import MCPSettings, Settings
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.mcp.gateway import Gateway
from keeptabs.mcp.tokens import Introspector, TokenIdentity
from keeptabs.records.authorization import AccessDenied
from keeptabs.records.organization import Organization
from keeptabs.records.service import RecordMissing, RecordService
from tests.security.conftest import Account
from tests.security.test_mcp_isolation import browser, grant
from tests.security.test_mcp_isolation import mcp_authorities as mcp_authorities
from tests.security.test_mcp_proposals import permit_proposals

ALICE_BEARER = secrets.token_urlsafe(32)
BOB_BEARER = secrets.token_urlsafe(32)
HEADERS = {
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2026-07-28",
    "Authorization": "Bearer " + ALICE_BEARER,
}


@pytest.fixture
def mcp_client(
    settings: Settings,
    operator: Engine,
    monkeypatch: pytest.MonkeyPatch,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> Iterator[TestClient]:
    a, b, _, _ = mcp_authorities

    def verify(self: Introspector, token: str) -> TokenIdentity:
        if token == ALICE_BEARER:
            return a.introspector.verify(token)
        if token == BOB_BEARER:
            return b.introspector.verify(token)
        raise AccessDenied

    monkeypatch.setattr(Introspector, "verify", verify)
    configured = settings.model_copy(
        update={
            "mcp": MCPSettings(
                introspection_endpoint=settings.oidc_issuer
                + "/protocol/openid-connect/token/introspect",
                resource_client_id="synthetic-resource",
                resource_client_secret=SecretStr("synthetic"),
                public_client_ids=("synthetic-client",),
                public_client_redirects={"synthetic-client": "http://localhost:55123/callback"},
            )
        }
    )
    with operator.begin() as connection:
        connection.execute(text("DELETE FROM auth.request_limits"))
        connection.execute(text("DELETE FROM auth.mcp_rate_limits"))
    with TestClient(create_app(configured), base_url=settings.app_origin) as client:
        yield client


def call(
    client: TestClient,
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    selected_headers = dict(headers or HEADERS)
    params: dict[str, Any] = {"name": name, "arguments": arguments or {}}
    if selected_headers.get("MCP-Protocol-Version") == "2026-07-28":
        params["_meta"] = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        selected_headers.update({"MCP-Method": "tools/call", "MCP-Name": name})
    response = client.post(
        "/mcp",
        headers=selected_headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params},
    )
    assert response.status_code == 200
    result = response.json()["result"]
    return {"error": result.get("isError", False), "body": json.loads(result["content"][0]["text"])}


@pytest.mark.parametrize("protocol", ["2026-07-28", "2025-11-25", "2025-06-18"])
def test_explicit_protocol_negotiation_and_exact_tool_surface(
    mcp_client: TestClient, protocol: str
) -> None:
    headers = {**HEADERS, "MCP-Protocol-Version": protocol}
    if protocol == "2026-07-28":
        method = "server/discover"
        params: dict[str, Any] = {
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": protocol,
                "io.modelcontextprotocol/clientCapabilities": {},
            }
        }
        headers["MCP-Method"] = method
    else:
        method = "initialize"
        params = {
            "protocolVersion": protocol,
            "capabilities": {},
            "clientInfo": {"name": "synthetic-untrusted-client", "version": "synthetic"},
        }
    response = mcp_client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )
    assert response.status_code == 200
    result = response.json()["result"]
    if protocol == "2026-07-28":
        assert protocol in result["supportedVersions"]
        assert result["ttlMs"] == 0
        assert result["cacheScope"] == "private"
    else:
        assert result["protocolVersion"] == protocol
    assert set(result["capabilities"]) <= {"tools"}
    assert "mcp-session-id" not in response.headers
    list_params = {"_meta": params["_meta"]} if protocol == "2026-07-28" else {}
    if protocol == "2026-07-28":
        headers["MCP-Method"] = "tools/list"
    response = mcp_client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": list_params},
    )
    tools = response.json()["result"]["tools"]
    assert {item["name"] for item in tools} == {
        "list_records",
        "get_record",
        "search_records",
        "get_summary",
        "propose_record",
        "propose_update",
    }
    for item in tools:
        assert item["inputSchema"]["additionalProperties"] is False
        assert item["annotations"]["readOnlyHint"] is (not item["name"].startswith("propose_"))
        assert item["annotations"]["openWorldHint"] is False
    assert call(mcp_client, "get_summary", headers=headers)["body"]["counts"]["outstanding"] == 0


def test_browser_credentials_and_protocol_handles_are_not_mcp_credentials(
    mcp_client: TestClient,
    accounts: tuple[Account, Account],
) -> None:
    token = accounts[0].token
    for headers in (
        {"Cookie": "__Host-keeptabs-session=" + token},
        {"MCP-Session-Id": "synthetic-session-handle"},
        {"Authorization": "Bearer " + token},
        {"Authorization": "Bearer invalid", "Cookie": "__Host-keeptabs-session=" + token},
    ):
        response = mcp_client.get("/mcp", headers=headers)
        assert response.status_code == 401
        assert 'resource_metadata="' in response.headers["www-authenticate"]
        assert 'scope="memory:read"' in response.headers["www-authenticate"]
    assert mcp_client.get("/api/me", headers=HEADERS).status_code == 401


@pytest.mark.parametrize(
    "field",
    [
        "tenant_id",
        "user_id",
        "principal",
        "act_as",
        "source",
        "readers",
        "trust",
        "citations",
        "delivery_channel",
    ],
)
def test_tool_arguments_cannot_override_authority(mcp_client: TestClient, field: str) -> None:
    result = call(
        mcp_client,
        "propose_record",
        {"title": "Synthetic", "description": "", field: "synthetic-secret-marker"},
    )
    assert result["error"] is True
    assert result["body"]["error"] == "INVALID_REQUEST"
    assert "synthetic-secret-marker" not in repr(result)


def test_authorization_precedes_search_count_pagination_and_error_content(
    mcp_client: TestClient,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    service = RecordService(runtime)
    _, _, cid, _ = mcp_authorities
    visible = service.create(browser(accounts[0]), "Visible synthetic", "", uuid4())
    hidden = service.create(browser(accounts[0]), "Hidden synthetic private-alice", "", uuid4())
    foreign = service.create(
        browser(accounts[1]),
        "Foreign synthetic private-bob",
        "",
        uuid4(),
        organization_fields=Organization(priority="urgent", tags=["foreign-private"]),
    )
    assert grant(runtime, accounts[0], cid, visible.id, 1)
    assert call(mcp_client, "get_summary")["body"]["counts"]["outstanding"] == 1
    for identifier in (hidden.id, foreign.id, uuid4()):
        result = call(mcp_client, "get_record", {"record_id": str(identifier)})
        assert result["body"]["error"] == "NOT_FOUND"
        assert str(identifier) not in repr(result)
    for query in ("private-alice", "private-bob", "%", "' OR true; --"):
        assert call(mcp_client, "search_records", {"query": query})["body"]["records"] == []
    assert (
        call(mcp_client, "get_summary", {"filters": {"tag": "foreign-private"}})["body"]["counts"][
            "urgent"
        ]
        == 0
    )
    denied = call(
        mcp_client,
        "get_record",
        {"record_id": str(visible.id)},
        headers={**HEADERS, "Authorization": "Bearer " + BOB_BEARER},
    )
    assert denied["body"]["error"] == "NOT_FOUND"


def test_bound_cursors_reauthorize_each_page(
    mcp_client: TestClient,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    service = RecordService(runtime)
    _, _, cid, _ = mcp_authorities
    for number in range(3):
        record = service.create(browser(accounts[0]), "Synthetic page " + str(number), "", uuid4())
        assert grant(runtime, accounts[0], cid, record.id, 1)
    page = call(mcp_client, "list_records", {"limit": 1})["body"]
    cursor = page["next_cursor"]
    assert isinstance(cursor, str)
    assert (
        len(call(mcp_client, "list_records", {"limit": 1, "cursor": cursor})["body"]["records"])
        == 1
    )
    assert (
        call(mcp_client, "list_records", {"limit": 2, "cursor": cursor})["body"]["error"]
        == "NOT_FOUND"
    )
    assert (
        call(mcp_client, "list_records", {"limit": 1, "cursor": str(uuid4())})["body"]["error"]
        == "NOT_FOUND"
    )
    assert (
        call(
            mcp_client,
            "list_records",
            {"limit": 1, "cursor": cursor},
            headers={**HEADERS, "Authorization": "Bearer " + BOB_BEARER},
        )["body"]["error"]
        == "NOT_FOUND"
    )


def test_private_proposal_permissions_and_stale_update(
    mcp_client: TestClient,
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    assert (
        call(mcp_client, "propose_record", {"title": "Denied synthetic"})["body"]["error"]
        == "DENIED"
    )
    permit_proposals(operator, a, cid)
    result = call(
        mcp_client,
        "propose_record",
        {
            "title": "<script>Synthetic</script>",
            "description": "![image](https://invalid.example/remote)",
        },
    )
    assert result["error"] is False
    assert result["body"]["authoritative"] is False
    assert result["body"]["private"] is True
    assert call(mcp_client, "list_records")["body"]["records"] == []
    record = RecordService(runtime).create(browser(accounts[0]), "Target synthetic", "", uuid4())
    assert grant(runtime, accounts[0], cid, record.id, 1)
    assert (
        call(
            mcp_client,
            "propose_update",
            {
                "record_id": str(record.id),
                "expected_version": 2,
                "title": "Stale",
                "description": "Replacement",
            },
        )["body"]["error"]
        == "STALE_UPDATE"
    )


def test_final_delivery_rechecks_retracted_disclosure(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, _, cid, _ = mcp_authorities
    service = RecordService(runtime)
    record = service.create(browser(accounts[0]), "Do not leak after retraction", "", uuid4())
    assert grant(runtime, accounts[0], cid, record.id, 1)
    gateway = Gateway(runtime, a.introspector)
    original = gateway.records.read

    def retract(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        with operator.begin() as connection:
            connection.execute(
                text("DELETE FROM auth.mcp_grants WHERE connection_id=:id"), {"id": cid}
            )
        return result

    monkeypatch.setattr(gateway.records, "read", retract)
    from keeptabs.mcp.models import GetRecord

    request = uuid4()
    with pytest.raises(RecordMissing):
        gateway.execute(a, "get_record", GetRecord(record_id=record.id), request)
    with operator.begin() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM auth.events WHERE request_id=:r AND "
                    "operation='mcp.read_delivered'"
                ),
                {"r": request},
            ).scalar_one()
            == 0
        )


def test_inert_content_is_bounded_and_continues_by_exact_version(
    mcp_client: TestClient,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    _, _, cid, _ = mcp_authorities
    record = RecordService(runtime).create(
        browser(accounts[0]), "<img src=x onerror=alert(1)>", "Synthetic untrusted " * 500, uuid4()
    )
    assert grant(runtime, accounts[0], cid, record.id, 1)
    result = call(mcp_client, "get_record", {"record_id": str(record.id)})["body"]
    assert result["untrusted_content"]["title"] == record.title
    assert result["next_offset"] is not None
    assert len(json.dumps(result).encode()) < 4096
    assert result["executable_identity_attested"] is False
    assert (
        call(
            mcp_client,
            "get_record",
            {"record_id": str(record.id), "description_offset": result["next_offset"]},
        )["body"]["error"]
        == "STALE_UPDATE"
    )
    assert (
        call(
            mcp_client,
            "get_record",
            {
                "record_id": str(record.id),
                "description_offset": result["next_offset"],
                "expected_version": 1,
            },
        )["error"]
        is False
    )


def test_origin_size_and_unknown_protocol_features_fail_closed(mcp_client: TestClient) -> None:
    assert (
        mcp_client.get(
            "/mcp", headers={**HEADERS, "Origin": "https://untrusted.invalid"}
        ).status_code
        == 403
    )
    assert mcp_client.get("/mcp?access_token=synthetic", headers=HEADERS).status_code == 403
    assert (
        mcp_client.get(
            "/mcp",
            headers=[
                ("authorization", "Bearer " + ALICE_BEARER),
                ("authorization", "Bearer " + BOB_BEARER),
            ],
        ).status_code
        == 403
    )
    assert (
        mcp_client.post(
            "/mcp", headers={**HEADERS, "Content-Type": "application/json"}, content=b"x" * 65537
        ).status_code
        == 413
    )
    for method in (
        "resources/list",
        "prompts/list",
        "subscriptions/listen",
        "tasks/get",
        "roots/list",
    ):
        assert (
            mcp_client.post(
                "/mcp", headers=HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": method}
            ).status_code
            == 400
        )
    assert mcp_client.get("/register").status_code == 404
    assert mcp_client.get("/authorize").status_code == 404


@pytest.mark.parametrize("header", ["MCP-Protocol-Version", "MCP-Method", "MCP-Name"])
def test_duplicate_protocol_headers_fail_closed(mcp_client: TestClient, header: str) -> None:
    headers = [(name, value) for name, value in HEADERS.items() if name.lower() != header.lower()]
    headers.extend([(header, "synthetic"), (header, "different")])
    response = mcp_client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("mismatch", ["method", "name", "version"])
def test_modern_routing_headers_match_body(mcp_client: TestClient, mismatch: str) -> None:
    headers = {**HEADERS, "MCP-Method": "tools/call", "MCP-Name": "get_summary"}
    metadata = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    if mismatch == "method":
        headers["MCP-Method"] = "tools/list"
    elif mismatch == "name":
        headers["MCP-Name"] = "propose_record"
    else:
        metadata["io.modelcontextprotocol/protocolVersion"] = "2025-06-18"
    response = mcp_client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "get_summary", "arguments": {}, "_meta": metadata},
        },
    )
    assert response.status_code == 400


def test_denied_tools_audit_metadata_without_input_payload(
    mcp_client: TestClient,
    operator: Engine,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    _, _, cid, _ = mcp_authorities
    sentinel = "Synthetic denied sensitive payload"
    result = call(mcp_client, "propose_record", {"title": sentinel})
    assert result["body"]["error"] == "DENIED"
    with operator.connect() as connection:
        row = connection.execute(
            text(
                "SELECT operation,actor_id,connection_id,object_ids FROM auth.events "
                "WHERE request_id=:r"
            ),
            {"r": UUID(result["body"]["request_id"])},
        ).one()
        assert row.operation == "mcp.denied.DENIED"
        assert row.actor_id is not None
        assert row.connection_id == cid
        assert row.object_ids == []
        assert sentinel not in repr(row)


def test_connection_rate_limit_returns_429(
    mcp_client: TestClient,
    operator: Engine,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    _, _, cid, _ = mcp_authorities
    with operator.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth.mcp_rate_limits "
                "VALUES(:cid,floor(extract(epoch FROM clock_timestamp())/60),60)"
            ),
            {"cid": cid},
        )
    response = mcp_client.get("/mcp", headers=HEADERS)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_crafted_host_is_rejected_before_introspection(
    mcp_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(self: Introspector, token: str) -> TokenIdentity:
        raise AssertionError("Malformed host must not reach introspection")

    monkeypatch.setattr(Introspector, "verify", forbidden)
    response = mcp_client.post(
        "/mcp",
        headers={**HEADERS, "Host": "localhost:55120/x?"},
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
    )
    assert response.status_code in {400, 403}


def test_update_requires_explicit_full_replacement(mcp_client: TestClient) -> None:
    response = call(
        mcp_client,
        "propose_update",
        {"record_id": str(uuid4()), "expected_version": 1, "title": "Omitted description"},
    )
    assert response["body"]["error"] == "INVALID_REQUEST"


@pytest.mark.parametrize("path", ["/unmatched", "/mcp/", "/mcp/unknown"])
def test_unknown_paths_never_introspect(
    mcp_client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    def forbidden(self: Introspector, token: str) -> TokenIdentity:
        raise AssertionError("An unknown route cannot reach token introspection")

    monkeypatch.setattr(Introspector, "verify", forbidden)
    response = mcp_client.get(path, headers=HEADERS)
    assert response.status_code == 404


def test_auth_database_failure_is_generic_503(
    mcp_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    def unavailable(*args: object, **kwargs: object) -> object:
        raise SQLAlchemyError("Synthetic internal database secret")

    monkeypatch.setattr(MCPAuthority, "resolve", unavailable)
    response = mcp_client.get("/mcp", headers=HEADERS)
    assert response.status_code == 503
    assert "secret" not in response.text


@pytest.mark.parametrize("path", ["/mcp", "/unknown"])
def test_websocket_never_authenticates(
    mcp_client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    from starlette.websockets import WebSocketDisconnect

    def forbidden(self: Introspector, token: str) -> TokenIdentity:
        raise AssertionError("WebSocket must not introspect")

    monkeypatch.setattr(Introspector, "verify", forbidden)
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        mcp_client.websocket_connect(
            settings.app_origin.replace("https://", "wss://") + path, headers=HEADERS
        ),
    ):
        pass
    assert closed.value.code == 1008


def test_source_limiter_database_failure_is_generic_503(
    mcp_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    def failed(self: Engine) -> None:
        raise SQLAlchemyError("Synthetic database failure secret")

    with monkeypatch.context() as patch:
        patch.setattr(Engine, "begin", failed)
        response = mcp_client.get("/mcp", headers=HEADERS)
    assert response.status_code == 503
    assert "secret" not in response.text
