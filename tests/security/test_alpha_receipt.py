"""Real PG intake with synthetic AS expiry after its pre-commit authorization."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text

from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.mcp.gateway import Gateway
from keeptabs.mcp.models import ProposeRecord
from keeptabs.mcp.tokens import TokenIdentity
from keeptabs.records.authorization import AccessDenied
from tests.security.conftest import Account
from tests.security.test_mcp_isolation import browser
from tests.security.test_mcp_isolation import mcp_authorities as mcp_authorities
from tests.security.test_mcp_proposals import permit_proposals


def test_receipt_survives_synthetic_post_commit_as_expiry(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority, _, cid, _ = mcp_authorities
    permit_proposals(operator, authority, cid)
    verify = authority.introspector.verify
    calls = 0

    def expires_after_commit(token: str) -> TokenIdentity:
        nonlocal calls
        calls += 1
        if calls > 2:
            raise AccessDenied
        return verify(token)

    monkeypatch.setattr(authority.introspector, "verify", expires_after_commit)
    request = uuid4()
    result = Gateway(runtime, authority.introspector).execute(
        authority, "propose_record", ProposeRecord(title="Synthetic receipt"), request
    )
    assert calls == 2  # Entry authorization and pre-commit reauthorization both remain.
    assert result["kind"] == "proposal_receipt"
    assert UUID(result["proposal_id"]) in {
        proposal.id
        for proposal in Gateway(runtime, authority.introspector).proposals.listing(
            browser(accounts[0]), uuid4()
        )
    }
    with operator.connect() as connection:
        events = (
            connection.execute(
                text("SELECT operation FROM auth.events WHERE request_id=:r"), {"r": request}
            )
            .scalars()
            .all()
        )
        assert events == ["proposal.submitted"]
