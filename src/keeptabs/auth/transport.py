"""Bound provider wire bytes before Authlib parses or decompresses responses."""

import ssl

import httpx
import httpx2

MAX_PROVIDER_BYTES = 131072


class ProviderResponseInvalid(Exception):
    """No untrusted response body is retained in the error."""


class BoundedTransport(httpx.AsyncBaseTransport):
    def __init__(self, context: ssl.SSLContext) -> None:
        self.inner = httpx.AsyncHTTPTransport(verify=context, trust_env=False)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.headers["accept-encoding"] = "identity"
        response = await self.inner.handle_async_request(request)
        try:
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ProviderResponseInvalid
            length = response.headers.get("content-length")
            if length is not None and (int(length) < 0 or int(length) > MAX_PROVIDER_BYTES):
                raise ProviderResponseInvalid
            body = bytearray()
            async for part in response.aiter_raw(chunk_size=8192):
                if len(body) + len(part) > MAX_PROVIDER_BYTES:
                    raise ProviderResponseInvalid
                body.extend(part)
            return httpx.Response(
                response.status_code, headers=response.headers, content=bytes(body), request=request
            )
        finally:
            await response.aclose()

    async def aclose(self) -> None:
        await self.inner.aclose()


class BoundedOAuthTransport(httpx2.AsyncBaseTransport):
    """Authlib 1.9.11 selects HTTPX2 when present; stream classes are incompatible.

    Keep this explicit adapter instead of monkey-patching either library or
    weakening the existing HTTPX boundary used for JWKS and its regressions.
    """

    def __init__(self, context: ssl.SSLContext) -> None:
        self.inner = httpx2.AsyncHTTPTransport(verify=context, trust_env=False)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        request.headers["accept-encoding"] = "identity"
        response = await self.inner.handle_async_request(request)
        try:
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ProviderResponseInvalid
            length = response.headers.get("content-length")
            if length is not None and (int(length) < 0 or int(length) > MAX_PROVIDER_BYTES):
                raise ProviderResponseInvalid
            body = bytearray()
            async for part in response.aiter_raw(chunk_size=8192):
                if len(body) + len(part) > MAX_PROVIDER_BYTES:
                    raise ProviderResponseInvalid
                body.extend(part)
            return httpx2.Response(
                response.status_code, headers=response.headers, content=bytes(body), request=request
            )
        finally:
            await response.aclose()

    async def aclose(self) -> None:
        await self.inner.aclose()
