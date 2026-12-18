"""Resolver faults exercise the real HTTPX path and real transaction rollback."""

import asyncio.constants
import socket
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text

from keeptabs.config import Settings
from keeptabs.mcp import tokens
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.mcp.deadline import AuthenticationBusy, BoundedExchange
from keeptabs.mcp.tokens import Introspector, TokenIdentity
from keeptabs.records.authorization import AccessDenied
from keeptabs.records.proposals import ProposalService
from keeptabs.records.service import RecordService
from tests.security.conftest import Account
from tests.security.test_mcp_isolation import mcp_authorities as mcp_authorities
from tests.security.test_mcp_proposals import permit_proposals
from tests.security.test_mcp_tokens import mcp_settings as mcp_settings


def hostname_settings(settings: Settings) -> Settings:
    values = settings.model_dump()
    values["app_origin"] = settings.app_origin.replace("localhost", "127.0.0.1")
    for field in (
        "oidc_issuer",
        "oidc_authorization_endpoint",
        "oidc_token_endpoint",
        "oidc_jwks_uri",
    ):
        values[field] = str(values[field]).replace("127.0.0.1", "localhost")
    values["mcp"]["introspection_endpoint"] = values["mcp"]["introspection_endpoint"].replace(
        "127.0.0.1", "localhost"
    )
    return Settings.model_validate(values)


@pytest.fixture
def stalled_dns(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, threading.Event]:
    entered, release = threading.Event(), threading.Event()
    original = socket.getaddrinfo

    def stalled(
        host: str | bytes | None,
        port: str | bytes | int | None,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> Sequence[tuple[object, ...]]:
        if host in ("localhost", b"localhost"):
            entered.set()
            if not release.wait(3):
                raise OSError("Synthetic resolver release deadline")
        return original(host, port, family, type, proto, flags)

    # Fault only the actual resolver boundary; transport/TLS and PG are unchanged.
    monkeypatch.setattr(socket, "getaddrinfo", stalled)
    return entered, release


def test_hostname_dns_cannot_extend_caller_deadline(
    mcp_settings: Settings,
    stalled_dns: tuple[threading.Event, threading.Event],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, release = stalled_dns
    budget = BoundedExchange(1)
    monkeypatch.setattr(tokens, "EXCHANGES", budget)
    monkeypatch.setattr(tokens, "INTROSPECTION_DEADLINE_SECONDS", 0.15)
    # Exercise Runner abandoning its executor join without waiting five minutes.
    monkeypatch.setattr(asyncio.constants, "THREAD_JOIN_TIMEOUT", 0.01)
    joined = threading.Event()
    original_join = asyncio.BaseEventLoop.shutdown_default_executor

    async def observe_join(loop: asyncio.BaseEventLoop, timeout: float | None = None) -> None:
        await original_join(loop, timeout)
        joined.set()

    monkeypatch.setattr(asyncio.BaseEventLoop, "shutdown_default_executor", observe_join)

    def exercise() -> None:
        try:
            started = time.monotonic()
            with pytest.raises(AccessDenied):
                Introspector(hostname_settings(mcp_settings)).verify("synthetic-token")
            elapsed = time.monotonic() - started
            assert entered.is_set()
            assert not release.is_set()
            assert elapsed < 0.6
            assert joined.wait(1)  # Prove Runner abandoned its join before checking admission.
            # Cleanup still owns admission even after Runner abandons its join.
            with pytest.raises(AuthenticationBusy):
                budget.run(lambda: "must not run", 0.1)
            release.set()
            # The sentinel runs only after the held worker and its callback finish.
            budget.executor.submit(lambda: None).result(timeout=1)
            assert budget.run(lambda: "recovered", 1) == "recovered"
        finally:
            release.set()
            budget.executor.shutdown(wait=True)

    with pytest.warns(RuntimeWarning, match="executor did not finishing joining"):
        exercise()


def test_resolver_timeout_rolls_back_private_proposal_before_cleanup(
    runtime: Engine,
    operator: Engine,
    mcp_settings: Settings,
    accounts: tuple[Account, Account],
    mcp_authorities: tuple[MCPAuthority, MCPAuthority, UUID, UUID],
    stalled_dns: tuple[threading.Event, threading.Event],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, _, cid, _ = mcp_authorities
    permit_proposals(operator, a, cid)
    entered, release = stalled_dns
    budget = BoundedExchange(1)
    monkeypatch.setattr(tokens, "EXCHANGES", budget)
    monkeypatch.setattr(tokens, "INTROSPECTION_DEADLINE_SECONDS", 0.15)
    original = a.introspector.verify
    calls = 0

    def verify(token: str) -> TokenIdentity:
        nonlocal calls
        calls += 1
        if calls == 1:
            return original(token)
        return Introspector(hostname_settings(mcp_settings)).verify(token)

    monkeypatch.setattr(a.introspector, "verify", verify)
    request = uuid4()
    try:
        with pytest.raises(AccessDenied):
            ProposalService(RecordService(runtime)).submit(a, "Synthetic DNS rollback", "", request)
        assert entered.is_set()
        assert not release.is_set()
        # Both the payload and its audit have rolled back while DNS is still held.
        with operator.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT count(*) FROM auth.events WHERE request_id=:r"), {"r": request}
                ).scalar_one()
                == 0
            )
            assert (
                connection.execute(
                    text("SELECT count(*) FROM public.record_proposals WHERE owner_id=:u"),
                    {"u": accounts[0].user_id},
                ).scalar_one()
                == 0
            )
        # Revocation does not wait for resolver cleanup to release authority locks.
        with operator.begin() as connection:
            connection.exec_driver_sql("SET LOCAL lock_timeout='300ms'")
            connection.execute(
                text("UPDATE auth.mcp_connections SET revoked=true WHERE id=:c"), {"c": cid}
            )
    finally:
        release.set()
        budget.executor.shutdown(wait=True)


def test_timed_out_exchanges_have_bounded_capacity_and_discard_late_results() -> None:
    release = threading.Event()
    entered = threading.Barrier(3)
    budget = BoundedExchange(2)

    def delayed() -> str:
        entered.wait(timeout=2)
        assert release.wait(3)
        return "late identity must not be reused"

    def request() -> None:
        with pytest.raises(TimeoutError):
            budget.run(delayed, 0.15)

    try:
        with ThreadPoolExecutor(max_workers=2) as callers:
            requests = [callers.submit(request) for _ in range(2)]
            entered.wait(timeout=2)
            for completed in requests:
                completed.result(timeout=1)
            with pytest.raises(AuthenticationBusy):
                budget.run(lambda: "unbounded queue", 0.1)
    finally:
        release.set()
        budget.executor.shutdown(wait=True)
    fresh = BoundedExchange(1)
    try:
        assert fresh.run(lambda: "fresh result", 1) == "fresh result"
    finally:
        fresh.executor.shutdown(wait=True)
