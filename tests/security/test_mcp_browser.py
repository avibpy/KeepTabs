"""Browser consent/review requires current cookie identity, CSRF and ownership."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from keeptabs.auth.browser import SESSION_COOKIE
from keeptabs.config import Settings
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.records.proposals import ProposalService
from keeptabs.records.service import RecordService
from tests.security.conftest import Account
from tests.security.test_mcp_isolation import browser
from tests.security.test_mcp_isolation import mcp_authorities as mcp_authorities
from tests.security.test_mcp_proposals import permit_proposals
from tests.security.test_mcp_protocol import HEADERS
from tests.security.test_mcp_protocol import mcp_client as mcp_client


def headers(settings: Settings, account: Account) -> dict[str, str]:
    return {"Origin": settings.app_origin, "X-CSRF-Token": account.csrf}


def test_consent_is_read_only_by_default_and_cannot_exceed_tenant_policy(
    mcp_client: TestClient,
    settings: Settings,
    accounts: tuple[Account, Account],
    operator: Engine,
) -> None:
    account = accounts[0]
    mcp_client.cookies.set(SESSION_COOKIE, account.token)
    body = {"client_id": "synthetic-client"}
    assert mcp_client.post("/api/mcp/connections", json=body).status_code == 403
    assert (
        mcp_client.post(
            "/api/mcp/connections",
            json=body,
            headers={**headers(settings, account), "Origin": "https://untrusted.invalid"},
        ).status_code
        == 403
    )
    denied = mcp_client.post(
        "/api/mcp/connections",
        json={**body, "allow_proposals": True},
        headers=headers(settings, account),
    )
    assert denied.status_code == 401
    assert (
        mcp_client.post(
            "/api/mcp/connections",
            json={**body, "tenant_id": str(accounts[1].tenant_id)},
            headers=headers(settings, account),
        ).status_code
        == 422
    )
    response = mcp_client.post(
        "/api/mcp/connections", json=body, headers=headers(settings, account)
    )
    assert response.status_code == 201
    assert response.headers["X-Workspace-Context"] == str(account.tenant_id)
    with operator.begin() as connection:
        granted = connection.execute(
            text("SELECT allow_proposals FROM auth.mcp_connections WHERE id=:id"),
            {"id": UUID(response.json()["connection_id"])},
        ).scalar_one()
        assert granted is False


def test_grants_cannot_cross_user_and_bind_the_current_version(
    mcp_client: TestClient,
    settings: Settings,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    _, _, cid, foreign_cid = mcp_authorities
    service = RecordService(runtime)
    own = service.create(browser(accounts[0]), "Synthetic grant target", "", uuid4())
    foreign = service.create(browser(accounts[1]), "Foreign synthetic target", "", uuid4())
    mcp_client.cookies.set(SESSION_COOKIE, accounts[0].token)
    auth = headers(settings, accounts[0])
    body = {"record_id": str(own.id), "expected_version": 1}
    assert mcp_client.post(f"/api/mcp/connections/{cid}/grants", json=body).status_code == 403
    assert (
        mcp_client.post(
            f"/api/mcp/connections/{foreign_cid}/grants", json=body, headers=auth
        ).status_code
        == 404
    )
    assert (
        mcp_client.post(
            f"/api/mcp/connections/{uuid4()}/grants", json=body, headers=auth
        ).status_code
        == 404
    )
    assert (
        mcp_client.post(
            f"/api/mcp/connections/{cid}/grants",
            json={**body, "record_id": str(foreign.id)},
            headers=auth,
        ).status_code
        == 404
    )
    assert (
        mcp_client.post(
            f"/api/mcp/connections/{cid}/grants", json={**body, "expected_version": 2}, headers=auth
        ).status_code
        == 409
    )
    assert (
        mcp_client.post(f"/api/mcp/connections/{cid}/grants", json=body, headers=auth).status_code
        == 204
    )
    listed = mcp_client.get("/api/mcp/connections").json()
    assert len(listed["grants"]) == 1
    assert listed["grants"][0]["record_id"] == str(own.id)
    assert str(foreign.id) not in repr(listed)
    assert (
        mcp_client.request(
            "DELETE", f"/api/mcp/connections/{cid}/grants/{own.id}", json={}
        ).status_code
        == 403
    )


def test_acceptance_and_deletion_are_not_mcp_or_csrf_capabilities(
    mcp_client: TestClient,
    settings: Settings,
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    proposed = ProposalService(RecordService(runtime)).submit(
        a, "Synthetic review", "Plain text", uuid4()
    )
    endpoint = f"/api/mcp/proposals/{proposed.id}"
    assert (
        mcp_client.post(
            endpoint + "/accept",
            json={"expected_version": 1},
            headers={**HEADERS, **headers(settings, accounts[0])},
        ).status_code
        == 401
    )
    mcp_client.cookies.set(SESSION_COOKIE, accounts[1].token)
    assert mcp_client.get("/api/mcp/proposals").json() == []
    assert (
        mcp_client.post(
            endpoint + "/accept",
            json={"expected_version": 1},
            headers=headers(settings, accounts[1]),
        ).status_code
        == 404
    )
    mcp_client.cookies.set(SESSION_COOKIE, accounts[0].token)
    assert mcp_client.post(endpoint + "/accept", json={"expected_version": 1}).status_code == 403
    assert mcp_client.request("DELETE", endpoint, json={"expected_version": 1}).status_code == 403
    response = mcp_client.post(
        endpoint + "/accept", json={"expected_version": 1}, headers=headers(settings, accounts[0])
    )
    assert response.status_code == 200
    result = response.json()
    assert result["source"]["proposal_id"] == str(proposed.id)
    assert mcp_client.get("/api/mcp/connections").json()["grants"] == []
    assert (
        mcp_client.post(
            endpoint + "/accept",
            json={"expected_version": 1},
            headers=headers(settings, accounts[0]),
        ).status_code
        == 409
    )
