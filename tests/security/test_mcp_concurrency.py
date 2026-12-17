"""Real PostgreSQL barriers exercise authority, consent and disclosure lock order."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text

from keeptabs.auth.browser import SESSION_COOKIE
from keeptabs.config import Settings
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.mcp.tokens import TokenIdentity
from keeptabs.records.authorization import Action
from keeptabs.records.service import RecordService
from tests.security.conftest import Account
from tests.security.test_mcp_isolation import browser, grant
from tests.security.test_mcp_isolation import mcp_authorities as mcp_authorities
from tests.security.test_mcp_protocol import mcp_client as mcp_client


def wait_blocked(operator: Engine, pid: int) -> None:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        with operator.connect() as connection:
            blocked = connection.execute(
                text("SELECT cardinality(pg_blocking_pids(:p))>0"), {"p": pid}
            ).scalar_one()
        if blocked:
            return
        time.sleep(0.01)
    raise AssertionError("Expected a real PostgreSQL lock wait")


def test_initial_introspection_precedes_pool_checkout(
    runtime: Engine,
    monkeypatch: pytest.MonkeyPatch,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, _, _ = mcp_authorities
    checkouts: list[bool] = []
    calls = 0
    original = a.introspector.verify

    def checked(token: str) -> TokenIdentity:
        nonlocal calls
        if calls == 0:
            assert checkouts == []
        else:
            assert checkouts == [True]
        calls += 1
        return original(token)

    def checkout(*args: object) -> None:
        checkouts.append(True)

    event.listen(runtime, "checkout", checkout)
    monkeypatch.setattr(a.introspector, "verify", checked)
    try:
        assert RecordService(runtime).listing(a, uuid4()).records == []
        assert calls == 2
    finally:
        event.remove(runtime, "checkout", checkout)


def test_same_session_consent_does_not_upgrade_workspace_lock(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    service = RecordService(runtime)
    ready = threading.Event()
    release = threading.Event()
    second_ready = threading.Event()
    pids: list[int] = []

    def consent() -> None:
        with service.transaction(browser(accounts[0]), Action.EDIT, uuid4()) as (connection, _):
            ready.set()
            assert release.wait(4)
            assert (
                connection.execute(
                    text("SELECT auth.mcp_consent('synthetic-client',false,:r)"), {"r": uuid4()}
                ).scalar_one()
                is not None
            )

    def second_request() -> None:
        with runtime.begin() as connection:
            pids.append(connection.execute(text("SELECT pg_backend_pid()")).scalar_one())
            second_ready.set()
            browser(accounts[0]).require(connection, Action.READ, uuid4())

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(consent)
        assert ready.wait(2)
        second = workers.submit(second_request)
        try:
            assert second_ready.wait(2)
            wait_blocked(operator, pids[0])
        finally:
            release.set()
        first.result(timeout=5)
        second.result(timeout=5)


def test_regrant_locks_connection_before_removing_stale_grant(
    operator: Engine,
    runtime: Engine,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    service = RecordService(runtime)
    record = service.create(browser(accounts[0]), "Synthetic old", "", uuid4())
    assert grant(runtime, accounts[0], cid, record.id, 1)
    service.edit(browser(accounts[0]), record.id, 1, "Synthetic new", "", uuid4())
    with operator.begin() as connection:
        connection.exec_driver_sql("""
CREATE FUNCTION auth.test_pause_grant() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN PERFORM pg_advisory_xact_lock(551217); RETURN NEW; END; $$;
CREATE TRIGGER aaa_test_pause_grant BEFORE INSERT ON auth.mcp_grants
FOR EACH ROW EXECUTE FUNCTION auth.test_pause_grant();
""")
    try:
        with operator.connect().execution_options(isolation_level="AUTOCOMMIT") as barrier:
            barrier.execute(text("SELECT pg_advisory_lock(551217)"))
            with ThreadPoolExecutor(max_workers=2) as workers:
                granting = workers.submit(grant, runtime, accounts[0], cid, record.id, 2)
                try:
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        if barrier.execute(
                            text(
                                "SELECT count(*) FROM pg_locks WHERE locktype='advisory' "
                                "AND objid=551217 AND NOT granted"
                            )
                        ).scalar_one():
                            break
                        time.sleep(0.01)
                    else:
                        raise AssertionError("Grant did not reach barrier")
                    pids: list[int] = []
                    started = threading.Event()

                    def read() -> int:
                        with runtime.begin() as connection:
                            pids.append(
                                connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
                            )
                            started.set()
                            a.require(connection, Action.READ, uuid4())
                            return service.snapshot(
                                connection, accounts[0].principal, record.id, lock=True
                            ).version

                    reading = workers.submit(read)
                    assert started.wait(2)
                    wait_blocked(operator, pids[0])
                finally:
                    barrier.execute(text("SELECT pg_advisory_unlock(551217)"))
                assert granting.result(timeout=5)
                assert reading.result(timeout=5) == 2
    finally:
        with operator.begin() as connection:
            connection.exec_driver_sql(
                "DROP TRIGGER aaa_test_pause_grant ON auth.mcp_grants; "
                "DROP FUNCTION auth.test_pause_grant()"
            )


def test_browser_revocation_outwaits_slow_final_authorization(
    mcp_client: TestClient,
    settings: Settings,
    runtime: Engine,
    accounts: tuple[Account, Account],
    monkeypatch: pytest.MonkeyPatch,
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
) -> None:
    a, _, cid, _ = mcp_authorities
    service = RecordService(runtime)
    entered = threading.Event()
    original = a.introspector.verify
    calls = 0

    def slow(token: str) -> TokenIdentity:
        nonlocal calls
        calls += 1
        if calls == 2:
            entered.set()
            # Exceeds the normal 3s DB lock wait, below the AS's 5s total bound.
            time.sleep(4.8)
        return original(token)

    monkeypatch.setattr(a.introspector, "verify", slow)
    mcp_client.cookies.set(SESSION_COOKIE, accounts[0].token)
    with ThreadPoolExecutor(max_workers=1) as workers:
        reading = workers.submit(service.listing, a, uuid4())
        assert entered.wait(2)
        response = mcp_client.post(
            f"/api/mcp/connections/{cid}/revoke",
            json={},
            headers={"Origin": settings.app_origin, "X-CSRF-Token": accounts[0].csrf},
        )
        assert response.status_code == 204
        assert reading.result(timeout=2).records == []


def test_runtime_timeouts_exceed_revocation_and_as_bounds(runtime: Engine) -> None:
    with runtime.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT name,setting::int FROM pg_settings "
                "WHERE name IN ('statement_timeout','idle_in_transaction_session_timeout')"
            )
        ).all()
        values = {row.name: row.setting for row in rows}
        assert values["statement_timeout"] > 7000
        assert values["idle_in_transaction_session_timeout"] > 5000
