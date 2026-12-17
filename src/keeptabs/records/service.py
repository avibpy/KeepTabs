"""Record validation, authorization and transactions shared by transport adapters."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import Connection, Engine, text

from keeptabs.db.store import Principal
from keeptabs.records.authorization import AccessDenied, Action, Authority
from keeptabs.records.models import Content, ExpectedVersion, Page, Record, Revision, Summary


class RecordMissing(Exception):
    pass


class VersionConflict(Exception):
    pass


class InvalidRecord(Exception):
    pass


def content(title: str, description: str) -> Content:
    try:
        return Content(title=title, description=description)
    except ValidationError:
        raise InvalidRecord from None


def expected(value: int) -> int:
    try:
        return ExpectedVersion(expected_version=value).expected_version
    except ValidationError:
        raise InvalidRecord from None


def scoped(principal: Principal, record_id: UUID) -> dict[str, object]:
    return {"tenant": principal.tenant_id, "owner": principal.user_id, "id": record_id}


class RecordService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @contextmanager
    def transaction(
        self, authority: Authority, action: Action, request_id: UUID
    ) -> Iterator[tuple[Connection, Principal]]:
        # New transports cannot implicitly expose browser-private records.
        if authority.channel != "browser":
            raise AccessDenied
        with self.engine.begin() as connection:
            principal = authority.require(connection, action, request_id, touch=True)
            yield connection, principal
            # Reauthorize after work, before committing mutations or releasing data.
            if authority.require(connection, action, request_id) != principal:
                raise AccessDenied

    def snapshot(
        self,
        connection: Connection,
        principal: Principal,
        record_id: UUID,
        version: int | None = None,
        *,
        lock: bool = False,
    ) -> Record:
        if lock:
            connection.execute(
                text(
                    "SELECT id FROM public.records WHERE tenant_id=:tenant AND owner_id=:owner "
                    "AND id=:id AND deleted_at IS NULL FOR SHARE"
                ),
                scoped(principal, record_id),
            ).all()
        row = (
            connection.execute(
                text(
                    "SELECT r.id,v.version,v.id AS version_id,v.title,v.description,v.archived,"
                    "r.created_at,v.created_at AS updated_at FROM public.records r "
                    "JOIN public.record_versions v ON v.tenant_id=r.tenant_id "
                    "AND v.record_id=r.id "
                    "AND v.owner_id=r.owner_id "
                    "AND v.version=coalesce(CAST(:version AS bigint),r.current_version) "
                    "WHERE r.id=:id AND r.tenant_id=:tenant AND r.owner_id=:owner "
                    "AND r.deleted_at IS NULL"
                ),
                {**scoped(principal, record_id), "version": version},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RecordMissing
        return Record.model_validate(dict(row))

    def create(
        self, authority: Authority, title: str, description: str, request_id: UUID
    ) -> Record:
        value = content(title, description)
        with self.transaction(authority, Action.CREATE, request_id) as (connection, principal):
            identifier = uuid4()
            params = {
                **scoped(principal, identifier),
                "title": value.title,
                "description": value.description,
            }
            connection.execute(
                text(
                    "INSERT INTO public.records(id,tenant_id,owner_id,current_version) "
                    "VALUES(:id,:tenant,:owner,1)"
                ),
                params,
            )
            connection.execute(
                text(
                    "INSERT INTO public.record_versions(tenant_id,record_id,owner_id,version,"
                    "title,description,archived) "
                    "VALUES(:tenant,:id,:owner,1,:title,:description,false)"
                ),
                params,
            )
            result = self.snapshot(connection, principal, identifier)
        return result

    def read(
        self, authority: Authority, record_id: UUID, request_id: UUID, version: int | None = None
    ) -> Record:
        if version is not None:
            expected(version)
        with self.transaction(authority, Action.READ, request_id) as (connection, principal):
            result = self.snapshot(connection, principal, record_id, version, lock=True)
        return result

    def listing(
        self,
        authority: Authority,
        request_id: UUID,
        *,
        archived: bool = False,
        cursor: UUID | None = None,
        limit: int = 20,
    ) -> Page:
        if not 1 <= limit <= 50:
            raise InvalidRecord
        with self.transaction(authority, Action.READ, request_id) as (connection, principal):
            params: dict[str, object] = {
                "tenant": principal.tenant_id,
                "owner": principal.user_id,
                "archived": archived,
                "cursor": cursor,
                "limit": limit + 1,
            }
            if cursor is not None:
                anchor = self.snapshot(connection, principal, cursor)
                params["before"] = anchor.created_at
            else:
                params["before"] = None
            # Lock scoped heads before joining versions. A join in the locking
            # query can lose a row when PostgreSQL rechecks a concurrent edit.
            identifiers = (
                connection.execute(
                    text(
                        "SELECT r.id FROM public.records r "
                        "WHERE r.tenant_id=:tenant AND r.owner_id=:owner AND r.deleted_at IS NULL "
                        "AND r.archived=:archived AND (CAST(:cursor AS uuid) IS NULL OR "
                        "(r.created_at,r.id) < "
                        "(CAST(:before AS timestamptz),CAST(:cursor AS uuid))) "
                        "ORDER BY r.created_at DESC,r.id DESC LIMIT :limit FOR SHARE OF r"
                    ),
                    params,
                )
                .scalars()
                .all()
            )
            rows = (
                connection.execute(
                    text(
                        "SELECT r.id,r.current_version AS version,v.title,r.archived,"
                        "r.created_at,r.updated_at FROM public.records r "
                        "JOIN public.record_versions v ON v.tenant_id=r.tenant_id "
                        "AND v.record_id=r.id "
                        "AND v.version=r.current_version AND v.owner_id=r.owner_id "
                        "WHERE r.tenant_id=:tenant AND r.owner_id=:owner AND r.deleted_at IS NULL "
                        "AND r.id=ANY(CAST(:ids AS uuid[])) ORDER BY r.created_at DESC,r.id DESC"
                    ),
                    {**params, "ids": list(identifiers)},
                )
                .mappings()
                .all()
            )
            page = [Summary.model_validate(dict(row)) for row in rows[:limit]]
            result = Page(records=page, next_cursor=page[-1].id if len(rows) > limit else None)
        return result

    def edit(
        self,
        authority: Authority,
        record_id: UUID,
        version: int,
        title: str,
        description: str,
        request_id: UUID,
    ) -> Record:
        value = content(title, description)
        return self.change(
            authority, record_id, expected(version), request_id, value, archive=False
        )

    def archive(
        self, authority: Authority, record_id: UUID, version: int, request_id: UUID
    ) -> Record:
        return self.change(authority, record_id, expected(version), request_id, None, archive=True)

    def change(
        self,
        authority: Authority,
        record_id: UUID,
        version: int,
        request_id: UUID,
        value: Content | None,
        *,
        archive: bool,
    ) -> Record:
        action = Action.ARCHIVE if archive else Action.EDIT
        with self.transaction(authority, action, request_id) as (connection, principal):
            current = self.snapshot(connection, principal, record_id)
            if current.archived or current.version != version:
                raise VersionConflict
            params = {
                **scoped(principal, record_id),
                "expected": version,
                "archived": archive,
                "title": current.title if value is None else value.title,
                "description": current.description if value is None else value.description,
            }
            changed = connection.execute(
                text(
                    "UPDATE public.records SET "
                    "current_version=current_version+1,archived=:archived "
                    "WHERE tenant_id=:tenant AND owner_id=:owner AND id=:id AND deleted_at IS NULL "
                    "AND NOT archived AND current_version=:expected RETURNING current_version"
                ),
                params,
            ).scalar_one_or_none()
            if changed is None:
                raise VersionConflict
            connection.execute(
                text(
                    "INSERT INTO public.record_versions(tenant_id,record_id,owner_id,version,"
                    "title,description,archived) "
                    "VALUES(:tenant,:id,:owner,:version,:title,:description,:archived)"
                ),
                {**params, "version": changed},
            )
            result = self.snapshot(connection, principal, record_id)
        return result

    def history(
        self, authority: Authority, record_id: UUID, request_id: UUID, *, before: int | None = None
    ) -> list[Revision]:
        if before is not None:
            expected(before)
        with self.transaction(authority, Action.READ, request_id) as (connection, principal):
            self.snapshot(connection, principal, record_id, lock=True)
            rows = (
                connection.execute(
                    text(
                        "SELECT version,id AS version_id,archived,created_at FROM "
                        "public.record_versions "
                        "WHERE tenant_id=:tenant AND owner_id=:owner AND record_id=:id "
                        "AND (CAST(:before AS bigint) IS NULL OR version < :before) "
                        "ORDER BY version DESC LIMIT 50"
                    ),
                    {**scoped(principal, record_id), "before": before},
                )
                .mappings()
                .all()
            )
            result = [Revision.model_validate(dict(row)) for row in rows]
        return result

    def purge(self, authority: Authority, record_id: UUID, version: int, request_id: UUID) -> None:
        version = expected(version)
        with self.transaction(authority, Action.PURGE, request_id) as (connection, principal):
            self.snapshot(connection, principal, record_id)
            status = connection.execute(
                text("SELECT auth.purge_record(:id,:expected)"),
                {"id": record_id, "expected": version},
            ).scalar_one()
            if status == "missing":
                raise RecordMissing
            if status != "deleted":
                raise VersionConflict
