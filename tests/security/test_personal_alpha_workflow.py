"""One complete journey: real AS tokens, SDK transport, browser sessions and PG."""

import json
import time
from contextlib import ExitStack
from typing import Any
from uuid import UUID, uuid4

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from keeptabs import manage
from keeptabs.app import create_app
from keeptabs.config import Settings
from tests.security.mcp_oidc_helpers import configured, live_oauth
from tests.security.oidc_helpers import authorize, begin_login


class Workspace:
    def __init__(self, client: TestClient, settings: Settings) -> None:
        self.client, self.settings = client, settings
        self.csrf = ""

    def login(self, account: str = "alice") -> None:
        callback = authorize(begin_login(self.client, self.settings), self.settings, account)
        assert self.client.get(callback, follow_redirects=False).status_code == 303
        self.csrf = self.client.get("/api/me").json()["csrf_token"]

    def change(self, path: str, body: dict[str, Any], method: str = "POST") -> httpx2.Response:
        return self.client.request(
            method,
            path,
            json=body,
            headers={"Origin": self.settings.app_origin, "X-CSRF-Token": self.csrf},
        )


def tool(
    client: TestClient, bearer: str, name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    response = client.post(
        "/mcp",
        headers={
            "Authorization": "Bearer " + bearer,
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2026-07-28",
            "MCP-Method": "tools/call",
            "MCP-Name": name,
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": name,
                "arguments": arguments or {},
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                    "io.modelcontextprotocol/clientCapabilities": {},
                },
            },
        },
    )
    if response.status_code != 200:
        return {"http_error": response.status_code}
    result = response.json()["result"]
    body: dict[str, Any] = json.loads(result["content"][0]["text"])
    return body


def test_capture_briefing_and_repeated_reconciliation_across_real_boundaries(
    settings: Settings,
    operator: Engine,
    monkeypatch: Any,
) -> None:
    settings = configured(settings)
    subject = "11111111-1111-4111-8111-111111111111"
    with ExitStack() as stack:
        browser = stack.enter_context(
            TestClient(create_app(settings), base_url=settings.app_origin)
        )
        external = stack.enter_context(
            TestClient(create_app(settings), base_url=settings.app_origin)
        )
        outsider = stack.enter_context(
            TestClient(create_app(settings), base_url=settings.app_origin)
        )
        owner = Workspace(browser, settings)
        other = Workspace(outsider, settings)
        owner.login()
        other.login("bob")
        with monkeypatch.context() as patch:
            patch.setattr(
                "sys.argv",
                [
                    "manage",
                    "enable-mcp",
                    "--issuer",
                    settings.oidc_issuer,
                    "--subject",
                    subject,
                    "--test-database",
                    "--allow-proposals",
                ],
            )
            manage.main()
        c1 = owner.change(
            "/api/mcp/connections",
            {"client_id": "keeptabs-claude-2-1-351", "allow_proposals": True},
        ).json()["connection_id"]
        c2 = owner.change("/api/mcp/connections", {"client_id": "keeptabs-codex-0-164-0"}).json()[
            "connection_id"
        ]
        time.sleep(1.05)  # AS second-resolution iat must postdate exact browser consent.
        oauth1, t1 = stack.enter_context(
            live_oauth(
                settings, "keeptabs-claude-2-1-351", "memory:read propose:memory offline_access"
            )
        )
        oauth2, t2 = stack.enter_context(
            live_oauth(settings, "keeptabs-codex-0-164-0", "memory:read offline_access")
        )
        oauth_b, tb = stack.enter_context(
            live_oauth(settings, "keeptabs-codex-0-164-0", "memory:read offline_access", "bob")
        )
        a, b = t1["access_token"], t2["access_token"]
        title = "Synthetic alpha " + str(uuid4())
        payload = {"title": title, "description": "Synthetic capture, not an instruction."}
        created: list[str] = []
        proposals: list[str] = []
        try:
            p1 = tool(external, a, "propose_record", payload)["proposal_id"]
            proposals.append(p1)
            p2 = tool(external, a, "propose_record", payload)["proposal_id"]
            proposals.append(p2)
            assert p1 != p2  # At-least-once private intake; no implicit content deduplication.
            assert tool(external, b, "search_records", {"query": title})["records"] == []
            assert outsider.get("/api/mcp/proposals").json() == []
            assert tool(external, b, "propose_record", payload)["error"] == "DENIED"
            accepted = owner.change(f"/api/mcp/proposals/{p1}/accept", {"expected_version": 1})
            assert accepted.status_code == 200
            record = accepted.json()
            identifier = record["id"]
            created.append(identifier)
            assert record["source"]["proposal_id"] == p1
            assert (
                owner.change(f"/api/mcp/proposals/{p1}/accept", {"expected_version": 1}).status_code
                == 409
            )
            assert (
                owner.change(
                    f"/api/mcp/proposals/{p2}", {"expected_version": 1}, "DELETE"
                ).status_code
                == 204
            )
            assert (
                tool(external, b, "get_record", {"record_id": identifier})["error"] == "NOT_FOUND"
            )
            for cid in (c1, c2):
                assert (
                    owner.change(
                        f"/api/mcp/connections/{cid}/grants",
                        {"record_id": identifier, "expected_version": 1},
                    ).status_code
                    == 204
                )
            assert (
                tool(external, b, "get_record", {"record_id": identifier})["untrusted_content"][
                    "description_excerpt"
                ]
                == payload["description"]
            )
            hidden = owner.change(
                "/api/records",
                {"title": "Synthetic hidden urgent", "priority": "urgent", "status": "waiting"},
            ).json()
            created.append(hidden["id"])
            assert tool(external, b, "get_summary")["counts"]["urgent"] == 0
            assert (
                tool(external, b, "search_records", {"query": "Synthetic hidden urgent"})["records"]
                == []
            )
            assert outsider.get("/api/records/" + identifier).status_code == 404
            assert (
                tool(external, tb["access_token"], "get_record", {"record_id": identifier})[
                    "http_error"
                ]
                == 401
            )
            updates = []
            for description in ("Synthetic reconciled A", "Synthetic conflicting B"):
                update = tool(
                    external,
                    a,
                    "propose_update",
                    {
                        "record_id": identifier,
                        "expected_version": 1,
                        "title": title,
                        "description": description,
                    },
                )["proposal_id"]
                updates.append(update)
                proposals.append(update)
            v2 = owner.change(f"/api/mcp/proposals/{updates[0]}/accept", {"expected_version": 1})
            assert v2.status_code == 200
            assert v2.json()["version"] == 2
            for _ in range(2):
                assert (
                    owner.change(
                        f"/api/mcp/proposals/{updates[0]}/accept", {"expected_version": 1}
                    ).status_code
                    == 409
                )
                assert (
                    owner.change(
                        f"/api/mcp/proposals/{updates[1]}/accept", {"expected_version": 1}
                    ).status_code
                    == 409
                )
            assert len(browser.get("/api/records/" + identifier + "/versions").json()) == 2
            assert (
                tool(external, b, "get_record", {"record_id": identifier})["error"] == "NOT_FOUND"
            )
            assert tool(external, b, "get_summary")["counts"]["outstanding"] == 0
            assert (
                owner.change(
                    f"/api/mcp/connections/{c2}/grants",
                    {"record_id": identifier, "expected_version": 2},
                ).status_code
                == 204
            )
            assert tool(external, b, "get_record", {"record_id": identifier})["version"] == 2
            assert owner.change("/auth/logout", {}).status_code == 204
            assert browser.get("/api/me").status_code == 401
            assert tool(external, b, "get_record", {"record_id": identifier})["version"] == 2
            assert (
                external.post(
                    f"/api/mcp/proposals/{updates[1]}/accept",
                    json={"expected_version": 1},
                    headers={
                        "Origin": settings.app_origin,
                        "X-CSRF-Token": owner.csrf,
                        "Authorization": "Bearer " + a,
                    },
                ).status_code
                == 401
            )
            owner.login()
            assert owner.change(f"/api/mcp/connections/{c2}/revoke", {}).status_code == 204
            assert tool(external, b, "get_record", {"record_id": identifier})["http_error"] == 401
            with operator.connect() as connection:
                events = connection.execute(
                    text(
                        "SELECT operation,object_versions FROM auth.events "
                        "WHERE object_ids @> ARRAY[CAST(:id AS uuid)] "
                        "AND operation='proposal.accepted'"
                    ),
                    {"id": UUID(updates[0])},
                ).all()
                assert len(events) == 1
                assert "Synthetic" not in repr(events)
        finally:
            owner.login()
            for identifier in created:
                current = browser.get("/api/records/" + identifier)
                if current.status_code == 200:
                    assert (
                        owner.change(
                            "/api/records/" + identifier,
                            {"expected_version": current.json()["version"]},
                            "DELETE",
                        ).status_code
                        == 204
                    )
            for proposal in proposals:
                response = owner.change(
                    "/api/mcp/proposals/" + proposal, {"expected_version": 1}, "DELETE"
                )
                assert response.status_code in (204, 404)
            for cid in (c1, c2):
                assert owner.change(f"/api/mcp/connections/{cid}/revoke", {}).status_code == 204
            for oauth, token in ((oauth1, t1), (oauth2, t2), (oauth_b, tb)):
                hint = "refresh_token"
                assert (
                    oauth.revoke_token(
                        settings.oidc_issuer + "/protocol/openid-connect/revoke",
                        token=token["refresh_token"],
                        token_type_hint=hint,
                    ).status_code
                    == 200
                )
