"""Private immutable submissions; proposing never calls authoritative mutation methods."""

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import text

from keeptabs.records.authorization import AccessDenied, Action, Authority
from keeptabs.records.models import Record
from keeptabs.records.organization import Organization
from keeptabs.records.service import (
    RecordMissing,
    RecordService,
    VersionConflict,
    content,
    expected,
)


class Proposal(BaseModel):
    id: UUID
    title: str
    description: str
    connection_id: UUID
    target_record_id: UUID | None
    expected_version: int | None
    target_version_id: UUID | None
    created_at: datetime
    owner_id: UUID
    accepted_record_id: UUID | None = None
    accepted_version: int | None = None


class ProposalService:
    def __init__(self, records: RecordService) -> None:
        self.records = records

    def submit(
        self,
        authority: Authority,
        title: str,
        description: str,
        request_id: UUID,
        *,
        target: UUID | None = None,
        version: int | None = None,
    ) -> Proposal:
        value = content(title, description)
        if (target is None) != (version is None):
            raise AccessDenied
        if version is not None:
            expected(version)
        with self.records.transaction(authority, Action.PROPOSE, request_id) as (
            connection,
            principal,
        ):
            current = (
                None
                if target is None
                else self.records.snapshot(connection, principal, target, lock=True)
            )
            if current is not None and (current.version != version or current.archived):
                raise VersionConflict
            # Serialize intake bounds per connection, without selecting caller identity.
            count = connection.execute(
                text(
                    "SELECT count(*) FROM public.record_proposals WHERE tenant_id=:t AND "
                    "owner_id=:u AND connection_id::text="
                    "current_setting('keeptabs.connection_id') AND NOT purged"
                ),
                {"t": principal.tenant_id, "u": principal.user_id},
            ).scalar_one()
            if count >= 1000:
                raise AccessDenied
            row = (
                connection.execute(
                    text(
                        "INSERT INTO public.record_proposals(id,tenant_id,owner_id,connection_id,"
                        "target_record_id,expected_version,target_version_id,title,description) "
                        "VALUES(:id,:t,:u,current_setting('keeptabs.connection_id')::uuid,"
                        ":target,:version,:source,:title,:description) "
                        "RETURNING id,title,description,connection_id,target_record_id,"
                        "expected_version,target_version_id,created_at,owner_id"
                    ),
                    {
                        "id": uuid4(),
                        "t": principal.tenant_id,
                        "u": principal.user_id,
                        "target": target,
                        "version": version,
                        "source": None if current is None else current.version_id,
                        "title": value.title,
                        "description": value.description,
                    },
                )
                .mappings()
                .one()
            )
            result = Proposal.model_validate(dict(row))
        return result

    def read(self, authority: Authority, identifier: UUID, request_id: UUID) -> Proposal:
        with self.records.transaction(authority, Action.READ, request_id) as (
            connection,
            principal,
        ):
            row = (
                connection.execute(
                    text(
                        "SELECT id,title,description,connection_id,target_record_id,"
                        "expected_version,target_version_id,created_at,owner_id "
                        "FROM public.record_proposals WHERE id=:id AND tenant_id=:t AND "
                        "owner_id=:u AND NOT purged FOR SHARE"
                    ),
                    {"id": identifier, "t": principal.tenant_id, "u": principal.user_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise RecordMissing
            result = Proposal.model_validate(dict(row))
        return result

    def listing(self, authority: Authority, request_id: UUID) -> list[Proposal]:
        with self.records.transaction(authority, Action.READ, request_id) as (
            connection,
            principal,
        ):
            rows = (
                connection.execute(
                    text(
                        "SELECT id,title,description,connection_id,target_record_id,"
                        "expected_version,target_version_id,created_at,owner_id,"
                        "accepted_record_id,accepted_version "
                        "FROM public.record_proposals WHERE tenant_id=:t AND owner_id=:u AND "
                        "NOT purged AND accepted_record_id IS NULL ORDER BY created_at DESC,id "
                        "DESC LIMIT 20"
                    ),
                    {"t": principal.tenant_id, "u": principal.user_id},
                )
                .mappings()
                .all()
            )
            result = [Proposal.model_validate(dict(row)) for row in rows]
        return result

    def purge(self, authority: Authority, identifier: UUID, request_id: UUID) -> None:
        with self.records.transaction(authority, Action.PURGE, request_id) as (connection, _):
            if not connection.execute(
                text("SELECT auth.purge_proposal(:id,:r)"), {"id": identifier, "r": request_id}
            ).scalar_one():
                raise RecordMissing

    def accept(self, authority: Authority, identifier: UUID, request_id: UUID) -> Record:
        # Browser-only authoritative mutation. The proposal remains an immutable
        # submission; acceptance/outcome metadata and record audit commit together.
        if authority.channel != "browser":
            raise AccessDenied
        with self.records.transaction(authority, Action.EDIT, request_id) as (
            connection,
            principal,
        ):
            target = connection.execute(
                text(
                    "SELECT target_record_id FROM public.record_proposals "
                    "WHERE id=:id AND tenant_id=:t AND owner_id=:u AND NOT purged"
                ),
                {"id": identifier, "t": principal.tenant_id, "u": principal.user_id},
            ).scalar_one_or_none()
            if target is not None:
                connection.execute(
                    text(
                        "SELECT id FROM public.records WHERE id=:id AND tenant_id=:t "
                        "AND owner_id=:u AND deleted_at IS NULL FOR UPDATE"
                    ),
                    {"id": target, "t": principal.tenant_id, "u": principal.user_id},
                ).all()
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM public.record_proposals WHERE id=:id AND tenant_id=:t "
                        "AND owner_id=:u AND NOT purged FOR UPDATE"
                    ),
                    {"id": identifier, "t": principal.tenant_id, "u": principal.user_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise RecordMissing
            proposal = Proposal.model_validate(dict(row))
            if proposal.accepted_record_id is not None:
                raise VersionConflict
            value = content(proposal.title, proposal.description)
            if proposal.target_record_id is None:
                result = self.records._create(
                    connection, principal, value, Organization(), proposal.id
                )
            else:
                if proposal.expected_version is None:
                    raise AccessDenied
                result = self.records._change(
                    connection,
                    principal,
                    proposal.target_record_id,
                    proposal.expected_version,
                    value,
                    None,
                    archive=False,
                    source_proposal=proposal.id,
                )
            if not connection.execute(
                text("SELECT auth.accept_proposal(:obj,:rec,:version,:r)"),
                {"obj": proposal.id, "rec": result.id, "version": result.version, "r": request_id},
            ).scalar_one():
                raise VersionConflict
        return result
