"""Record validation, authorization and transactions shared by transport adapters."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import Connection, Engine, func, select, text

from keeptabs.db.store import Principal
from keeptabs.records.authorization import AccessDenied, Action, Authority, PreparableAuthority
from keeptabs.records.models import Content, ExpectedVersion, Page, Record, Revision, Summary
from keeptabs.records.organization import (
    ACTIVE,
    ORGANIZATION_FIELDS,
    TRANSITIONS,
    Counts,
    Filters,
    Organization,
)
from keeptabs.records.queries import selection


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


def organization(value: Organization | None) -> Organization:
    try:
        return (
            Organization()
            if value is None
            else Organization.model_validate(value.model_dump(exclude_unset=True))
        )
    except ValidationError:
        raise InvalidRecord from None


def filters_value(value: Filters | None) -> Filters:
    try:
        return Filters() if value is None else Filters.model_validate(value.model_dump())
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
        # MCP is limited to RLS-filtered reads and separate private proposals.
        if authority.channel not in {"browser", "mcp"} or (
            authority.channel == "mcp" and action not in {Action.READ, Action.PROPOSE}
        ):
            raise AccessDenied
        if isinstance(authority, PreparableAuthority):
            # Network authentication must not consume a pooled connection before
            # the initial database decision. The final decision remains live.
            authority = authority.prepare()
        with self.engine.begin() as connection:
            if authority.channel == "browser" and action != Action.READ:
                # Browser writes/revocation must outwait a bounded final MCP
                # introspection while sharing the same canonical/authority locks.
                connection.exec_driver_sql("SET LOCAL lock_timeout = '7s'")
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
                    "r.created_at,v.created_at AS updated_at,v.record_type,v.status,"
                    "v.priority,v.tags, "
                    "v.deadline_at,v.source_channel,v.owner_id AS source_actor,r.trust, "
                    "v.source_proposal_id,v.submission_connection_id,v.submission_client_id "
                    "FROM public.records r "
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
        data = dict(row)
        data["source"] = {
            "channel": data.pop("source_channel"),
            "actor_id": data.pop("source_actor"),
            "recorded_at": data["updated_at"],
            "trust": data.pop("trust"),
            "proposal_id": data.pop("source_proposal_id"),
            "connection_id": data.pop("submission_connection_id"),
            "configured_client_id": data.pop("submission_client_id"),
        }
        data["allowed_statuses"] = sorted(
            {data["status"]} | (set() if data["archived"] else TRANSITIONS[data["status"]])
        )
        return Record.model_validate(data)

    def create(
        self,
        authority: Authority,
        title: str,
        description: str,
        request_id: UUID,
        *,
        organization_fields: Organization | None = None,
    ) -> Record:
        value = content(title, description)
        classification = organization(organization_fields)
        with self.transaction(authority, Action.CREATE, request_id) as (connection, principal):
            result = self._create(connection, principal, value, classification)
        return result

    def _create(
        self,
        connection: Connection,
        principal: Principal,
        value: Content,
        classification: Organization,
        source_proposal: UUID | None = None,
    ) -> Record:
        identifier = uuid4()
        params = {
            **scoped(principal, identifier),
            "title": value.title,
            "source_proposal": source_proposal,
            "description": value.description,
            **classification.model_dump(),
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
                "title,description,archived,record_type,status,priority,tags,"
                "deadline_at,source_proposal_id) "
                "VALUES(:tenant,:id,:owner,1,:title,:description,false,"
                ":record_type,:status,:priority,:tags,:deadline_at,:source_proposal)"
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

    def lock_scope(
        self, connection: Connection, principal: Principal, archived: bool
    ) -> list[UUID]:
        # Lock in UUID order before joining versions. Filters and counts operate
        # on this stable authorized set; concurrent inserts appear on the next read.
        return list(
            connection.execute(
                text(
                    "SELECT id FROM public.records WHERE tenant_id=:tenant AND owner_id=:owner "
                    "AND deleted_at IS NULL AND archived=:archived ORDER BY id FOR SHARE"
                ),
                {"tenant": principal.tenant_id, "owner": principal.user_id, "archived": archived},
            )
            .scalars()
            .all()
        )

    def listing(
        self,
        authority: Authority,
        request_id: UUID,
        *,
        archived: bool = False,
        cursor: UUID | None = None,
        limit: int = 20,
        filters: Filters | None = None,
    ) -> Page:
        if not 1 <= limit <= 50:
            raise InvalidRecord
        criteria = filters_value(filters)
        with self.transaction(authority, Action.READ, request_id) as (connection, principal):
            anchor = None if cursor is None else self.snapshot(connection, principal, cursor)
            identifiers = self.lock_scope(connection, principal, archived)
            as_of = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
            scoped_rows = selection(principal, identifiers, criteria, as_of).subquery()
            statement = select(scoped_rows)
            if anchor is not None:
                statement = statement.where(
                    (scoped_rows.c.created_at < anchor.created_at)
                    | (
                        (scoped_rows.c.created_at == anchor.created_at)
                        & (scoped_rows.c.id < cursor)
                    )
                )
            rows = (
                connection.execute(
                    statement.order_by(
                        scoped_rows.c.created_at.desc(), scoped_rows.c.id.desc()
                    ).limit(limit + 1)
                )
                .mappings()
                .all()
            )
            page = [Summary.model_validate(dict(row)) for row in rows[:limit]]
            result = Page(records=page, next_cursor=page[-1].id if len(rows) > limit else None)
        return result

    def counts(
        self,
        authority: Authority,
        request_id: UUID,
        *,
        filters: Filters | None = None,
        archived: bool = False,
        observations: list[tuple[UUID, int]] | None = None,
    ) -> Counts:
        criteria = filters_value(filters)
        with self.transaction(authority, Action.READ, request_id) as (connection, principal):
            identifiers = self.lock_scope(connection, principal, archived)
            as_of = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
            rows = selection(principal, identifiers, criteria, as_of).subquery()
            if observations is not None:
                observations.extend(
                    (row[0], row[1])
                    for row in connection.execute(select(rows.c.id, rows.c.version)).all()
                )
            active = rows.c.status.in_(ACTIVE) & ~rows.c.archived
            statement = select(
                func.count().filter(active).label("outstanding"),
                func.count().filter(active & (rows.c.priority == "urgent")).label("urgent"),
                func.count().filter(active & (rows.c.deadline_at < as_of)).label("overdue"),
                func.count().filter(active & (rows.c.status == "waiting")).label("waiting"),
            ).select_from(rows)
            result = Counts.model_validate(
                {**dict(connection.execute(statement).mappings().one()), "as_of": as_of}
            )
        return result

    def tags(self, authority: Authority, request_id: UUID, *, archived: bool = False) -> list[str]:
        with self.transaction(authority, Action.READ, request_id) as (connection, principal):
            identifiers = self.lock_scope(connection, principal, archived)
            as_of = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
            rows = selection(principal, identifiers, Filters(), as_of).subquery()
            values = select(func.unnest(rows.c.tags).label("tag")).subquery()
            result = list(
                connection.execute(
                    select(values.c.tag.collate("C"))
                    .distinct()
                    .order_by(values.c.tag.collate("C"))
                    .limit(100)
                ).scalars()
            )
        return result

    def edit(
        self,
        authority: Authority,
        record_id: UUID,
        version: int,
        title: str,
        description: str,
        request_id: UUID,
        *,
        organization_fields: Organization | None = None,
    ) -> Record:
        value = content(title, description)
        return self.change(
            authority,
            record_id,
            expected(version),
            request_id,
            value,
            organization(organization_fields),
            archive=False,
        )

    def archive(
        self, authority: Authority, record_id: UUID, version: int, request_id: UUID
    ) -> Record:
        return self.change(
            authority, record_id, expected(version), request_id, None, None, archive=True
        )

    def change(
        self,
        authority: Authority,
        record_id: UUID,
        version: int,
        request_id: UUID,
        value: Content | None,
        classification: Organization | None,
        *,
        archive: bool,
    ) -> Record:
        action = Action.ARCHIVE if archive else Action.EDIT
        with self.transaction(authority, action, request_id) as (connection, principal):
            result = self._change(
                connection, principal, record_id, version, value, classification, archive=archive
            )
        return result

    def _change(
        self,
        connection: Connection,
        principal: Principal,
        record_id: UUID,
        version: int,
        value: Content | None,
        classification: Organization | None,
        *,
        archive: bool,
        source_proposal: UUID | None = None,
    ) -> Record:
        current = self.snapshot(connection, principal, record_id)
        if current.archived or current.version != version:
            raise VersionConflict
        merged = Organization.model_validate(
            {
                **current.model_dump(include=set(ORGANIZATION_FIELDS)),
                **({} if classification is None else classification.model_dump(exclude_unset=True)),
            }
        )
        if merged.status != current.status and merged.status not in TRANSITIONS[current.status]:
            raise InvalidRecord
        params = {
            **merged.model_dump(),
            **scoped(principal, record_id),
            "expected": version,
            "source_proposal": source_proposal,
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
                "title,description,archived,record_type,status,priority,tags,"
                "deadline_at,source_proposal_id) "
                "VALUES(:tenant,:id,:owner,:version,:title,:description,:archived,"
                ":record_type,:status,:priority,:tags,:deadline_at,:source_proposal)"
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
