"""Thin browser adapter; the record service owns all business authorization."""

from hmac import compare_digest
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import Engine

from keeptabs.auth.browser import SESSION_COOKIE, digest, require_origin
from keeptabs.config import Settings
from keeptabs.records.authorization import AccessDenied, Action, BrowserSession
from keeptabs.records.models import Content, Edit, ExpectedVersion, Page, Record, Revision
from keeptabs.records.organization import ORGANIZATION_FIELDS, Counts, Filters, Organization
from keeptabs.records.service import InvalidRecord, RecordMissing, RecordService, VersionConflict


def install_records(app: FastAPI, engine: Engine, settings: Settings) -> None:
    service = RecordService(engine)

    def authority(request: Request, response: Response, action: Action) -> BrowserSession:
        result = BrowserSession(digest(request.cookies.get(SESSION_COOKIE, "")))
        if action != Action.READ:
            require_origin(request, settings)
            if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
                raise HTTPException(415, "JSON required")
        with engine.begin() as connection:
            principal = result.require(connection, action, request.state.request_id)
            # Response context is server-established. It is only a stale-tab check
            # in the UI, never an identity override or authorization input.
            response.headers["X-Workspace-Context"] = str(principal.tenant_id)
            if action != Action.READ and not compare_digest(
                principal.csrf_token.encode(), request.headers.get("x-csrf-token", "").encode()
            ):
                raise HTTPException(403, "Request denied")
        return result

    def query(request: Request, allowed: set[str] | None = None) -> None:
        allowed = allowed or set()
        if set(request.query_params) - allowed or any(
            len(request.query_params.getlist(key)) != 1 for key in request.query_params
        ):
            raise HTTPException(422, "Invalid request")

    def criteria(request: Request, *, pagination: bool = False) -> Filters:
        fields = set(Filters.model_fields)
        query(request, fields | {"archived"} | ({"cursor", "limit"} if pagination else set()))
        try:
            return Filters.model_validate(
                {key: value for key, value in request.query_params.items() if key in fields}
            )
        except ValidationError:
            raise HTTPException(422, "Invalid request") from None

    def classification(value: Content) -> Organization:
        return Organization.model_validate(
            value.model_dump(include=set(ORGANIZATION_FIELDS), exclude_unset=True)
        )

    @app.exception_handler(AccessDenied)
    async def deny(request: Request, error: AccessDenied) -> Response:
        return JSONResponse({"detail": "Sign in required"}, status_code=401)

    @app.exception_handler(RecordMissing)
    async def missing(request: Request, error: RecordMissing) -> Response:
        return JSONResponse({"detail": "Record not found"}, status_code=404)

    @app.exception_handler(VersionConflict)
    async def conflict(request: Request, error: VersionConflict) -> Response:
        return JSONResponse(
            {"detail": "Record changed; reload the latest version"}, status_code=409
        )

    @app.exception_handler(InvalidRecord)
    async def invalid(request: Request, error: InvalidRecord) -> Response:
        return JSONResponse({"detail": "Invalid record"}, status_code=422)

    @app.post("/api/records", response_model=Record, status_code=201)
    def create(request: Request, response: Response, value: Content) -> Record:
        query(request)
        return service.create(
            authority(request, response, Action.CREATE),
            value.title,
            value.description,
            request.state.request_id,
            organization_fields=classification(value),
        )

    @app.get("/api/records", response_model=Page)
    def listing(
        request: Request,
        response: Response,
        archived: bool = False,
        cursor: UUID | None = None,
        limit: int = Query(default=20, ge=1, le=50),
    ) -> Page:
        filters = criteria(request, pagination=True)
        return service.listing(
            authority(request, response, Action.READ),
            request.state.request_id,
            archived=archived,
            cursor=cursor,
            limit=limit,
            filters=filters,
        )

    @app.get("/api/records/counts", response_model=Counts)
    def counts(request: Request, response: Response, archived: bool = False) -> Counts:
        filters = criteria(request)
        return service.counts(
            authority(request, response, Action.READ),
            request.state.request_id,
            filters=filters,
            archived=archived,
        )

    @app.get("/api/records/tags", response_model=list[str])
    def tags(request: Request, response: Response, archived: bool = False) -> list[str]:
        query(request, {"archived"})
        return service.tags(
            authority(request, response, Action.READ), request.state.request_id, archived=archived
        )

    @app.get("/api/records/{identifier}", response_model=Record)
    def read(request: Request, response: Response, identifier: UUID) -> Record:
        query(request)
        return service.read(
            authority(request, response, Action.READ), identifier, request.state.request_id
        )

    @app.put("/api/records/{identifier}", response_model=Record)
    def edit(request: Request, response: Response, identifier: UUID, value: Edit) -> Record:
        query(request)
        return service.edit(
            authority(request, response, Action.EDIT),
            identifier,
            value.expected_version,
            value.title,
            value.description,
            request.state.request_id,
            organization_fields=classification(value),
        )

    @app.post("/api/records/{identifier}/archive", response_model=Record)
    def archive(
        request: Request, response: Response, identifier: UUID, value: ExpectedVersion
    ) -> Record:
        query(request)
        return service.archive(
            authority(request, response, Action.ARCHIVE),
            identifier,
            value.expected_version,
            request.state.request_id,
        )

    @app.get("/api/records/{identifier}/versions", response_model=list[Revision])
    def history(
        request: Request,
        response: Response,
        identifier: UUID,
        before: int | None = Query(default=None, ge=1, le=2147483647),
    ) -> list[Revision]:
        query(request, {"before"})
        return service.history(
            authority(request, response, Action.READ),
            identifier,
            request.state.request_id,
            before=before,
        )

    @app.get("/api/records/{identifier}/versions/{version}", response_model=Record)
    def revision(request: Request, response: Response, identifier: UUID, version: int) -> Record:
        query(request)
        return service.read(
            authority(request, response, Action.READ), identifier, request.state.request_id, version
        )

    @app.delete("/api/records/{identifier}", status_code=204)
    def purge(
        request: Request, response: Response, identifier: UUID, value: ExpectedVersion
    ) -> Response:
        query(request)
        service.purge(
            authority(request, response, Action.PURGE),
            identifier,
            value.expected_version,
            request.state.request_id,
        )
        response.status_code = 204
        return response
