"""Real PostgreSQL MCP RLS/connection isolation; only AS responses are synthetic."""

from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from keeptabs.auth.browser import digest
from keeptabs.config import Settings
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.mcp.tokens import Introspector, TokenIdentity
from keeptabs.records.authorization import AccessDenied, Action, BrowserSession
from keeptabs.records.service import RecordMissing, RecordService
from tests.security.conftest import Account


class SyntheticAS(Introspector):
    def __init__(
        self,
        settings: Settings,
        subject: str,
        *,
        scopes: frozenset[str] = frozenset({"memory:read"}),
    ) -> None:
        super().__init__(settings)
        self.subject = subject
        self.scopes = scopes

    def verify(self, token: str) -> TokenIdentity:
        return TokenIdentity(
            self.settings.oidc_issuer,
            self.subject,
            "synthetic-client",
            self.scopes,
            2147483647,
            2147483047,
        )


@pytest.fixture
def mcp_authorities(
    operator: Engine, runtime: Engine, settings: Settings, accounts: tuple[Account, Account]
) -> Iterator[tuple[MCPAuthority, MCPAuthority, UUID, UUID]]:
    ids = (uuid4(), uuid4())
    with operator.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth.mcp_clients(client_id) VALUES('synthetic-client') "
                "ON CONFLICT DO NOTHING"
            )
        )
        for account, cid in zip(accounts, ids, strict=True):
            connection.execute(
                text("INSERT INTO auth.mcp_policies(tenant_id,enabled) VALUES(:tenant,true)"),
                {"tenant": account.tenant_id},
            )
            connection.execute(
                text(
                    "INSERT INTO auth.mcp_connections(id,tenant_id,owner_id,client_id) "
                    "VALUES(:id,:tenant,:owner,'synthetic-client')"
                ),
                {"id": cid, "tenant": account.tenant_id, "owner": account.user_id},
            )
    yield (
        MCPAuthority(SyntheticAS(settings, accounts[0].subject), "synthetic-token"),
        MCPAuthority(SyntheticAS(settings, accounts[1].subject), "synthetic-token"),
        *ids,
    )
    with operator.begin() as connection:
        for account in accounts:
            connection.execute(
                text(
                    "SELECT set_config('keeptabs.tenant_id',:t,true), "
                    "set_config('keeptabs.user_id',:u,true),set_config('keeptabs.channel','browser',true)"
                ),
                {"t": str(account.tenant_id), "u": str(account.user_id)},
            )
            connection.execute(
                text("UPDATE public.workspaces SET active=true WHERE id=:t"),
                {"t": account.tenant_id},
            )
            connection.execute(
                text("UPDATE auth.users SET active=true WHERE id=:u"), {"u": account.user_id}
            )
            for statement in (
                "DELETE FROM auth.mcp_grants WHERE tenant_id=:t",
                "DELETE FROM public.record_versions WHERE tenant_id=:t",
                "DELETE FROM public.record_proposals WHERE tenant_id=:t",
                "DELETE FROM auth.mcp_connections WHERE tenant_id=:t",
                "DELETE FROM auth.mcp_policies WHERE tenant_id=:t",
            ):
                connection.execute(text(statement), {"t": account.tenant_id})


def browser(account: Account) -> BrowserSession:
    return BrowserSession(digest(account.token))


def grant(runtime: Engine, account: Account, cid: UUID, record: UUID, version: int) -> bool:
    with runtime.begin() as connection:
        browser(account).require(connection, Action.READ, uuid4())
        return bool(
            connection.execute(
                text("SELECT auth.mcp_grant(:cid,:id,:version,:r)"),
                {"cid": cid, "id": record, "version": version, "r": uuid4()},
            ).scalar_one()
        )


def test_mcp_exact_grants_filter_before_search_count_and_history(
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    alice, bob = accounts
    a, b, cid, _ = mcp_authorities
    service = RecordService(runtime)
    first = service.create(browser(alice), "Synthetic visible", "safe", uuid4())
    hidden = service.create(browser(alice), "Synthetic hidden", "private", uuid4())
    foreign = service.create(browser(bob), "Synthetic foreign", "private", uuid4())
    assert service.listing(a, uuid4()).records == []
    assert service.counts(a, uuid4()).outstanding == 0
    assert grant(runtime, alice, cid, first.id, first.version)
    assert not grant(runtime, alice, cid, foreign.id, foreign.version)
    assert service.read(a, first.id, uuid4()).title == "Synthetic visible"
    assert [r.id for r in service.listing(a, uuid4()).records] == [first.id]
    assert service.counts(a, uuid4()).outstanding == 1
    for authority, identifier in ((a, hidden.id), (a, foreign.id), (b, first.id)):
        with pytest.raises(RecordMissing):
            service.read(authority, identifier, uuid4())
    edited = service.edit(browser(alice), first.id, first.version, "Changed", "", uuid4())
    with pytest.raises(RecordMissing):
        service.read(a, first.id, uuid4())
    assert service.counts(a, uuid4()).outstanding == 0
    assert grant(runtime, alice, cid, edited.id, edited.version)
    with pytest.raises(RecordMissing):
        service.read(a, first.id, uuid4(), version=1)


def test_mcp_no_authoritative_writes_or_browser_credential_substitution(
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    account = accounts[0]
    service = RecordService(runtime)
    record = service.create(browser(account), "Private", "", uuid4())
    assert grant(runtime, account, cid, record.id, 1)
    for action in (Action.CREATE, Action.EDIT, Action.ARCHIVE, Action.PURGE, Action.PROPOSE):
        with pytest.raises(AccessDenied), service.transaction(a, action, uuid4()):
            pass
    with runtime.begin() as connection:
        a.require(connection, Action.READ, uuid4())
        with pytest.raises(DBAPIError), connection.begin_nested():
            connection.execute(
                text("UPDATE public.records SET current_version=current_version+1 WHERE id=:id"),
                {"id": record.id},
            )
    with runtime.begin() as connection:
        assert connection.execute(text("SELECT count(*) FROM public.records")).scalar_one() == 0
        assert (
            connection.execute(
                text("SELECT nullif(current_setting('keeptabs.connection_id',true),'')")
            ).scalar_one()
            is None
        )


@pytest.mark.parametrize("control", ["connection", "tenant", "user", "policy", "client", "grant"])
def test_mcp_current_revocation_and_pool_isolation(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
    control: str,
) -> None:
    a, b, cid, _ = mcp_authorities
    account = accounts[0]
    service = RecordService(runtime)
    record = service.create(browser(account), "Synthetic revocation", "", uuid4())
    assert grant(runtime, account, cid, record.id, 1)
    assert service.read(a, record.id, uuid4()).id == record.id
    statements = {
        "connection": "UPDATE auth.mcp_connections SET revoked=true WHERE id=:cid",
        "tenant": "UPDATE public.workspaces SET active=false WHERE id=:tenant",
        "user": "UPDATE auth.users SET active=false WHERE id=:user",
        "policy": "UPDATE auth.mcp_policies SET enabled=false WHERE tenant_id=:tenant",
        "client": "UPDATE auth.mcp_clients SET enabled=false WHERE client_id='synthetic-client'",
        "grant": "DELETE FROM auth.mcp_grants WHERE connection_id=:cid",
    }
    with operator.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('keeptabs.tenant_id',:t,true), "
                "set_config('keeptabs.user_id',:u,true)"
            ),
            {"t": str(account.tenant_id), "u": str(account.user_id)},
        )
        connection.execute(
            text(statements[control]),
            {"cid": cid, "tenant": account.tenant_id, "user": account.user_id},
        )
    try:
        with pytest.raises((AccessDenied, RecordMissing)):
            service.read(a, record.id, uuid4())
        if control != "client":
            assert service.listing(b, uuid4()).records == []
    finally:
        with operator.begin() as connection:
            connection.execute(
                text("UPDATE auth.mcp_clients SET enabled=true WHERE client_id='synthetic-client'")
            )
