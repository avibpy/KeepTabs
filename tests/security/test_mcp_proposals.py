"""Private intake, browser-only CAS acceptance and real PostgreSQL audit atomicity."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from keeptabs.db.store import Principal
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.records.authorization import AccessDenied, Action
from keeptabs.records.organization import Organization
from keeptabs.records.proposals import ProposalService
from keeptabs.records.service import RecordMissing, RecordService, VersionConflict
from tests.security.conftest import Account
from tests.security.test_mcp_isolation import SyntheticAS, browser, grant
from tests.security.test_mcp_isolation import mcp_authorities as mcp_authorities


def permit_proposals(operator: Engine, authority: MCPAuthority, cid: UUID) -> None:
    assert isinstance(authority.introspector, SyntheticAS)
    authority.introspector.scopes = frozenset({"memory:read", "propose:memory"})
    with operator.begin() as connection:
        connection.execute(
            text("UPDATE auth.mcp_connections SET allow_proposals=true WHERE id=:id"), {"id": cid}
        )
        connection.execute(
            text(
                "UPDATE auth.mcp_policies SET allow_proposals=true WHERE "
                "tenant_id=(SELECT tenant_id FROM auth.mcp_connections WHERE id=:id)"
            ),
            {"id": cid},
        )


def test_private_proposal_acceptance_and_exact_new_version_grant(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, b, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    records = RecordService(runtime)
    proposals = ProposalService(records)
    before = len(records.listing(browser(accounts[0]), uuid4()).records)
    proposed = proposals.submit(
        a,
        "Synthetic <script>do not execute</script>",
        "![remote](https://invalid.example/image)\nDROP TABLE records;",
        uuid4(),
    )
    assert len(records.listing(browser(accounts[0]), uuid4()).records) == before
    assert proposed.connection_id == cid
    with pytest.raises(AccessDenied):
        proposals.accept(a, proposed.id, uuid4())
    with pytest.raises(RecordMissing):
        proposals.accept(browser(accounts[1]), proposed.id, uuid4())
    result = proposals.accept(browser(accounts[0]), proposed.id, uuid4())
    assert result.title == proposed.title
    assert result.description == proposed.description
    assert result.source.proposal_id == proposed.id
    assert result.source.connection_id == cid
    assert result.source.configured_client_id == "synthetic-client"
    assert result.source.actor_id == accounts[0].user_id
    assert result.source.trust == "untrusted"
    assert records.listing(a, uuid4()).records == []
    with pytest.raises(RecordMissing):
        records.read(b, result.id, uuid4())
    assert grant(runtime, accounts[0], cid, result.id, result.version)
    assert records.read(a, result.id, uuid4()).id == result.id
    with pytest.raises(VersionConflict):
        proposals.accept(browser(accounts[0]), proposed.id, uuid4())


def test_stale_update_proposals_never_mutate_and_acceptance_uses_shared_service(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    records = RecordService(runtime)
    proposals = ProposalService(records)
    owner = browser(accounts[0])
    record = records.create(
        owner,
        "Synthetic original",
        "private",
        uuid4(),
        organization_fields=Organization(
            record_type="task", status="waiting", priority="high", tags=["private"]
        ),
    )
    assert grant(runtime, accounts[0], cid, record.id, 1)
    with pytest.raises(VersionConflict):
        proposals.submit(a, "Bad stale", "", uuid4(), target=record.id, version=2)
    proposal = proposals.submit(a, "Suggested", "replacement", uuid4(), target=record.id, version=1)
    assert proposal.target_version_id == record.version_id
    assert records.read(owner, record.id, uuid4()).title == "Synthetic original"
    accepted = proposals.accept(owner, proposal.id, uuid4())
    assert accepted.version == 2
    assert accepted.status == "waiting"
    assert accepted.tags == ["private"]
    assert records.read(owner, record.id, uuid4(), version=1).title == "Synthetic original"
    with pytest.raises(RecordMissing):
        records.read(a, record.id, uuid4())
    assert grant(runtime, accounts[0], cid, record.id, 2)
    stale = proposals.submit(a, "Later proposal", "", uuid4(), target=record.id, version=2)
    records.edit(owner, record.id, 2, "Browser changed", "", uuid4())
    with pytest.raises(VersionConflict):
        proposals.accept(owner, stale.id, uuid4())
    assert records.read(owner, record.id, uuid4()).title == "Browser changed"


@pytest.mark.parametrize("missing", ["token", "connection", "policy", "read"])
def test_proposal_scope_intersection(
    operator: Engine,
    runtime: Engine,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
    missing: str,
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    assert isinstance(a.introspector, SyntheticAS)
    if missing in {"token", "read"}:
        a.introspector.scopes = frozenset(
            {"memory:read"} if missing == "token" else {"propose:memory"}
        )
    else:
        with operator.begin() as connection:
            statement = (
                "UPDATE auth.mcp_connections SET allow_proposals=false WHERE id=:id"
                if missing == "connection"
                else "UPDATE auth.mcp_policies SET allow_proposals=false "
                "WHERE tenant_id=(SELECT tenant_id FROM auth.mcp_connections WHERE id=:id)"
            )
            connection.execute(text(statement), {"id": cid})
    with pytest.raises(AccessDenied):
        ProposalService(RecordService(runtime)).submit(a, "Denied synthetic", "", uuid4())


def test_intake_and_audit_roll_back_on_final_revocation(
    operator: Engine,
    runtime: Engine,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    request = uuid4()

    class RevokedAtCommit:
        channel = "mcp"

        def require(
            self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
        ) -> Principal:
            if not touch:
                raise AccessDenied
            return a.require(connection, action, request_id, touch=touch)

    with pytest.raises(AccessDenied):
        ProposalService(RecordService(runtime)).submit(
            RevokedAtCommit(), "Rollback synthetic", "", request
        )
    with operator.begin() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM auth.events WHERE request_id=:r AND "
                    "operation='proposal.submitted'"
                ),
                {"r": request},
            ).scalar_one()
            == 0
        )


def test_audit_failure_rolls_back_payload(
    operator: Engine,
    runtime: Engine,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    with operator.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE auth.events ADD CONSTRAINT synthetic_reject_proposals "
                "CHECK(operation<>'proposal.submitted') NOT VALID"
            )
        )
    try:
        with pytest.raises(DBAPIError):
            ProposalService(RecordService(runtime)).submit(a, "Rollback synthetic", "", uuid4())
    finally:
        with operator.begin() as connection:
            connection.execute(
                text("ALTER TABLE auth.events DROP CONSTRAINT synthetic_reject_proposals")
            )
    with runtime.begin() as connection:
        a.require(connection, Action.READ, uuid4())
        assert (
            connection.execute(text("SELECT count(*) FROM public.record_proposals")).scalar_one()
            == 0
        )


def test_immutable_payload_privileges_and_permanent_deletion(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    records = RecordService(runtime)
    proposals = ProposalService(records)
    owner = browser(accounts[0])
    proposal = proposals.submit(
        a, "Synthetic sensitive payload", "Synthetic historical payload", uuid4()
    )
    record = proposals.accept(owner, proposal.id, uuid4())
    with runtime.begin() as connection:
        owner.require(connection, Action.READ, uuid4())
        for statement in (
            "UPDATE public.record_proposals SET title='overwrite' WHERE id=:id",
            "DELETE FROM public.record_proposals WHERE id=:id",
            "UPDATE public.record_proposals SET id=gen_random_uuid() WHERE id=:id",
        ):
            with pytest.raises(DBAPIError), connection.begin_nested():
                connection.execute(text(statement), {"id": proposal.id})
    request = uuid4()
    records.purge(owner, record.id, 1, request)
    with pytest.raises(RecordMissing):
        proposals.read(owner, proposal.id, uuid4())
    with runtime.begin() as connection:
        owner.require(connection, Action.READ, uuid4())
        row = connection.execute(
            text("SELECT title,description,purged FROM public.record_proposals WHERE id=:id"),
            {"id": proposal.id},
        ).one()
        assert row == (None, None, True)
        assert (
            connection.execute(
                text("SELECT count(*) FROM public.record_versions WHERE record_id=:id"),
                {"id": record.id},
            ).scalar_one()
            == 0
        )
    with operator.begin() as connection:
        audit = (
            connection.execute(
                text(
                    "SELECT operation,connection_id,object_ids::text,object_versions::text "
                    "FROM auth.events WHERE request_id=:r"
                ),
                {"r": request},
            )
            .mappings()
            .all()
        )
        assert any(row["operation"] == "proposal.deleted" for row in audit)
        assert "Synthetic sensitive payload" not in repr(audit)
