"""Durable Inbox security controls verified with real PostgreSQL and runtime grants."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from keeptabs.app import SESSION_COOKIE, digest
from keeptabs.config import Settings
from keeptabs.db.store import Principal, bind_context, create_db
from keeptabs.records.authorization import AccessDenied, Action, BrowserSession
from keeptabs.records.service import RecordMissing, RecordService, VersionConflict
from tests.security.conftest import Account, session_for


def authority(account: Account) -> BrowserSession:
    return BrowserSession(digest(account.token))


def signin(client: TestClient, account: Account, settings: Settings) -> dict[str, str]:
    client.cookies.set(SESSION_COOKIE, account.token, domain="localhost.local", path="/")
    return {"Origin": settings.app_origin, "X-CSRF-Token": account.csrf}


def test_durable_versions_archive_and_metadata_audit(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account], settings: Settings
) -> None:
    alice, _ = accounts
    access = authority(alice)
    service = RecordService(runtime)
    initial = service.create(access, "First synthetic note", "Original synthetic text", uuid4())
    edited = service.edit(access, initial.id, 1, "Changed synthetic note", "New text", uuid4())
    assert edited.version == 2
    assert edited.version_id != initial.version_id
    assert service.read(access, initial.id, uuid4(), 1) == initial
    archived = service.archive(access, initial.id, 2, uuid4())
    assert archived.archived
    assert archived.version == 3
    assert service.listing(access, uuid4()).records == []
    assert service.listing(access, uuid4(), archived=True).records[0].id == initial.id
    assert [r.version for r in service.history(access, initial.id, uuid4())] == [3, 2, 1]
    assert [r.version for r in service.history(access, initial.id, uuid4(), before=2)] == [1]
    with pytest.raises(VersionConflict):
        service.edit(access, initial.id, 3, "No archived edit", "", uuid4())
    # A different connection pool and a new login handle still see committed data.
    token, _ = session_for(runtime, settings, alice.subject)
    fresh = create_db(settings)
    try:
        assert (
            RecordService(fresh).read(BrowserSession(digest(token)), initial.id, uuid4())
            == archived
        )
    finally:
        fresh.dispose()
    with operator.begin() as connection:
        bind_context(connection, alice.principal)
        rows = connection.execute(
            text(
                "SELECT "
                "actor_id,operation,object_version,previous_version,changed_fields,request_id "
                "FROM public.audit_events WHERE object_id=:id ORDER BY id"
            ),
            {"id": initial.id},
        ).all()
        assert [r.operation for r in rows] == ["record.created", "record.edited", "record.archived"]
        assert [r.object_version for r in rows] == [1, 2, 3]
        assert [r.previous_version for r in rows] == [None, 1, 2]
        assert rows[1].changed_fields == ["title", "description"]
        assert rows[2].changed_fields == ["archived"]
        assert all(r.actor_id == alice.user_id and r.request_id is not None for r in rows)
        assert "Original synthetic text" not in str(rows)


def test_every_record_operation_and_cursor_is_private(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    service = RecordService(runtime)
    record = service.create(authority(alice), "Private to Alice", "Private synthetic text", uuid4())
    for other in (authority(bob),):
        with pytest.raises(RecordMissing):
            service.read(other, record.id, uuid4())
        with pytest.raises(RecordMissing):
            service.read(other, record.id, uuid4(), 1)
        with pytest.raises(RecordMissing):
            service.history(other, record.id, uuid4())
        with pytest.raises(RecordMissing):
            service.edit(other, record.id, 1, "Attack", "", uuid4())
        with pytest.raises(RecordMissing):
            service.archive(other, record.id, 1, uuid4())
        with pytest.raises(RecordMissing):
            service.purge(other, record.id, 1, uuid4())
        with pytest.raises(RecordMissing):
            service.listing(other, uuid4(), cursor=record.id)
        assert service.listing(other, uuid4()).records == []
    for missing in (BrowserSession(digest("obviously-fake-session")),):
        with pytest.raises(AccessDenied):
            service.read(missing, record.id, uuid4())
        with pytest.raises(AccessDenied):
            service.create(missing, "Attack", "", uuid4())


def test_pagination_restricts_before_limit(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    service = RecordService(runtime)
    older = service.create(authority(alice), "Older", "", uuid4())
    newer = service.create(authority(alice), "Newer", "", uuid4())
    service.create(authority(bob), "Invisible newest", "", uuid4())
    first = service.listing(authority(alice), uuid4(), limit=1)
    assert [r.id for r in first.records] == [newer.id]
    assert first.next_cursor == newer.id
    second = service.listing(authority(alice), uuid4(), cursor=first.next_cursor, limit=1)
    assert [r.id for r in second.records] == [older.id]
    assert second.next_cursor is None


def test_simultaneous_edits_have_one_winner(
    runtime: Engine, accounts: tuple[Account, Account], settings: Settings
) -> None:
    alice, _ = accounts
    service = RecordService(runtime)
    access = authority(alice)
    record = service.create(access, "Original", "", uuid4())
    barrier = Barrier(2)
    token, _ = session_for(runtime, settings, alice.subject)
    other_session = BrowserSession(digest(token))

    def edit(title: str) -> str:
        barrier.wait(timeout=5)
        try:
            service.edit(
                access if title == "First" else other_session, record.id, 1, title, "", uuid4()
            )
        except VersionConflict:
            return "conflict"
        return "saved"

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(edit, title) for title in ("First", "Second")]
        assert sorted(f.result(timeout=10) for f in futures) == ["conflict", "saved"]
    assert [r.version for r in service.history(access, record.id, uuid4())] == [2, 1]
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        assert (
            connection.execute(
                text("SELECT count(*) FROM public.audit_events WHERE object_id=:id"),
                {"id": record.id},
            ).scalar_one()
            == 2
        )


def test_permanent_purge_removes_all_payload_versions_but_retains_metadata(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    service, access = RecordService(runtime), authority(alice)
    record = service.create(
        access, "Sensitive synthetic title", "Old sensitive synthetic body", uuid4()
    )
    service.edit(access, record.id, 1, "New sensitive title", "New sensitive body", uuid4())
    with pytest.raises(VersionConflict):
        service.purge(access, record.id, 1, uuid4())
    service.purge(access, record.id, 2, uuid4())
    with pytest.raises(RecordMissing):
        service.read(access, record.id, uuid4())
    with pytest.raises(RecordMissing):
        service.read(access, record.id, uuid4(), 1)
    with pytest.raises(RecordMissing):
        service.history(access, record.id, uuid4())
    assert service.listing(access, uuid4()).records == []
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        assert (
            connection.execute(
                text("SELECT * FROM public.record_versions WHERE record_id=:id"), {"id": record.id}
            ).all()
            == []
        )
        tombstone = (
            connection.execute(text("SELECT * FROM public.records WHERE id=:id"), {"id": record.id})
            .mappings()
            .one()
        )
        assert tombstone["deleted_at"]
        assert tombstone["current_version"] == 3
        rows = (
            connection.execute(
                text("SELECT * FROM public.audit_events WHERE object_id=:id ORDER BY id"),
                {"id": record.id},
            )
            .mappings()
            .all()
        )
        assert rows[-1]["operation"] == "record.deleted"
        assert "sensitive" not in str(rows) + str(tombstone)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE public.record_versions SET title='tampered' WHERE record_id=:id",
        "DELETE FROM public.record_versions WHERE record_id=:id",
        "DELETE FROM public.records WHERE id=:id",
        "UPDATE public.audit_events SET changed_fields='{}' WHERE object_id=:id",
        "INSERT INTO public.audit_events(tenant_id,actor_id,operation,request_id) "
        "VALUES(:tenant,:owner,'record.created',gen_random_uuid())",
    ],
)
def test_runtime_cannot_mutate_history_or_audit(
    runtime: Engine, accounts: tuple[Account, Account], statement: str
) -> None:
    alice, _ = accounts
    record = RecordService(runtime).create(authority(alice), "Immutable", "", uuid4())
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        with pytest.raises(DBAPIError) as denied:
            connection.execute(
                text(statement),
                {"id": record.id, "tenant": alice.tenant_id, "owner": alice.user_id},
            )
        assert getattr(denied.value.orig, "sqlstate", None) == "42501"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE public.records SET current_version=current_version+1 WHERE id=:id",
        "UPDATE public.records SET current_version=current_version+1, "
        "deleted_at=clock_timestamp() WHERE id=:id",
    ],
)
def test_head_cannot_commit_without_version_or_purge_retaining_payload(
    runtime: Engine, accounts: tuple[Account, Account], statement: str
) -> None:
    alice, _ = accounts
    record = RecordService(runtime).create(
        authority(alice), "Must survive invalid changes", "", uuid4()
    )
    connection = runtime.connect()
    transaction = connection.begin()
    try:
        authority(alice).require(connection, Action.EDIT, uuid4())
        connection.execute(text(statement), {"id": record.id})
        with pytest.raises(DBAPIError) as rejected:
            transaction.commit()
        assert getattr(rejected.value.orig, "sqlstate", None) == "P0001"
    finally:
        connection.close()
    assert RecordService(runtime).read(authority(alice), record.id, uuid4()) == record


def test_forced_rls_and_reused_pool_context(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    service = RecordService(runtime)
    record = service.create(authority(alice), "Private", "", uuid4())
    with runtime.begin() as connection:
        assert (
            connection.execute(text("SHOW transaction_isolation")).scalar_one() == "read committed"
        )
        forced = connection.execute(
            text(
                "SELECT "
                "relrowsecurity,relforcerowsecurity,pg_get_userbyid(relowner) <> current_user "
                "FROM pg_class WHERE oid IN "
                "('public.records'::regclass,'public.record_versions'::regclass)"
            )
        ).all()
        assert len(forced) == 2
        assert all(tuple(row) == (True, True, True) for row in forced)
    for account in (None, bob, alice, bob, None):
        with runtime.begin() as connection:
            if account:
                bind_context(connection, account.principal)
            for statement in (
                "SELECT id FROM public.records",
                "SELECT id FROM public.record_versions",
            ):
                ids = connection.execute(text(statement)).scalars().all()
                assert bool(ids) == (account == alice)
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        connection.execute(
            text("SELECT set_config('keeptabs.user_id',:id,true)"), {"id": str(bob.user_id)}
        )
        assert connection.execute(text("SELECT * FROM public.records")).all() == []
        assert connection.execute(text("SELECT * FROM public.record_versions")).all() == []
    with runtime.begin() as connection:
        bind_context(connection, bob.principal)
        with pytest.raises(DBAPIError):
            connection.execute(
                text(
                    "INSERT INTO "
                    "public.records(id,tenant_id,owner_id,current_version) VALUES(:id,:t,:u,1)"
                ),
                {"id": uuid4(), "t": alice.tenant_id, "u": alice.user_id},
            )
    assert service.read(authority(alice), record.id, uuid4()).version == 1


def test_audit_failure_rolls_back_create_edit_archive_and_purge(
    operator: Engine, runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    service, access = RecordService(runtime), authority(alice)
    record = service.create(access, "Original survives", "Original text", uuid4())
    with operator.begin() as connection:
        connection.execute(
            text(
                "CREATE FUNCTION auth.test_inbox_audit_failure() RETURNS trigger LANGUAGE plpgsql "
                "AS $$ BEGIN RAISE EXCEPTION 'Synthetic audit failure'; END; $$"
            )
        )
        connection.execute(
            text(
                "CREATE TRIGGER test_inbox_audit_failure BEFORE INSERT ON public.audit_events "
                "FOR EACH ROW WHEN (NEW.operation LIKE 'record.%') "
                "EXECUTE FUNCTION auth.test_inbox_audit_failure()"
            )
        )
    try:
        with pytest.raises(DBAPIError):
            service.create(access, "Must roll back", "", uuid4())
        with pytest.raises(DBAPIError):
            service.edit(access, record.id, 1, "Must roll back", "", uuid4())
        with pytest.raises(DBAPIError):
            service.archive(access, record.id, 1, uuid4())
        with pytest.raises(DBAPIError):
            service.purge(access, record.id, 1, uuid4())
        assert service.read(access, record.id, uuid4()) == record
        assert len(service.listing(access, uuid4()).records) == 1
        assert len(service.history(access, record.id, uuid4())) == 1
    finally:
        with operator.begin() as connection:
            connection.execute(text("DROP TRIGGER test_inbox_audit_failure ON public.audit_events"))
            connection.execute(text("DROP FUNCTION auth.test_inbox_audit_failure()"))


class DenyFinalDelivery:
    """Exercise the shared service boundary with a real session, denying the final decision."""

    channel = "browser"

    def __init__(self, account: Account) -> None:
        self.session = authority(account)

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        principal = self.session.require(connection, action, request_id, touch=touch)
        if not touch:
            raise AccessDenied
        return principal


def test_final_authorization_denies_read_and_rolls_back_mutation(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    service = RecordService(runtime)
    record = service.create(authority(alice), "Original", "", uuid4())
    with pytest.raises(AccessDenied):
        service.read(DenyFinalDelivery(alice), record.id, uuid4())
    with pytest.raises(AccessDenied):
        service.edit(DenyFinalDelivery(alice), record.id, 1, "Must roll back", "", uuid4())
    assert service.read(authority(alice), record.id, uuid4()) == record


@pytest.mark.parametrize(
    "data",
    [
        {"title": ""},
        {"title": " "},
        {"title": "a" * 201},
        {"title": "null\x00"},
        {"title": "bad\nline"},
        {"title": "Fine", "description": "a" * 10001},
        {"title": "Fine", "description": "😀" * 6001},
        {"title": 123},
        {"title": "Fine", "tenant_id": "fake"},
        {"title": "Fine", "owner_id": "fake"},
        {"title": "Fine", "trust": "trusted"},
        {"title": "Fine", "delivery_channel": "mcp"},
        {"title": "Fine", "description": "-----BEGIN PRIVATE KEY----- obviously fake"},
    ],
)
def test_invalid_content_and_identity_overrides_rejected_without_echo(
    client: TestClient,
    settings: Settings,
    accounts: tuple[Account, Account],
    data: dict[str, object],
) -> None:
    alice, _ = accounts
    response = client.post("/api/records", json=data, headers=signin(client, alice, settings))
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request"}
    assert client.get("/api/records").json()["records"] == []


@pytest.mark.parametrize(
    "mode", ["no-origin", "foreign-origin", "no-csrf", "wrong-csrf", "cross-site"]
)
def test_all_record_mutations_require_origin_and_csrf(
    client: TestClient, settings: Settings, accounts: tuple[Account, Account], mode: str
) -> None:
    alice, _ = accounts
    headers = signin(client, alice, settings)
    created = client.post("/api/records", json={"title": "Protected"}, headers=headers).json()
    if mode == "no-origin":
        del headers["Origin"]
    elif mode == "foreign-origin":
        headers["Origin"] = "https://invalid.example"
    elif mode == "no-csrf":
        del headers["X-CSRF-Token"]
    elif mode == "wrong-csrf":
        headers["X-CSRF-Token"] = "obviously-fake"
    else:
        headers["Sec-Fetch-Site"] = "cross-site"
    path = "/api/records/" + created["id"]
    for method, url, body in [
        ("POST", "/api/records", {"title": "Denied"}),
        ("PUT", path, {"title": "Denied", "expected_version": 1}),
        ("POST", path + "/archive", {"expected_version": 1}),
        ("DELETE", path, {"expected_version": 1}),
    ]:
        assert client.request(method, url, json=body, headers=headers).status_code == 403
    assert client.get(path).json()["version"] == 1


def test_api_validation_content_bounds_inert_input_and_conflict(
    client: TestClient, settings: Settings, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    headers = signin(client, alice, settings)
    payload = {
        "title": "<script>window.attacked=true</script>",
        "description": "' OR true; DROP TABLE records; --\nhttps://invalid.example",
    }
    response = client.post("/api/records", json=payload, headers=headers)
    assert response.status_code == 201
    item = response.json()
    path = "/api/records/" + item["id"]
    assert client.get(path).json()["description"] == payload["description"]
    assert (
        client.put(path, json={**payload, "expected_version": 1}, headers=headers).status_code
        == 200
    )
    assert (
        client.put(path, json={**payload, "expected_version": 1}, headers=headers).status_code
        == 409
    )
    for version in (0, -1, True, "2", 2147483648):
        assert (
            client.put(
                path, json={**payload, "expected_version": version}, headers=headers
            ).status_code
            == 422
        )
    assert client.get(path + "/versions/0").status_code == 422
    assert client.get("/api/records?tenant_id=fake").status_code == 422
    assert client.get("/api/records?limit=0").status_code == 422
    assert client.get("/api/records?limit=1&limit=2").status_code == 422
    assert (
        client.post(
            "/api/records",
            content=b"a" * 65537,
            headers={**headers, "Content-Type": "application/json"},
        ).status_code
        == 413
    )
    assert (
        client.post(
            "/api/records", content=b"{}", headers={**headers, "Content-Encoding": "gzip"}
        ).status_code
        == 415
    )
    assert (
        client.post("/api/records", content=b'{"title":"Valid"}', headers=headers).status_code
        == 415
    )
    signin(client, bob, settings)
    assert client.get(path).status_code == 404
    assert client.get(path + "/versions").status_code == 404
    assert client.get(path + "/versions/1").status_code == 404
    assert client.get("/api/records?cursor=" + item["id"]).status_code == 404
    client.cookies.clear()
    assert client.get("/api/records").status_code == 401


@pytest.mark.parametrize("control", ["revoked", "user-disabled", "workspace-disabled", "expired"])
def test_current_authority_checked_for_all_record_operations(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account], control: str
) -> None:
    alice, _ = accounts
    access, service = authority(alice), RecordService(runtime)
    record = service.create(access, "Private", "", uuid4())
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
                    "UPDATE auth.sessions SET "
                    "reauthenticate_at=clock_timestamp()-interval '1 second' WHERE token_hash=:h"
                ),
                {"h": digest(alice.token)},
            )
        elif control == "user-disabled":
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
            service.create(access, "Denied", "", uuid4())
        with pytest.raises(AccessDenied):
            service.read(access, record.id, uuid4())
        with pytest.raises(AccessDenied):
            service.listing(access, uuid4())
        with pytest.raises(AccessDenied):
            service.history(access, record.id, uuid4())
        with pytest.raises(AccessDenied):
            service.edit(access, record.id, 1, "Denied", "", uuid4())
        with pytest.raises(AccessDenied):
            service.archive(access, record.id, 1, uuid4())
        with pytest.raises(AccessDenied):
            service.purge(access, record.id, 1, uuid4())
    finally:
        # Restore only fixture state so its forced-RLS cleanup can see the rows.
        with operator.begin() as connection:
            bind_context(connection, alice.principal)
            connection.execute(
                text("UPDATE public.workspaces SET active=true WHERE id=:id"),
                {"id": alice.tenant_id},
            )


class ExpireBeforeDelivery:
    channel = "browser"
    final_reached = False

    def __init__(self, account: Account) -> None:
        self.session = authority(account)

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        if not touch:
            self.final_reached = True
            connection.execute(text("SELECT pg_sleep(1.1)"))
        return self.session.require(connection, action, request_id, touch=touch)


def test_real_session_expiry_before_delivery_rolls_back(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with operator.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth.sessions SET "
                "reauthenticate_at=clock_timestamp()+interval '1 second' WHERE token_hash=:h"
            ),
            {"h": digest(alice.token)},
        )
    access = ExpireBeforeDelivery(alice)
    with pytest.raises(AccessDenied):
        RecordService(runtime).create(access, "Must roll back", "", uuid4())
    assert access.final_reached
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        assert connection.execute(text("SELECT * FROM public.records")).all() == []
        assert connection.execute(text("SELECT * FROM public.record_versions")).all() == []
        assert (
            connection.execute(
                text("SELECT * FROM public.audit_events WHERE operation LIKE 'record.%'")
            ).all()
            == []
        )


class UnsupportedChannel(DenyFinalDelivery):
    channel = "external"


def test_service_default_denies_new_delivery_channel(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with pytest.raises(AccessDenied):
        RecordService(runtime).create(UnsupportedChannel(alice), "Denied", "", uuid4())


def test_bounded_version_history_pages(runtime: Engine, accounts: tuple[Account, Account]) -> None:
    alice, _ = accounts
    service, access = RecordService(runtime), authority(alice)
    record = service.create(access, "Version 1", "", uuid4())
    for version in range(2, 53):
        record = service.edit(access, record.id, version - 1, f"Version {version}", "", uuid4())
    page = service.history(access, record.id, uuid4())
    assert len(page) == 50
    assert [r.version for r in page] == list(range(52, 2, -1))
    assert [r.version for r in service.history(access, record.id, uuid4(), before=3)] == [2, 1]


def test_actual_body_bytes_bounded_and_recursive_json_rejected(
    client: TestClient, settings: Settings, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    headers = {**signin(client, alice, settings), "Content-Type": "application/json"}
    # No Content-Length: actual bytes must be bounded before FastAPI parses them.
    assert (
        client.post(
            "/api/records", content=iter([b"x" * 40000, b"x" * 40000]), headers=headers
        ).status_code
        == 413
    )
    assert (
        client.post("/api/records", content=b"[" * 2000 + b"]" * 2000, headers=headers).status_code
        == 422
    )
    assert client.get("/api/records").json()["records"] == []


@pytest.mark.parametrize(
    ("version", "archived", "deleted"), [(2, False, False), (1, True, False), (1, False, True)]
)
def test_invalid_initial_head_denied_before_unaudited_tombstone(
    runtime: Engine, accounts: tuple[Account, Account], version: int, archived: bool, deleted: bool
) -> None:
    alice, _ = accounts
    with runtime.begin() as connection:
        authority(alice).require(connection, Action.CREATE, uuid4())
        with pytest.raises(DBAPIError) as rejected:
            connection.execute(
                text(
                    "INSERT INTO public.records(id,tenant_id,owner_id,current_version,"
                    "archived,deleted_at) "
                    "VALUES(:id,:t,:u,:v,:a,CASE WHEN :d THEN clock_timestamp() ELSE NULL END)"
                ),
                {
                    "id": uuid4(),
                    "t": alice.tenant_id,
                    "u": alice.user_id,
                    "v": version,
                    "a": archived,
                    "d": deleted,
                },
            )
        assert getattr(rejected.value.orig, "sqlstate", None) == "P0001"


def test_startup_rejects_missing_record_rls(runtime: Engine, operator: Engine) -> None:
    from keeptabs.db.store import validate_runtime_role

    with operator.begin() as connection:
        connection.execute(text("ALTER TABLE public.records NO FORCE ROW LEVEL SECURITY"))
    try:
        with pytest.raises(RuntimeError, match="restricted non-owner"):
            validate_runtime_role(runtime)
    finally:
        with operator.begin() as connection:
            connection.execute(text("ALTER TABLE public.records FORCE ROW LEVEL SECURITY"))


def test_direct_purge_null_expected_version_does_not_bypass_concurrency(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    service, access = RecordService(runtime), authority(alice)
    record = service.create(access, "Must survive NULL version", "", uuid4())
    with runtime.begin() as connection:
        access.require(connection, Action.PURGE, uuid4())
        assert (
            connection.execute(
                text("SELECT auth.purge_record(:id,NULL)"), {"id": record.id}
            ).scalar_one()
            == "conflict"
        )
    assert service.read(access, record.id, uuid4()) == record


@pytest.mark.parametrize(
    "value",
    [
        "-----BEGIN ENCRYPTED PRIVATE KEY----- obviously fake",
        "-----BEGIN PGP PRIVATE KEY BLOCK----- obviously fake",
        "AKIA" + "A" * 16,
    ],
)
def test_best_effort_private_key_and_access_id_patterns_rejected(
    client: TestClient, settings: Settings, accounts: tuple[Account, Account], value: str
) -> None:
    alice, _ = accounts
    response = client.post(
        "/api/records",
        json={"title": "Synthetic", "description": value},
        headers=signin(client, alice, settings),
    )
    assert response.status_code == 422
    assert value not in response.text
