"""Observe PostgreSQL lock waits, rather than merely hoping worker calls overlap."""

import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Connection, Engine, text

from keeptabs.app import digest
from keeptabs.config import Settings
from keeptabs.db.store import Principal
from keeptabs.records.authorization import Action, BrowserSession
from keeptabs.records.organization import Counts, Organization
from keeptabs.records.service import RecordMissing, RecordService, VersionConflict
from tests.security.conftest import Account, session_for


def waiting(connection: Connection, kind: str) -> None:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        count = connection.execute(
            text("SELECT count(*) FROM pg_locks WHERE locktype=:kind AND NOT granted"),
            {"kind": kind},
        ).scalar_one()
        if count:
            return
        time.sleep(0.01)
    pytest.fail("Expected real PostgreSQL lock wait was not observed")


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("edit", "edit"),
        ("edit", "purge"),
        ("purge", "edit"),
        ("archive", "purge"),
        ("purge", "archive"),
    ],
)
def test_purge_and_mutation_both_orderings_are_atomic(
    runtime: Engine,
    operator: Engine,
    settings: Settings,
    accounts: tuple[Account, Account],
    first: str,
    second: str,
) -> None:
    alice, _ = accounts
    one = BrowserSession(digest(alice.token))
    token, _ = session_for(runtime, settings, alice.subject)
    two = BrowserSession(digest(token))
    service = RecordService(runtime)
    record = service.create(one, "Original synthetic title", "Original synthetic body", uuid4())
    with operator.begin() as connection:
        connection.exec_driver_sql("""
CREATE FUNCTION auth.test_pause_inbox() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN PERFORM pg_advisory_xact_lock(551210); RETURN NEW; END; $$;
CREATE TRIGGER test_pause_inbox BEFORE UPDATE ON public.records
FOR EACH ROW EXECUTE FUNCTION auth.test_pause_inbox();
""")

    def mutate(operation: str, access: BrowserSession) -> str:
        try:
            if operation == "edit":
                service.edit(access, record.id, 1, "Changed", "New synthetic body", uuid4())
            elif operation == "archive":
                service.archive(access, record.id, 1, uuid4())
            else:
                service.purge(access, record.id, 1, uuid4())
        except VersionConflict:
            return "conflict"
        return "committed"

    try:
        with operator.connect().execution_options(isolation_level="AUTOCOMMIT") as barrier:
            barrier.execute(text("SELECT pg_advisory_lock(551210)"))
            try:
                with ThreadPoolExecutor(max_workers=2) as workers:
                    winning = workers.submit(mutate, first, one)
                    waiting(barrier, "advisory")
                    losing = workers.submit(mutate, second, two)
                    waiting(barrier, "transactionid")
                    barrier.execute(text("SELECT pg_advisory_unlock(551210)"))
                    assert winning.result(timeout=5) == "committed"
                    assert losing.result(timeout=5) == "conflict"
            finally:
                barrier.execute(text("SELECT pg_advisory_unlock(551210)"))
    finally:
        with operator.begin() as connection:
            connection.exec_driver_sql(
                "DROP TRIGGER test_pause_inbox ON public.records; "
                "DROP FUNCTION auth.test_pause_inbox()"
            )
    with runtime.begin() as connection:
        one.require(connection, Action.READ, uuid4())
        ops = (
            connection.execute(
                text("SELECT operation FROM public.audit_events WHERE object_id=:id ORDER BY id"),
                {"id": record.id},
            )
            .scalars()
            .all()
        )
        assert ops == [
            "record.created",
            "record.deleted"
            if first == "purge"
            else "record.archived"
            if first == "archive"
            else "record.edited",
        ]
        if first == "purge":
            assert (
                connection.execute(
                    text("SELECT count(*) FROM public.record_versions WHERE record_id=:id"),
                    {"id": record.id},
                ).scalar_one()
                == 0
            )
        else:
            assert (
                connection.execute(
                    text("SELECT count(*) FROM public.record_versions WHERE record_id=:id"),
                    {"id": record.id},
                ).scalar_one()
                == 2
            )


class PauseDelivery:
    channel = "browser"

    def __init__(self, session: BrowserSession) -> None:
        self.session = session

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        if not touch:
            connection.execute(text("SELECT pg_advisory_xact_lock(551211)"))
        return self.session.require(connection, action, request_id, touch=touch)


@pytest.mark.parametrize("operation", ["read", "history", "list", "counts", "tags"])
def test_payload_read_serializes_with_permanent_purge(
    runtime: Engine,
    operator: Engine,
    settings: Settings,
    accounts: tuple[Account, Account],
    operation: str,
) -> None:
    alice, _ = accounts
    one = BrowserSession(digest(alice.token))
    token, _ = session_for(runtime, settings, alice.subject)
    two = BrowserSession(digest(token))
    service = RecordService(runtime)
    record = service.create(
        one,
        "Private payload",
        "Synthetic description",
        uuid4(),
        organization_fields=Organization(tags=["synthetic"]),
    )
    with operator.connect().execution_options(isolation_level="AUTOCOMMIT") as barrier:
        barrier.execute(text("SELECT pg_advisory_lock(551211)"))
        try:
            with ThreadPoolExecutor(max_workers=2) as workers:

                def read_operation() -> object:
                    access = PauseDelivery(one)
                    if operation == "read":
                        return service.read(access, record.id, uuid4())
                    if operation == "history":
                        return service.history(access, record.id, uuid4())
                    if operation == "list":
                        return service.listing(access, uuid4())
                    if operation == "counts":
                        return service.counts(access, uuid4())
                    return service.tags(access, uuid4())

                reading = workers.submit(read_operation)
                waiting(barrier, "advisory")
                purging = workers.submit(service.purge, two, record.id, 1, uuid4())
                waiting(barrier, "transactionid")
                barrier.execute(text("SELECT pg_advisory_unlock(551211)"))
                result = reading.result(timeout=5)
                if operation == "read":
                    assert result == record
                elif operation == "history":
                    assert str(record.version_id) in str(result)
                elif operation == "list":
                    assert str(record.id) in str(result)
                elif operation == "counts":
                    assert isinstance(result, Counts)
                    assert result.outstanding == 1
                else:
                    assert result == ["synthetic"]
                assert purging.result(timeout=5) is None
        finally:
            barrier.execute(text("SELECT pg_advisory_unlock(551211)"))
    with pytest.raises(RecordMissing):
        service.read(one, record.id, uuid4())


def test_list_waiting_for_edit_returns_new_title_and_version(
    runtime: Engine, operator: Engine, settings: Settings, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    one = BrowserSession(digest(alice.token))
    token, _ = session_for(runtime, settings, alice.subject)
    two = BrowserSession(digest(token))
    service = RecordService(runtime)
    record = service.create(one, "Old title", "", uuid4())
    with operator.begin() as connection:
        connection.exec_driver_sql("""
CREATE FUNCTION auth.test_pause_inbox() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN PERFORM pg_advisory_xact_lock(551210); RETURN NEW; END; $$;
CREATE TRIGGER test_pause_inbox BEFORE UPDATE ON public.records
FOR EACH ROW EXECUTE FUNCTION auth.test_pause_inbox();
""")
    try:
        with operator.connect().execution_options(isolation_level="AUTOCOMMIT") as barrier:
            barrier.execute(text("SELECT pg_advisory_lock(551210)"))
            try:
                with ThreadPoolExecutor(max_workers=2) as workers:
                    editing = workers.submit(
                        service.edit, one, record.id, 1, "New title", "", uuid4()
                    )
                    waiting(barrier, "advisory")
                    listing = workers.submit(service.listing, two, uuid4())
                    waiting(barrier, "transactionid")
                    barrier.execute(text("SELECT pg_advisory_unlock(551210)"))
                    assert editing.result(timeout=5).version == 2
                    page = listing.result(timeout=5)
                    assert len(page.records) == 1
                    assert page.records[0].id == record.id
                    assert page.records[0].title == "New title"
                    assert page.records[0].version == 2
            finally:
                barrier.execute(text("SELECT pg_advisory_unlock(551210)"))
    finally:
        with operator.begin() as connection:
            connection.exec_driver_sql(
                "DROP TRIGGER test_pause_inbox ON public.records; "
                "DROP FUNCTION auth.test_pause_inbox()"
            )
