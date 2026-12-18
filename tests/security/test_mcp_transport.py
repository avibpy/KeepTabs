"""The SDK's HTTPX2 dependency must not weaken the existing OIDC boundary."""

import asyncio

import httpx2
import pytest

from keeptabs.auth.transport import BoundedOAuthTransport, ProviderResponseInvalid
from keeptabs.config import Settings
from tests.security.test_auth_hardening import faulty_provider


@pytest.mark.parametrize("mode", ["limit_over", "chunked_over", "gzip_valid"])
def test_httpx2_preserves_bounded_identity_wire_responses(settings: Settings, mode: str) -> None:
    async def read(origin: str) -> None:
        async with httpx2.AsyncClient(
            transport=BoundedOAuthTransport(settings.tls_context()),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            with pytest.raises(ProviderResponseInvalid):
                await client.get(origin + "/body")

    with faulty_provider(mode) as origin:
        asyncio.run(read(origin))


def test_httpx2_accepts_exact_wire_limit(settings: Settings) -> None:
    async def read(origin: str) -> int:
        async with httpx2.AsyncClient(
            transport=BoundedOAuthTransport(settings.tls_context()),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = await client.get(origin + "/body")
            assert isinstance(response.json(), dict)
            return len(response.content)

    with faulty_provider("limit_exact") as origin:
        assert asyncio.run(read(origin)) == 131072
