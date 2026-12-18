"""Live Keycloak metadata, code+PKCE, resource audiences, refresh and revocation."""

import pytest

from keeptabs.config import Settings
from keeptabs.mcp.tokens import Introspector
from keeptabs.records.authorization import AccessDenied
from tests.security.mcp_oidc_helpers import configured, live_oauth


@pytest.mark.parametrize("client_id", ["keeptabs-claude-2-1-351", "keeptabs-codex-0-164-0"])
def test_real_fixed_client_refresh_and_revocation(settings: Settings, client_id: str) -> None:
    settings = configured(settings)
    with live_oauth(settings, client_id, "memory:read offline_access") as (oauth, token):
        introspector = Introspector(settings)
        before = introspector.verify(token["access_token"])
        assert before.subject == "11111111-1111-4111-8111-111111111111"
        assert before.client_id == client_id
        assert "memory:read" in before.scopes
        assert "propose:memory" not in before.scopes
        endpoint = settings.oidc_issuer + "/protocol/openid-connect/"
        old_refresh = token["refresh_token"]
        refreshed = oauth.refresh_token(
            endpoint + "token",
            refresh_token=old_refresh,
            scope="memory:read offline_access",
            resource=settings.app_origin + "/mcp",
        )
        assert refreshed["refresh_token"] != old_refresh
        assert introspector.verify(refreshed["access_token"]).subject == before.subject
        refresh_hint = "refresh_token"  # RFC 7009 token classification, not a credential.
        response = oauth.revoke_token(
            endpoint + "revoke", token=refreshed["refresh_token"], token_type_hint=refresh_hint
        )
        assert response.status_code == 200
        with pytest.raises(AccessDenied):
            introspector.verify(refreshed["access_token"])
