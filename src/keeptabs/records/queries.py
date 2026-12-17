"""Parameterized current-version queries over an already authorized, locked ID set."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    String,
    Uuid,
    any_,
    bindparam,
    column,
    func,
    literal,
    select,
    table,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.sql import Select

from keeptabs.db.store import Principal
from keeptabs.records.organization import ACTIVE, Filters

r = table(
    "records",
    column("id", Uuid),
    column("tenant_id", Uuid),
    column("owner_id", Uuid),
    column("current_version"),
    column("archived", Boolean),
    column("deleted_at", DateTime(timezone=True)),
    column("created_at", DateTime(timezone=True)),
    column("updated_at", DateTime(timezone=True)),
    schema="public",
)
v = table(
    "record_versions",
    column("tenant_id", Uuid),
    column("record_id", Uuid),
    column("owner_id", Uuid),
    column("version"),
    column("title", String),
    column("description", String),
    column("record_type", String),
    column("status", String),
    column("priority", String),
    column("tags", ARRAY(String)),
    column("deadline_at", DateTime(timezone=True)),
    schema="public",
)


def selection(
    principal: Principal, identifiers: list[UUID], filters: Filters, as_of: datetime
) -> Select[tuple[object, ...]]:
    statement = (
        select(
            r.c.id,
            r.c.current_version.label("version"),
            v.c.title,
            r.c.archived,
            r.c.created_at,
            r.c.updated_at,
            v.c.record_type,
            v.c.status,
            v.c.priority,
            v.c.tags,
            v.c.deadline_at,
        )
        .select_from(
            r.join(
                v,
                (r.c.tenant_id == v.c.tenant_id)
                & (r.c.id == v.c.record_id)
                & (r.c.owner_id == v.c.owner_id)
                & (r.c.current_version == v.c.version),
            )
        )
        .where(
            r.c.tenant_id == principal.tenant_id,
            r.c.owner_id == principal.user_id,
            r.c.deleted_at.is_(None),
            r.c.id == any_(bindparam("visible_ids", value=identifiers, type_=ARRAY(Uuid))),
        )
    )
    if filters.record_type is not None:
        statement = statement.where(v.c.record_type == filters.record_type)
    if filters.status is not None:
        statement = statement.where(v.c.status == filters.status)
    if filters.priority is not None:
        statement = statement.where(v.c.priority == filters.priority)
    if filters.tag is not None:
        statement = statement.where(any_(v.c.tags) == filters.tag)
    if filters.q is not None:
        # C collation and literal substring matching: no rank, regex or wildcard semantics.
        haystack = (v.c.title + literal("\n") + v.c.description).collate("C")
        statement = statement.where(
            func.strpos(func.lower(haystack), func.lower(literal(filters.q).collate("C"))) > 0
        )
    if filters.deadline == "overdue":
        statement = statement.where(
            v.c.deadline_at < as_of, v.c.status.in_(ACTIVE), r.c.archived.is_(False)
        )
    elif filters.deadline == "none":
        statement = statement.where(v.c.deadline_at.is_(None))
    elif filters.deadline == "set":
        statement = statement.where(v.c.deadline_at.is_not(None))
    if filters.deadline_after is not None:
        statement = statement.where(v.c.deadline_at >= filters.deadline_after)
    if filters.deadline_before is not None:
        statement = statement.where(v.c.deadline_at < filters.deadline_before)
    return statement
