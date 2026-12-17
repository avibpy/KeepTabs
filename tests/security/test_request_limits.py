"""Actual body-bound enforcement independently of the app's advertised-length checks."""

import asyncio

from starlette.types import Message, Receive, Scope, Send

from keeptabs.auth.limits import RequestLimits


def test_multi_message_asgi_input_without_length_or_transfer_encoding() -> None:
    output: list[Message] = []
    reached = False

    async def downstream(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal reached
        reached = True

    messages: list[Message] = [
        {"type": "http.request", "body": b"x" * 40000, "more_body": True},
        {"type": "http.request", "body": b"x" * 40000, "more_body": False},
    ]

    async def receive() -> Message:
        return messages.pop(0)

    async def send(message: Message) -> None:
        output.append(message)

    asyncio.run(
        RequestLimits(downstream)(
            {
                "type": "http",
                "path": "/api/records",
                "method": "POST",
                "headers": [(b"content-type", b"application/json")],
            },
            receive,
            send,
        )
    )
    assert not reached
    assert output[0]["status"] == 413
    assert output[-1]["body"] == b'{"detail":"Invalid request"}'
