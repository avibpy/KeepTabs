"""Browser-only consent, exact-version disclosure and proposal review."""

from collections.abc import Iterator
from contextlib import contextmanager
from hmac import compare_digest
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, Engine, text

from keeptabs.auth.browser import SESSION_COOKIE, digest, require_origin
from keeptabs.config import Settings
from keeptabs.db.store import Principal
from keeptabs.records.authorization import AccessDenied, Action, BrowserSession
from keeptabs.records.models import ExpectedVersion, Record
from keeptabs.records.proposals import Proposal, ProposalService
from keeptabs.records.service import RecordMissing, RecordService, VersionConflict


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client_id: str = Field(min_length=1, max_length=200)
    allow_proposals: bool = False


class Grant(ExpectedVersion):
    record_id: UUID = Field(strict=False)


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


def install_mcp_browser(app: FastAPI, engine: Engine, settings: Settings) -> None:
    records = RecordService(engine)
    proposals = ProposalService(records)

    @contextmanager
    def transaction(
        request: Request, response: Response, action: Action
    ) -> Iterator[tuple[Connection, Principal]]:
        if request.query_params:
            raise HTTPException(422, "Invalid request")
        if action != Action.READ:
            require_origin(request, settings)
            if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
                raise HTTPException(415, "JSON required")
        authority = BrowserSession(digest(request.cookies.get(SESSION_COOKIE, "")))
        with records.transaction(authority, action, request.state.request_id) as (
            connection,
            principal,
        ):
            if action != Action.READ and not compare_digest(
                principal.csrf_token.encode(), request.headers.get("x-csrf-token", "").encode()
            ):
                raise HTTPException(403, "Request denied")
            response.headers["X-Workspace-Context"] = str(principal.tenant_id)
            yield connection, principal

    def authority(request: Request, response: Response, action: Action) -> BrowserSession:
        with transaction(request, response, action):
            pass
        return BrowserSession(digest(request.cookies.get(SESSION_COOKIE, "")))

    @app.get("/api/mcp/connections")
    def connections(request: Request, response: Response) -> dict[str, object]:
        with transaction(request, response, Action.READ) as (connection, _):
            rows = (
                connection.execute(text("SELECT * FROM auth.mcp_connections_for_browser()"))
                .mappings()
                .all()
            )
            grants = (
                connection.execute(text("SELECT * FROM auth.mcp_grants_for_browser()"))
                .mappings()
                .all()
            )
            policy = (
                connection.execute(text("SELECT * FROM auth.mcp_policy_for_browser()"))
                .mappings()
                .one()
            )
        return {
            "configured_clients": []
            if settings.mcp is None
            else [
                {"client_id": client, "redirect_uri": settings.mcp.public_client_redirects[client]}
                for client in settings.mcp.public_client_ids
            ],
            "connections": [dict(row) for row in rows],
            "grants": [dict(row) for row in grants],
            "policy": dict(policy),
        }

    @app.post("/api/mcp/connections", status_code=201)
    def consent(request: Request, response: Response, value: Consent) -> dict[str, UUID]:
        if settings.mcp is None or value.client_id not in settings.mcp.public_client_ids:
            raise AccessDenied
        with transaction(request, response, Action.EDIT) as (connection, _):
            cid = connection.execute(
                text("SELECT auth.mcp_consent(:client,:propose,:r)"),
                {
                    "client": value.client_id,
                    "propose": value.allow_proposals,
                    "r": request.state.request_id,
                },
            ).scalar_one()
            if cid is None:
                raise AccessDenied
        return {"connection_id": cid}

    @app.post("/api/mcp/connections/{cid}/revoke", status_code=204)
    def revoke(cid: UUID, request: Request, response: Response, value: Empty) -> None:
        with transaction(request, response, Action.EDIT) as (connection, _):
            if not connection.execute(
                text("SELECT auth.mcp_revoke(:id,:r)"), {"id": cid, "r": request.state.request_id}
            ).scalar_one():
                raise RecordMissing

    @app.post("/api/mcp/connections/{cid}/grants", status_code=204)
    def grant(cid: UUID, request: Request, response: Response, value: Grant) -> None:
        with transaction(request, response, Action.EDIT) as (connection, principal):
            # The function below locks connection then record and repeats this CAS.
            current = records.snapshot(connection, principal, value.record_id)
            if current.version != value.expected_version:
                raise VersionConflict
            if not connection.execute(
                text("SELECT auth.mcp_grant(:cid,:rec,:v,:r)"),
                {
                    "cid": cid,
                    "rec": value.record_id,
                    "v": value.expected_version,
                    "r": request.state.request_id,
                },
            ).scalar_one():
                raise RecordMissing

    @app.delete("/api/mcp/connections/{cid}/grants/{record_id}", status_code=204)
    def ungrant(
        cid: UUID, record_id: UUID, request: Request, response: Response, value: Empty
    ) -> None:
        with transaction(request, response, Action.EDIT) as (connection, _):
            if not connection.execute(
                text("SELECT auth.mcp_ungrant(:cid,:rec,:r)"),
                {"cid": cid, "rec": record_id, "r": request.state.request_id},
            ).scalar_one():
                raise RecordMissing

    @app.get("/api/mcp/proposals", response_model=list[Proposal])
    def listing(request: Request, response: Response) -> list[Proposal]:
        return proposals.listing(
            authority(request, response, Action.READ), request.state.request_id
        )

    @app.post("/api/mcp/proposals/{identifier}/accept", response_model=Record)
    def accept(
        identifier: UUID, request: Request, response: Response, value: ExpectedVersion
    ) -> Record:
        if value.expected_version != 1:
            raise VersionConflict
        return proposals.accept(
            authority(request, response, Action.EDIT), identifier, request.state.request_id
        )

    @app.delete("/api/mcp/proposals/{identifier}", status_code=204)
    def purge(
        identifier: UUID, request: Request, response: Response, value: ExpectedVersion
    ) -> None:
        if value.expected_version != 1:
            raise VersionConflict
        proposals.purge(
            authority(request, response, Action.PURGE), identifier, request.state.request_id
        )
