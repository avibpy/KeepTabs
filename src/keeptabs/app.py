"""One-origin private browser application with server-authorized record operations."""

import secrets
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime
from hmac import compare_digest
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from keeptabs.auth.browser import SESSION_COOKIE as SESSION_COOKIE
from keeptabs.auth.browser import digest as digest
from keeptabs.auth.browser import require_origin
from keeptabs.auth.limits import RequestLimits
from keeptabs.auth.oidc import OIDC, AuthenticationFailed
from keeptabs.config import Settings, load_settings
from keeptabs.db.store import authenticate, create_db, validate_runtime_role, workspace
from keeptabs.mcp.browser import install_mcp_browser
from keeptabs.mcp.server import create_mcp
from keeptabs.records.routes import install_records

LOGIN_COOKIE = "__Host-keeptabs-login"
PREFLIGHT_COOKIE = "__Host-keeptabs-preflight"


def cookie(response: Response, name: str, value: str, lifetime: int) -> None:
    response.set_cookie(
        name, value, max_age=lifetime, secure=True, httponly=True, samesite="lax", path="/"
    )


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, secure=True, httponly=True, samesite="lax", path="/")


def failed_login() -> RedirectResponse:
    response = RedirectResponse("/?error=signin", status_code=303)
    clear_cookie(response, LOGIN_COOKIE)
    return response


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def secure_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.extend(
                    [
                        (b"cache-control", b"no-store"),
                        (
                            b"content-security-policy",
                            b"default-src 'self'; script-src 'self'; "
                            b"style-src 'self'; img-src 'self'; connect-src 'self'; "
                            b"frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                        ),
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                        (
                            b"x-request-id",
                            str(scope.get("state", {}).get("request_id", uuid4())).encode(),
                        ),
                    ]
                )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, secure_send)


class Me(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    workspace_id: UUID
    csrf_token: str


def current_user(engine: Engine, token: str, *, touch: bool, request_id: UUID | None = None) -> Me:
    with engine.begin() as connection:
        principal = authenticate(connection, digest(token), touch=touch, request_id=request_id)
        if principal is None:
            raise HTTPException(401, "Sign in required")
        identifier = workspace(connection, principal)
        if identifier is None:
            raise HTTPException(401, "Sign in required")
        return Me(
            user_id=principal.user_id,
            workspace_id=identifier,
            csrf_token=principal.csrf_token,
        )


async def empty_input(request: Request) -> None:
    if request.query_params or await request.body() not in (b"", b"{}"):
        raise HTTPException(422, "Invalid request")


def create_app(settings: Settings | None = None) -> FastAPI:
    configuration = settings or load_settings()
    engine = create_db(configuration)
    oidc = OIDC(configuration)
    mcp_server, mcp_app = create_mcp(configuration, engine) if configuration.mcp else (None, None)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await run_in_threadpool(validate_runtime_role, engine)
        try:
            async with AsyncExitStack() as stack:
                if mcp_server is not None:
                    await stack.enter_async_context(mcp_server.session_manager.run())
                yield
        finally:
            engine.dispose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, debug=False, lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=[str(urlsplit(configuration.app_origin).hostname)]
    )

    @app.middleware("http")
    async def boundary(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.request_id = uuid4()
        # Reject headers/query before parsing, and never include untrusted input
        # or database/provider errors in a response or application log.
        if len(request.scope.get("query_string", b"")) > 4096:
            return JSONResponse({"detail": "Invalid request"}, status_code=413)
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid request"}, status_code=400)
        limit = (
            65536
            if request.scope["path"].startswith("/api/records") or request.scope["path"] == "/mcp"
            else 1024
        )
        if length < 0 or length > limit or request.headers.get("transfer-encoding"):
            return JSONResponse({"detail": "Invalid request"}, status_code=413)
        if request.method in {"GET", "HEAD"} and length:
            return JSONResponse({"detail": "Invalid request"}, status_code=422)
        if request.scope["scheme"] != "https":
            return JSONResponse({"detail": "HTTPS required"}, status_code=400)
        try:
            return await call_next(request)
        except RecursionError:
            return JSONResponse({"detail": "Invalid request"}, status_code=422)
        except SQLAlchemyError:
            return JSONResponse({"detail": "Temporarily unavailable"}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/preflight")
    def preflight(request: Request) -> JSONResponse:
        if request.query_params:
            raise HTTPException(422, "Invalid request")
        token = secrets.token_urlsafe(32)
        response = JSONResponse({"csrf_token": token})
        cookie(response, PREFLIGHT_COOKIE, token, 300)
        return response

    @app.post("/auth/login")
    async def login(request: Request) -> JSONResponse:
        require_origin(request, configuration)
        await empty_input(request)
        browser_csrf = request.cookies.get(PREFLIGHT_COOKIE, "")
        if not browser_csrf or not compare_digest(
            browser_csrf.encode(), request.headers.get("x-csrf-token", "").encode()
        ):
            raise HTTPException(403, "Request denied")
        state, nonce, verifier, browser = (secrets.token_urlsafe(48) for _ in range(4))
        await rate_limit(request, "login")
        url = await oidc.authorization_url(state, nonce, verifier)

        def begin() -> bool:
            with engine.begin() as connection:
                return bool(
                    connection.execute(
                        text("SELECT auth.begin_login(:s, :b, :n, :v, :r)"),
                        {
                            "s": digest(state),
                            "b": digest(browser),
                            "n": nonce,
                            "v": verifier,
                            "r": request.state.request_id,
                        },
                    ).scalar_one()
                )

        if not await run_in_threadpool(begin):
            raise HTTPException(429, "Try again later")
        response = JSONResponse({"authorization_url": url})
        cookie(response, LOGIN_COOKIE, browser, 300)
        clear_cookie(response, PREFLIGHT_COOKIE)
        return response

    async def rate_limit(request: Request, operation: str) -> None:
        source = request.client.host if request.client else "unknown"

        def allow() -> bool:
            with engine.begin() as connection:
                return bool(
                    connection.execute(
                        text("SELECT auth.allow_request(:source, :operation, :r)"),
                        {
                            "source": digest(source),
                            "operation": operation,
                            "r": request.state.request_id,
                        },
                    ).scalar_one()
                )

        if not await run_in_threadpool(allow):
            raise HTTPException(429, "Try again later")

    @app.get("/auth/callback")
    async def callback(request: Request) -> Response:
        allowed = {"code", "state", "iss", "session_state", "error", "error_description"}
        if (
            set(request.query_params) - allowed
            or any(len(request.query_params.getlist(key)) != 1 for key in request.query_params)
            or (request.query_params.get("iss") not in (None, configuration.oidc_issuer))
        ):
            return failed_login()
        state = request.query_params.get("state", "")
        browser = request.cookies.get(LOGIN_COOKIE, "")
        if not state or not browser:
            return failed_login()

        await rate_limit(request, "callback")

        def consume() -> tuple[str, str, datetime] | None:
            with engine.begin() as connection:
                row = connection.execute(
                    text("SELECT * FROM auth.consume_login(:s, :b, :r)"),
                    {"s": digest(state), "b": digest(browser), "r": request.state.request_id},
                ).one_or_none()
                return None if row is None else (str(row[0]), str(row[1]), row[2])

        transaction = await run_in_threadpool(consume)
        if transaction is None or not request.query_params.get("code"):
            return failed_login()
        try:
            identity = await oidc.exchange(
                request.query_params["code"], state, transaction[0], transaction[1], transaction[2]
            )
        except AuthenticationFailed:
            return failed_login()
        token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)

        def establish() -> bool:
            with engine.begin() as connection:
                row = connection.execute(
                    text("SELECT * FROM auth.create_session(:i, :sub, :h, :c, :r, :a)"),
                    {
                        "i": configuration.oidc_issuer,
                        "sub": identity.subject,
                        "a": identity.authenticated_at,
                        "h": digest(token),
                        "c": csrf,
                        "r": request.state.request_id,
                    },
                ).one_or_none()
                if row is None:
                    return False
                # A successful login rotates authority and invalidates an old session.
                previous = request.cookies.get(SESSION_COOKIE)
                if previous:
                    connection.execute(
                        text("SELECT auth.revoke_session(:h, :r)"),
                        {"h": digest(previous), "r": request.state.request_id},
                    )
                return True

        if not await run_in_threadpool(establish):
            response = RedirectResponse("/?error=signin", status_code=303)
        else:
            response = RedirectResponse("/", status_code=303)
            cookie(response, SESSION_COOKIE, token, 86400)
        clear_cookie(response, LOGIN_COOKIE)
        return response

    @app.get("/api/me", response_model=Me)
    def me(request: Request) -> Me:
        if request.query_params:
            raise HTTPException(422, "Invalid request")
        token = request.cookies.get(SESSION_COOKIE, "")
        current_user(engine, token, touch=True, request_id=request.state.request_id)
        # This second DB decision is the response authorization point. No streaming
        # or expensive processing is allowed after it; delivered bytes cannot be recalled.
        return current_user(engine, token, touch=False, request_id=request.state.request_id)

    @app.post("/auth/logout")
    async def logout(request: Request) -> Response:
        require_origin(request, configuration)
        await empty_input(request)
        token = request.cookies.get(SESSION_COOKIE, "")
        identity = await run_in_threadpool(current_user, engine, token, touch=False)
        if not compare_digest(
            identity.csrf_token.encode(), request.headers.get("x-csrf-token", "").encode()
        ):
            raise HTTPException(403, "Request denied")

        def revoke() -> None:
            with engine.begin() as connection:
                connection.execute(
                    text("SELECT auth.revoke_session(:h, :r)"),
                    {"h": digest(token), "r": request.state.request_id},
                )

        await run_in_threadpool(revoke)
        response = Response(status_code=204)
        clear_cookie(response, SESSION_COOKIE)
        return response

    install_records(app, engine, configuration)
    install_mcp_browser(app, engine, configuration)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(configuration.web_dist / "index.html")

    if (configuration.web_dist / "assets").is_dir():
        app.mount(
            "/assets", StaticFiles(directory=configuration.web_dist / "assets"), name="assets"
        )
    if mcp_app is not None:

        @app.get("/.well-known/oauth-protected-resource/mcp")
        def resource_metadata() -> dict[str, object]:
            return {
                "resource": configuration.app_origin + "/mcp",
                "authorization_servers": [configuration.oidc_issuer],
                "scopes_supported": ["memory:read", "propose:memory"],
                "bearer_methods_supported": ["header"],
            }

        app.mount("/", mcp_app, name="mcp")
    app.add_middleware(RequestLimits)
    app.add_middleware(SecurityHeaders)
    return app
