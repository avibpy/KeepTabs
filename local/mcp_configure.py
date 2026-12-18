"""Prepare fixed synthetic reference registrations; no Keycloak administrative API."""

import json
import secrets
from pathlib import Path


def main() -> None:
    local = Path(".context/local")
    settings = json.loads((local / "settings.json").read_text())
    operator = json.loads((local / "operator.json").read_text())
    port = int(operator["app_port"])
    if port > 65530:
        raise ValueError("Local callback ports unavailable")
    realm = json.loads((local / "realm.json").read_text())
    if realm["realm"] != "keeptabs" or any(
        user["username"] not in {"local-alice", "local-bob"} for user in realm["users"]
    ):
        raise ValueError("Reference configuration requires only synthetic local accounts")
    clients = {
        "keeptabs-claude-2-1-351": f"http://localhost:{port + 3}/callback",
        "keeptabs-codex-0-164-0": f"http://127.0.0.1:{port + 4}/callback",
    }
    resource = "keeptabs-mcp-resource"
    secret = settings.get("mcp", {}).get("resource_client_secret") or secrets.token_hex(32)
    mcp = {
        "introspection_endpoint": settings["oidc_issuer"]
        + "/protocol/openid-connect/token/introspect",
        "resource_client_id": resource,
        "resource_client_secret": secret,
        "public_client_ids": list(clients),
        "public_client_redirects": clients,
    }
    for name in ("settings.json",):
        path = local / name
        configuration = json.loads(path.read_text())
        configuration["mcp"] = mcp
        path.write_text(json.dumps(configuration, indent=2) + "\n")
        path.chmod(0o600)
    realm.update(
        {
            "accessTokenLifespan": 600,
            "accessCodeLifespan": 60,
            "accessCodeLifespanLogin": 300,
            "revokeRefreshToken": True,
            "refreshTokenMaxReuse": 0,
            "ssoSessionIdleTimeout": 3600,
            "ssoSessionMaxLifespan": 86400,
            "clientSessionIdleTimeout": 3600,
            "clientSessionMaxLifespan": 86400,
            "offlineSessionIdleTimeout": 3600,
            "offlineSessionMaxLifespanEnabled": True,
            "offlineSessionMaxLifespan": 86400,
            "registrationAllowed": False,
        }
    )
    keep = {
        client["clientId"]: client
        for client in realm["clients"]
        if client["clientId"] not in {*clients, resource}
    }
    keep[resource] = {
        "clientId": resource,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": False,
        "secret": secret,
        "standardFlowEnabled": False,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False,
        "fullScopeAllowed": False,
        "redirectUris": [],
        "webOrigins": [],
    }
    scopes = {scope["name"]: scope for scope in realm.get("clientScopes", [])}
    # Explicit scopes avoid dropping Keycloak's required basic mappers when an
    # offline realm import supplies a custom clientScopes collection.
    scopes["basic"] = {
        "name": "basic",
        "protocol": "openid-connect",
        "attributes": {"include.in.token.scope": "false", "display.on.consent.screen": "false"},
        "protocolMappers": [
            {
                "name": "auth_time",
                "protocol": "openid-connect",
                "protocolMapper": "oidc-usersessionmodel-note-mapper",
                "consentRequired": False,
                "config": {
                    "user.session.note": "AUTH_TIME",
                    "claim.name": "auth_time",
                    "jsonType.label": "long",
                    "id.token.claim": "true",
                    "access.token.claim": "true",
                    "introspection.token.claim": "true",
                    "userinfo.token.claim": "false",
                },
            },
            {
                "name": "sub",
                "protocol": "openid-connect",
                "protocolMapper": "oidc-sub-mapper",
                "consentRequired": False,
                "config": {"access.token.claim": "true", "introspection.token.claim": "true"},
            },
        ],
    }
    keep["keeptabs-web"]["defaultClientScopes"] = ["basic"]
    realm["defaultDefaultClientScopes"] = ["basic"]
    roles = realm.setdefault("roles", {}).setdefault("realm", [])
    if not any(role["name"] == "offline_access" for role in roles):
        roles.append(
            {"name": "offline_access", "description": "Bounded reference-client refresh permission"}
        )
    for user in realm["users"]:
        user["realmRoles"] = sorted(set(user.get("realmRoles", [])) | {"offline_access"})
    realm["scopeMappings"] = [
        item
        for item in realm.get("scopeMappings", [])
        if item.get("clientScope") != "offline_access"
    ] + [{"clientScope": "offline_access", "roles": ["offline_access"]}]
    scopes["offline_access"] = {
        "name": "offline_access",
        "protocol": "openid-connect",
        "description": "Bounded refresh for the fixed local clients",
        "attributes": {
            "include.in.token.scope": "true",
            "display.on.consent.screen": "true",
            "consent.screen.text": (
                "Allow refresh within the configured 60-minute idle / 24-hour limit"
            ),
        },
    }
    for name in ("memory:read", "propose:memory"):
        scopes[name] = {
            "name": name,
            "protocol": "openid-connect",
            "attributes": {
                "include.in.token.scope": "true",
                "display.on.consent.screen": "true",
                "consent.screen.text": (
                    "Read explicitly granted private KeepTabs records"
                    if name == "memory:read"
                    else "Submit private proposals for browser review; no authoritative edits"
                ),
            },
        }
    for client, redirect in clients.items():
        keep[client] = {
            "clientId": client,
            "name": client + " (public registration; software identity is not attested)",
            "enabled": True,
            "protocol": "openid-connect",
            "publicClient": True,
            "standardFlowEnabled": True,
            "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": False,
            "serviceAccountsEnabled": False,
            "consentRequired": True,
            "fullScopeAllowed": False,
            "redirectUris": [redirect],
            "webOrigins": [],
            "defaultClientScopes": ["basic", "memory:read"],
            "optionalClientScopes": ["propose:memory", "offline_access"],
            "attributes": {
                "pkce.code.challenge.method": "S256",
                "access.token.lifespan": "600",
                "oauth2.device.authorization.grant.enabled": "false",
                "oidc.ciba.grant.enabled": "false",
            },
            "protocolMappers": [
                {
                    "name": "KeepTabs introspection client audience",
                    "protocol": "openid-connect",
                    "protocolMapper": "oidc-audience-mapper",
                    "consentRequired": False,
                    "config": {
                        "included.client.audience": resource,
                        "access.token.claim": "true",
                        "id.token.claim": "false",
                        "introspection.token.claim": "true",
                    },
                },
                {
                    "name": "KeepTabs exact resource URL audience",
                    "protocol": "openid-connect",
                    "protocolMapper": "oidc-audience-mapper",
                    "consentRequired": False,
                    "config": {
                        "included.custom.audience": settings["app_origin"] + "/mcp",
                        "access.token.claim": "true",
                        "id.token.claim": "false",
                        "introspection.token.claim": "true",
                    },
                },
            ],
        }
    realm["clients"] = list(keep.values())
    realm["clientScopes"] = list(scopes.values())
    (local / "realm.json").write_text(json.dumps(realm, indent=2) + "\n")
    (local / "realm.json").chmod(0o644)


if __name__ == "__main__":
    main()
