"""Real PostgreSQL organization, filtering, aggregation and immutable provenance checks."""

from datetime import UTC, datetime, timedelta
from itertools import product
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from keeptabs.app import digest
from keeptabs.config import Settings
from keeptabs.db.store import bind_context
from keeptabs.records.authorization import AccessDenied, Action, BrowserSession
from keeptabs.records.organization import TRANSITIONS, Filters, Organization
from keeptabs.records.service import InvalidRecord, RecordMissing, RecordService, VersionConflict
from tests.security.conftest import Account
from tests.security.test_inbox import authority, signin


def test_capture_defaults_and_server_source(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    service = RecordService(runtime)
    record = service.create(
        authority(alice), "Quick capture", "No classification required", uuid4()
    )
    assert record.record_type == "note"
    assert record.status == "open"
    assert record.priority == "normal"
    assert record.tags == []
    assert record.deadline_at is None
    assert record.source.channel == "browser"
    assert record.source.actor_id == alice.user_id
    assert record.source.actor_id != bob.user_id
    assert record.source.trust == "untrusted"
    assert record.source.recorded_at == record.updated_at
    assert set(record.allowed_statuses) == {"open", "in_progress", "waiting", "done", "cancelled"}


@pytest.mark.parametrize("kind", ["task", "commitment", "decision", "question", "blocker", "note"])
def test_types_persist_and_filter(
    runtime: Engine, accounts: tuple[Account, Account], kind: str
) -> None:
    alice, _ = accounts
    access, service = authority(alice), RecordService(runtime)
    record = service.create(
        access,
        "Typed capture",
        "",
        uuid4(),
        organization_fields=Organization.model_validate({"record_type": kind}),
    )
    assert service.read(access, record.id, uuid4()).record_type == kind
    assert [
        r.id
        for r in service.listing(
            access, uuid4(), filters=Filters.model_validate({"record_type": kind})
        ).records
    ] == [record.id]


@pytest.mark.parametrize(("previous", "next_status"), list(product(TRANSITIONS, repeat=2)))
def test_every_explicit_status_transition(
    runtime: Engine, accounts: tuple[Account, Account], previous: str, next_status: str
) -> None:
    alice, _ = accounts
    access, service = authority(alice), RecordService(runtime)
    record = service.create(
        access,
        "Transition",
        "",
        uuid4(),
        organization_fields=Organization.model_validate({"status": previous}),
    )
    update = Organization.model_validate({"status": next_status})
    allowed = previous == next_status or next_status in TRANSITIONS[previous]
    if allowed:
        changed = service.edit(
            access, record.id, 1, record.title, "", uuid4(), organization_fields=update
        )
        assert changed.status == next_status
        assert changed.version == 2
    else:
        with pytest.raises(InvalidRecord):
            service.edit(
                access, record.id, 1, record.title, "", uuid4(), organization_fields=update
            )
        assert service.read(access, record.id, uuid4()).version == 1
    assert set(record.allowed_statuses) == {previous, *TRANSITIONS[previous]}


def test_database_also_denies_closed_to_waiting(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    record = RecordService(runtime).create(
        authority(alice), "Closed", "", uuid4(), organization_fields=Organization(status="done")
    )
    with runtime.begin() as connection:
        authority(alice).require(connection, Action.EDIT, uuid4())
        connection.execute(
            text("UPDATE public.records SET current_version=2 WHERE id=:id"), {"id": record.id}
        )
        with pytest.raises(DBAPIError) as denied:
            connection.execute(
                text(
                    "INSERT INTO public.record_versions(tenant_id,record_id,owner_id,version,"
                    "title,description,archived,status) "
                    "VALUES(:t,:id,:u,2,'Closed','',false,'waiting')"
                ),
                {"t": alice.tenant_id, "id": record.id, "u": alice.user_id},
            )
        assert getattr(denied.value.orig, "sqlstate", None) == "P0001"


def test_organization_history_partial_edit_audit_and_purge(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    access, service = authority(alice), RecordService(runtime)
    initial = service.create(access, "Organized", "", uuid4())
    fields = Organization.model_validate(
        {
            "record_type": "commitment",
            "status": "waiting",
            "priority": "urgent",
            "tags": [" Synthetic Secret Tag ", "WORK", "work"],
            "deadline_at": "2027-01-02T12:00:00+05:30",
        }
    )
    edited = service.edit(
        access, initial.id, 1, initial.title, "", uuid4(), organization_fields=fields
    )
    assert edited.deadline_at == datetime(2027, 1, 2, 6, 30, tzinfo=UTC)
    assert edited.tags == ["synthetic secret tag", "work"]
    assert service.read(access, initial.id, uuid4(), 1) == initial
    plain_edit = service.edit(access, initial.id, 2, "Content-only edit", "", uuid4())
    assert plain_edit.tags == edited.tags
    assert plain_edit.deadline_at == edited.deadline_at
    cleared = service.edit(
        access,
        initial.id,
        3,
        plain_edit.title,
        "",
        uuid4(),
        organization_fields=Organization(deadline_at=None, tags=[]),
    )
    assert cleared.deadline_at is None
    assert cleared.tags == []
    assert cleared.status == "waiting"
    with pytest.raises(VersionConflict):
        service.edit(access, initial.id, 2, initial.title, "", uuid4(), organization_fields=fields)
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        row = connection.execute(
            text(
                "SELECT changed_fields FROM public.audit_events "
                "WHERE object_id=:id AND object_version=2"
            ),
            {"id": initial.id},
        ).one()
        assert set(row.changed_fields) == {
            "record_type",
            "status",
            "priority",
            "tags",
            "deadline_at",
        }
        all_audit = connection.execute(
            text("SELECT * FROM public.audit_events WHERE object_id=:id"), {"id": initial.id}
        ).all()
        assert "synthetic secret tag" not in str(all_audit)
    service.purge(access, initial.id, 4, uuid4())
    assert service.tags(access, uuid4()) == []
    assert service.counts(access, uuid4()).outstanding == 0
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        assert (
            connection.execute(
                text("SELECT * FROM public.record_versions WHERE record_id=:id"), {"id": initial.id}
            ).all()
            == []
        )


def test_filters_literal_search_deadlines_counts_tags_and_pagination_are_private(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    service, access = RecordService(runtime), authority(alice)
    past = datetime.now(UTC) - timedelta(days=2)
    future = datetime.now(UTC) + timedelta(days=2)
    target = service.create(
        access,
        "Needle 100%_literal",
        "Special phrase in body",
        uuid4(),
        organization_fields=Organization(
            record_type="task",
            status="waiting",
            priority="urgent",
            tags=["private-alice"],
            deadline_at=past,
        ),
    )
    service.create(
        access,
        "Other",
        "",
        uuid4(),
        organization_fields=Organization(record_type="question", deadline_at=future),
    )
    service.create(
        access,
        "Done item",
        "",
        uuid4(),
        organization_fields=Organization(status="done", priority="urgent", deadline_at=past),
    )
    archive = service.create(
        access,
        "Archived",
        "",
        uuid4(),
        organization_fields=Organization(priority="urgent", deadline_at=past),
    )
    archived = service.archive(access, archive.id, 1, uuid4())
    assert archived.priority == archive.priority
    assert archived.deadline_at == archive.deadline_at
    assert (
        service.listing(access, uuid4(), archived=True, filters=Filters(deadline="overdue")).records
        == []
    )
    hidden = service.create(
        authority(bob),
        "Needle 100%_literal other tenant",
        "Special phrase in body",
        uuid4(),
        organization_fields=Organization(
            record_type="task",
            status="waiting",
            priority="urgent",
            tags=["private-bob"],
            deadline_at=past,
        ),
    )
    filters = Filters(
        record_type="task",
        status="waiting",
        priority="urgent",
        tag="PRIVATE-ALICE",
        q="NEEDLE",
        deadline="overdue",
    )
    page = service.listing(access, uuid4(), filters=filters, limit=1)
    assert [r.id for r in page.records] == [target.id]
    assert page.next_cursor is None
    assert service.counts(access, uuid4()).model_dump(exclude={"as_of"}) == {
        "outstanding": 2,
        "urgent": 1,
        "overdue": 1,
        "waiting": 1,
    }
    assert service.counts(access, uuid4(), filters=filters).outstanding == 1
    assert service.tags(access, uuid4()) == ["private-alice"]
    for query in ["100%_literal", "Special phrase", "%", "_"]:
        assert [
            r.id for r in service.listing(access, uuid4(), filters=Filters(q=query)).records
        ] == [target.id]
    for criteria in [
        Filters(tag="private-bob"),
        Filters(q="' OR true; --"),
        Filters(q="other tenant"),
    ]:
        assert service.listing(access, uuid4(), filters=criteria).records == []
        assert service.counts(access, uuid4(), filters=criteria).outstanding == 0
    assert [
        r.title for r in service.listing(access, uuid4(), filters=Filters(deadline="none")).records
    ] == []
    after = service.listing(
        access,
        uuid4(),
        filters=Filters(
            deadline_after=future - timedelta(hours=1), deadline_before=future + timedelta(hours=1)
        ),
    )
    assert [r.title for r in after.records] == ["Other"]
    with pytest.raises(RecordMissing):
        service.listing(access, uuid4(), cursor=hidden.id, filters=Filters(q="Needle"))
    with pytest.raises(RecordMissing):
        service.edit(
            access,
            hidden.id,
            1,
            "Attack",
            "",
            uuid4(),
            organization_fields=Organization(priority="low"),
        )
    for _ in range(2):
        assert service.tags(BrowserSession(digest(alice.token)), uuid4()) == ["private-alice"]
        assert service.tags(authority(bob), uuid4()) == ["private-bob"]
    with pytest.raises(AccessDenied):
        service.counts(BrowserSession(digest("obviously-fake-session")), uuid4())
    with pytest.raises(AccessDenied):
        service.tags(BrowserSession(digest("obviously-fake-session")), uuid4())


@pytest.mark.parametrize(
    "data",
    [
        {"record_type": "agent"},
        {"status": "unknown"},
        {"priority": "critical"},
        {"tags": ["x"] * 11},
        {"tags": [""]},
        {"tags": ["x" * 33]},
        {"tags": ["x\x00"]},
        {"tags": ["a,b"]},
        {"tags": [123]},
        {"tags": "work"},
        {"tags": ["😀" * 25]},
        {"deadline_at": "2026-12-20T12:00:00"},
        {"deadline_at": "2026-12-20"},
        {"deadline_at": 1234},
        {"deadline_at": True},
        {"deadline_at": "2027-01-01T12:00:00-00:00"},
        {"deadline_at": "2027-01-01T12:00:00+05:99"},
        {"deadline_at": "2026-02-31T00:00:00Z"},
        {"source": {"channel": "mcp", "actor_id": "fake"}},
        {"source_channel": "mcp"},
        {"tenant_id": "fake"},
        {"actor_id": "fake"},
        {"allowed_statuses": ["done"]},
    ],
)
def test_invalid_organization_no_echo_or_write(
    client: TestClient,
    settings: Settings,
    accounts: tuple[Account, Account],
    data: dict[str, object],
) -> None:
    alice, _ = accounts
    response = client.post(
        "/api/records", json={"title": "Synthetic", **data}, headers=signin(client, alice, settings)
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request"}
    assert client.get("/api/records").json()["records"] == []


@pytest.mark.parametrize(
    "query",
    [
        "record_type=invalid",
        "status=private-bob",
        "tag=",
        "priority=invalid",
        "q=",
        "q=" + "a" * 201,
        "deadline=invalid",
        "deadline_before=2026-12-20",
        "tenant_id=fake",
        "status=open&status=waiting",
        "deadline_after=2027-01-01T00%3A00Z&deadline_before=2026-01-01T00%3A00Z",
    ],
)
def test_invalid_filters_generic_and_isolated(
    client: TestClient, settings: Settings, accounts: tuple[Account, Account], query: str
) -> None:
    alice, _ = accounts
    signin(client, alice, settings)
    for path in ["/api/records", "/api/records/counts"]:
        response = client.get(path + "?" + query)
        assert response.status_code == 422
        assert response.json() == {"detail": "Invalid request"}


def test_positive_api_counts_tag_header_and_organization(
    client: TestClient, settings: Settings, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    headers = signin(client, alice, settings)
    value = client.post(
        "/api/records",
        json={
            "title": "API record",
            "record_type": "blocker",
            "priority": "high",
            "tags": ["API"],
            "deadline_at": "2027-01-01T01:00:00+01:00",
        },
        headers=headers,
    ).json()
    assert value["deadline_at"] == "2027-01-01T00:00:00Z"
    path = "/api/records/" + value["id"]
    response = client.put(
        path,
        json={"title": value["title"], "expected_version": 1, "status": "waiting"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["record_type"] == "blocker"
    assert client.get("/api/records/counts?tag=api").json()["waiting"] == 1
    assert client.get("/api/records/tags").json() == ["api"]
    assert client.get("/api/records/tags").headers["X-Workspace-Context"] == str(alice.tenant_id)
    signin(client, bob, settings)
    assert client.get("/api/records?tag=api").json()["records"] == []
    assert client.get("/api/records/counts?tag=api").json()["waiting"] == 0
    assert client.get("/api/records/tags").json() == []
    assert client.get(path).json() == {"detail": "Record not found"}
    client.cookies.clear()
    for endpoint in ["/api/records/counts", "/api/records/tags"]:
        assert client.get(endpoint).status_code == 401


def test_service_revalidates_constructed_models(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with pytest.raises(InvalidRecord):
        RecordService(runtime).create(
            authority(alice),
            "No bypass",
            "",
            uuid4(),
            organization_fields=Organization.model_construct(priority="fake"),
        )
    with pytest.raises(InvalidRecord):
        RecordService(runtime).listing(
            authority(alice), uuid4(), filters=Filters.model_construct(status="fake")
        )
    with pytest.raises(ValidationError):
        Organization(deadline_at=datetime(2027, 1, 1, tzinfo=UTC).replace(tzinfo=None))


@pytest.mark.parametrize("control", ["revoked", "user", "workspace", "expired"])
def test_current_authorization_applies_to_counts_tags_and_search(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account], control: str
) -> None:
    alice, _ = accounts
    access, service = authority(alice), RecordService(runtime)
    service.create(
        access,
        "Private",
        "",
        uuid4(),
        organization_fields=Organization(tags=["private"], priority="urgent"),
    )
    with operator.begin() as connection:
        bind_context(connection, alice.principal)
        if control == "revoked":
            connection.execute(
                text("UPDATE auth.sessions SET revoked_at=clock_timestamp() WHERE token_hash=:h"),
                {"h": digest(alice.token)},
            )
        elif control == "expired":
            connection.execute(
                text(
                    "UPDATE auth.sessions SET reauthenticate_at=clock_timestamp() "
                    "-interval '1 second' "
                    "WHERE token_hash=:h"
                ),
                {"h": digest(alice.token)},
            )
        elif control == "user":
            connection.execute(
                text("UPDATE auth.users SET active=false WHERE id=:id"), {"id": alice.user_id}
            )
        else:
            connection.execute(
                text("UPDATE public.workspaces SET active=false WHERE id=:id"),
                {"id": alice.tenant_id},
            )
    try:
        with pytest.raises(AccessDenied):
            service.counts(access, uuid4(), filters=Filters(priority="urgent"))
        with pytest.raises(AccessDenied):
            service.tags(access, uuid4())
        with pytest.raises(AccessDenied):
            service.listing(access, uuid4(), filters=Filters(q="Private"))
    finally:
        with operator.begin() as connection:
            bind_context(connection, alice.principal)
            connection.execute(
                text("UPDATE public.workspaces SET active=true WHERE id=:id"),
                {"id": alice.tenant_id},
            )


def test_new_aggregate_endpoints_reauthorize_at_final_delivery(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    from tests.security.test_inbox import DenyFinalDelivery

    alice, _ = accounts
    service = RecordService(runtime)
    service.create(
        authority(alice), "Private", "", uuid4(), organization_fields=Organization(tags=["private"])
    )
    with pytest.raises(AccessDenied):
        service.counts(DenyFinalDelivery(alice), uuid4())
    with pytest.raises(AccessDenied):
        service.tags(DenyFinalDelivery(alice), uuid4())
    with pytest.raises(AccessDenied):
        service.listing(DenyFinalDelivery(alice), uuid4(), filters=Filters(q="Private"))


def test_organization_audit_failure_rolls_back_all_new_fields(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    access, service = authority(alice), RecordService(runtime)
    record = service.create(access, "Original", "", uuid4())
    with operator.begin() as connection:
        connection.exec_driver_sql("""
CREATE FUNCTION auth.test_fail_organization_audit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Synthetic audit failure'; END; $$;
CREATE TRIGGER test_fail_organization_audit BEFORE INSERT ON public.audit_events
FOR EACH ROW WHEN (NEW.operation='record.edited')
EXECUTE FUNCTION auth.test_fail_organization_audit();
""")
    try:
        with pytest.raises(DBAPIError):
            service.edit(
                access,
                record.id,
                1,
                record.title,
                "",
                uuid4(),
                organization_fields=Organization(
                    record_type="blocker",
                    status="waiting",
                    priority="urgent",
                    tags=["private-new-tag"],
                    deadline_at=datetime(2020, 1, 1, tzinfo=UTC),
                ),
            )
        assert service.read(access, record.id, uuid4()) == record
        assert len(service.history(access, record.id, uuid4())) == 1
        assert service.tags(access, uuid4()) == []
        assert service.counts(access, uuid4()).urgent == 0
    finally:
        with operator.begin() as connection:
            connection.exec_driver_sql(
                "DROP TRIGGER test_fail_organization_audit ON public.audit_events; "
                "DROP FUNCTION auth.test_fail_organization_audit()"
            )


def test_simultaneous_classification_edits_do_not_overwrite(
    runtime: Engine, settings: Settings, accounts: tuple[Account, Account]
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from tests.security.conftest import session_for

    alice, _ = accounts
    service = RecordService(runtime)
    record = service.create(authority(alice), "Classify concurrently", "", uuid4())
    token, _ = session_for(runtime, settings, alice.subject)
    other = BrowserSession(digest(token))
    start = Barrier(2)

    def edit(access: BrowserSession, fields: Organization) -> str:
        start.wait(timeout=5)
        try:
            service.edit(
                access, record.id, 1, record.title, "", uuid4(), organization_fields=fields
            )
        except VersionConflict:
            return "conflict"
        return "saved"

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = [
            workers.submit(edit, authority(alice), Organization(priority="urgent", tags=["first"])),
            workers.submit(edit, other, Organization(priority="low", tags=["second"])),
        ]
        assert sorted(f.result(timeout=5) for f in results) == ["conflict", "saved"]
    latest = service.read(authority(alice), record.id, uuid4())
    assert (latest.priority, latest.tags) in [("urgent", ["first"]), ("low", ["second"])]
    assert service.read(authority(alice), record.id, uuid4(), 1) == record
    assert len(service.history(authority(alice), record.id, uuid4())) == 2


@pytest.mark.parametrize(
    "value", ["AKIA" + "A" * 16, "-----BEGIN PRIVATE KEY-----", "a\x7fb", "a\u0085b"]
)
def test_tags_reject_patterns_before_casefold_and_unicode_controls(
    runtime: Engine,
    client: TestClient,
    settings: Settings,
    accounts: tuple[Account, Account],
    value: str,
) -> None:
    alice, _ = accounts
    response = client.post(
        "/api/records",
        json={"title": "Synthetic", "tags": [value]},
        headers=signin(client, alice, settings),
    )
    assert response.status_code == 422
    assert value not in response.text
    with pytest.raises(InvalidRecord):
        RecordService(runtime).create(
            authority(alice),
            "No bypass",
            "",
            uuid4(),
            organization_fields=Organization.model_construct(tags=[value]),
        )
    assert client.get("/api/records").json()["records"] == []


def test_large_authorized_id_set_uses_one_array_bind(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    from keeptabs.records.queries import selection

    alice, _ = accounts
    record = RecordService(runtime).create(authority(alice), "Many IDs", "", uuid4())
    statement = selection(alice.principal, [record.id] * 66000, Filters(), datetime.now(UTC))
    assert len(statement.compile().params) < 20
    with runtime.begin() as connection:
        authority(alice).require(connection, Action.READ, uuid4())
        assert [row.id for row in connection.execute(statement)] == [record.id]
        assert connection.execute(text("SHOW TimeZone")).scalar_one() == "UTC"


def test_nonbrowser_cannot_search_count_or_list_tags(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    from tests.security.test_inbox import UnsupportedChannel

    alice, _ = accounts
    service = RecordService(runtime)
    with pytest.raises(AccessDenied):
        service.listing(UnsupportedChannel(alice), uuid4(), filters=Filters(q="private"))
    with pytest.raises(AccessDenied):
        service.counts(UnsupportedChannel(alice), uuid4())
    with pytest.raises(AccessDenied):
        service.tags(UnsupportedChannel(alice), uuid4())


def test_filtered_pages_with_interleaved_rows_and_tied_times(
    runtime: Engine, accounts: tuple[Account, Account], settings: Settings
) -> None:
    from uuid import UUID

    from keeptabs.db.store import create_db

    alice, bob = accounts
    service = RecordService(runtime)
    moment = datetime(2026, 11, 1, 6, 30, tzinfo=UTC)
    matching = []
    with runtime.begin() as connection:
        authority(alice).require(connection, Action.CREATE, uuid4())
        for number, priority in [(1, "urgent"), (2, "low"), (3, "urgent")]:
            identifier = UUID(int=number)
            connection.execute(
                text(
                    "INSERT INTO "
                    "public.records(id,tenant_id,owner_id,current_version,created_at) "
                    "VALUES(:id,:t,:u,1,:at)"
                ),
                {"id": identifier, "t": alice.tenant_id, "u": alice.user_id, "at": moment},
            )
            connection.execute(
                text(
                    "INSERT INTO "
                    "public.record_versions(tenant_id,record_id,owner_id,version,"
                    "title,description,archived,record_type,status,priority,tags) "
                    "VALUES(:t,:id,:u,1,'Needle','',false,'task','waiting',:p,ARRAY['work'])"
                ),
                {"id": identifier, "t": alice.tenant_id, "u": alice.user_id, "p": priority},
            )
            if priority == "urgent":
                matching.append(identifier)
    service.create(
        authority(bob),
        "Needle newer hidden",
        "",
        uuid4(),
        organization_fields=Organization(
            record_type="task", status="waiting", priority="urgent", tags=["work"]
        ),
    )
    criteria = Filters(
        record_type="task", status="waiting", priority="urgent", tag="work", q="needle"
    )
    # Simulate a non-UTC session to verify aware cursor binds across the DST repeated hour.
    fresh = create_db(settings)
    try:
        with fresh.begin() as connection:
            connection.execute(text("SET TIME ZONE 'America/New_York'"))
        reader = RecordService(fresh)
        first = reader.listing(authority(alice), uuid4(), filters=criteria, limit=1)
        second = reader.listing(
            authority(alice), uuid4(), filters=criteria, limit=1, cursor=first.next_cursor
        )
        assert [first.records[0].id, second.records[0].id] == sorted(matching, reverse=True)
        assert second.next_cursor is None
        assert reader.counts(authority(alice), uuid4(), filters=criteria).outstanding == 2
    finally:
        fresh.dispose()
