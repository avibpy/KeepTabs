"""Bound actual request bytes before framework JSON parsing, including absent lengths."""

import asyncio

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RequestLimits:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        maximum = (
            65536 if scope["path"].startswith("/api/records") or scope["path"] == "/mcp" else 1024
        )
        if (
            scope["path"].startswith("/api/records")
            and scope["method"] in {"POST", "PUT", "DELETE"}
            and request.headers.get("content-type", "").split(";", 1)[0] != "application/json"
        ):
            await JSONResponse({"detail": "JSON required"}, status_code=415)(scope, receive, send)
            return
        body = bytearray()
        status = 0
        if request.headers.get("content-encoding", "identity") != "identity":
            status = 415
        else:
            try:
                async with asyncio.timeout(10):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        body.extend(message.get("body", b""))
                        if len(body) > maximum:
                            status = 413
                            break
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                status = 408
        if scope["method"] in {"GET", "HEAD"} and body:
            status = 422
        if status:
            await JSONResponse({"detail": "Invalid request"}, status_code=status)(
                scope, receive, send
            )
            return
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
