"""SDK Streamable HTTP resource server, with no OAuth server or outbound MCP client."""

import json
from urllib.parse import urlsplit

from mcp.server.auth.settings import AuthSettings
from mcp.server.caching import CacheHint
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from keeptabs.auth.browser import digest
from keeptabs.config import Settings
from keeptabs.mcp.authorization import BearerVerifier, MCPRateLimited
from keeptabs.mcp.gateway import Gateway
from keeptabs.mcp.tokens import Introspector

PROTOCOLS = frozenset({"2026-07-28", "2025-11-25", "2025-06-18"})
METHODS = frozenset(
    {
        "initialize",
        "server/discover",
        "ping",
        "tools/list",
        "tools/call",
        "notifications/initialized",
        "notifications/cancelled",
    }
)


def no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


class MCPBoundary:
    def __init__(self, app: ASGIApp, origin: str, engine: Engine) -> None:
        self.app, self.origin = app, origin
        self.engine = engine

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        if scope["path"] != "/mcp":
            # Public resource metadata is served by the parent before this mount.
            # Unknown paths must never reach app-wide SDK bearer authentication.
            await JSONResponse({"error": "Not found"}, status_code=404)(scope, receive, send)
            return
        status = 0
        source = digest(request.client.host if request.client else "unknown")

        def allowed() -> bool:
            with self.engine.begin() as connection:
                return bool(
                    connection.execute(
                        text("SELECT auth.mcp_allow_source(:s)"), {"s": source}
                    ).scalar_one()
                )

        try:
            source_allowed = await run_in_threadpool(allowed)
        except SQLAlchemyError:
            await JSONResponse({"error": "Temporarily unavailable"}, status_code=503)(
                scope, receive, send
            )
            return
        if not source_allowed:
            await JSONResponse(
                {"error": "Try again later"}, status_code=429, headers={"Retry-After": "60"}
            )(scope, receive, send)
            return
        if (
            len(request.headers.getlist("host")) != 1
            or request.headers["host"] != urlsplit(self.origin).netloc
            or len(request.headers.getlist("authorization")) > 1
            or len(request.headers.getlist("origin")) > 1
            or any(
                len(request.headers.getlist(name)) > 1
                for name in ("mcp-protocol-version", "mcp-method", "mcp-name")
            )
            or ("origin" in request.headers and request.headers["origin"] != self.origin)
            or request.query_params
            or len(request.headers.get("authorization", "")) > 8200
        ):
            status = 403
        if (
            request.method == "POST"
            and request.headers.get("content-type", "").split(";", 1)[0] != "application/json"
        ):
            status = 415
        body = b""
        if not status and request.method == "POST":
            try:
                body = await request.body()
                value = json.loads(body, object_pairs_hook=no_duplicates)
                if (
                    not isinstance(value, dict)
                    or set(value) - {"jsonrpc", "id", "method", "params"}
                    or value.get("jsonrpc") != "2.0"
                    or value.get("method") not in METHODS
                    or (
                        "id" in value
                        and (
                            isinstance(value["id"], bool)
                            or not isinstance(value["id"], (str, int))
                            or len(str(value["id"])) > 64
                        )
                    )
                    or ("params" in value and not isinstance(value["params"], dict))
                ):
                    raise ValueError
                parameters = value.get("params", {})
                method = value["method"]
                protocol = request.headers.get("mcp-protocol-version")
                if protocol == "2026-07-28":
                    metadata = parameters.get("_meta", {})
                    if (
                        not isinstance(metadata, dict)
                        or metadata.get("io.modelcontextprotocol/protocolVersion") != protocol
                        or request.headers.get("mcp-method") != method
                        or (
                            method == "tools/call"
                            and request.headers.get("mcp-name") != parameters.get("name")
                        )
                    ):
                        raise ValueError
                allowed_parameters = {
                    "initialize": {"protocolVersion", "capabilities", "clientInfo", "_meta"},
                    "server/discover": {"_meta"},
                    "tools/call": {"name", "arguments", "_meta"},
                    "tools/list": {"cursor", "_meta"},
                    "ping": {"_meta"},
                    "notifications/initialized": {"_meta"},
                    "notifications/cancelled": {"requestId", "reason", "_meta"},
                }
                if set(parameters) - allowed_parameters[method]:
                    raise ValueError
                if method == "tools/call" and (
                    not isinstance(parameters.get("name"), str)
                    or not isinstance(parameters.get("arguments", {}), dict)
                ):
                    raise ValueError
                if value.get("method") == "initialize":
                    if value.get("params", {}).get("protocolVersion") not in PROTOCOLS - {
                        "2026-07-28"
                    }:
                        raise ValueError
                    information = parameters.get("clientInfo", {})
                    if (
                        not isinstance(information, dict)
                        or not isinstance(information.get("name"), str)
                        or not isinstance(information.get("version"), str)
                        or not isinstance(parameters.get("capabilities"), dict)
                    ):
                        raise ValueError
                elif request.headers.get("mcp-protocol-version") not in PROTOCOLS:
                    raise ValueError
            except (ValueError, RecursionError, UnicodeError, TypeError):
                status = 400
        if status:
            await JSONResponse({"error": "Invalid request"}, status_code=status)(
                scope, receive, send
            )
            return
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if request.method == "POST" and not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        async def auth_headers(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] in {401, 403}:
                headers = []
                for name, value in message.get("headers", []):
                    if name == b"www-authenticate" and b"scope=" not in value:
                        value += b', scope="memory:read"'
                    headers.append((name, value))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, replay, auth_headers)
        except MCPRateLimited:
            await JSONResponse(
                {"error": "Try again later"}, status_code=429, headers={"Retry-After": "60"}
            )(scope, receive, send)
        except SQLAlchemyError:
            await JSONResponse({"error": "Temporarily unavailable"}, status_code=503)(
                scope, receive, send
            )


def create_mcp(settings: Settings, engine: Engine) -> tuple[Server[None], Starlette]:
    introspector = Introspector(settings)
    gateway = Gateway(engine, introspector)
    server: Server[None] = Server(
        "KeepTabs",
        version="slice4",
        on_list_tools=gateway.list_tools,
        on_call_tool=gateway.call_tool,
        cache_hints={"server/discover": CacheHint(), "tools/list": CacheHint()},
    )
    application = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        max_request_body_size=65536,
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(settings.oidc_issuer),
            resource_server_url=AnyHttpUrl(settings.app_origin + "/mcp"),
            required_scopes=["memory:read"],
            validate_token_resource=True,
        ),
        token_verifier=BearerVerifier(introspector, engine),
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[urlsplit(settings.app_origin).netloc],
            allowed_origins=[settings.app_origin],
        ),
    )
    application.add_middleware(MCPBoundary, origin=settings.app_origin, engine=engine)
    return server, application
