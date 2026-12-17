"""Generate synthetic local-only accounts/configuration; never print credentials."""

import hashlib
import json
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".context" / "local"


def write(name: str, value: str) -> None:
    path = LOCAL / name
    path.write_text(value)
    path.chmod(0o600)


def main() -> None:
    LOCAL.mkdir(parents=True, exist_ok=True, mode=0o700)
    LOCAL.chmod(0o700)
    (LOCAL / "tls").mkdir(mode=0o700, exist_ok=True)
    if (LOCAL / "settings.json").exists():
        return
    port = int(os.environ.get("CONDUCTOR_PORT", "8443"))
    if not 1024 <= port <= 65530:
        raise ValueError("Invalid local port")
    admin, migration, runtime, identity_db, client, alice, bob = (
        secrets.token_hex(24) for _ in range(7)
    )
    app_origin = f"https://localhost:{port}"
    issuer = f"https://127.0.0.1:{port + 1}/realms/keeptabs"
    database = f"postgresql+psycopg://keeptabs_runtime:{runtime}@127.0.0.1:{port + 2}/"
    migrator = f"postgresql+psycopg://keeptabs_migrator:{migration}@127.0.0.1:{port + 2}/"
    settings = {
        "app_origin": app_origin,
        "database_url": database + "keeptabs",
        "oidc_issuer": issuer,
        "oidc_client_id": "keeptabs-web",
        "oidc_client_secret": client,
        "oidc_authorization_endpoint": issuer + "/protocol/openid-connect/auth",
        "oidc_token_endpoint": issuer + "/protocol/openid-connect/token",
        "oidc_jwks_uri": issuer + "/protocol/openid-connect/certs",
        "ca_file": str(LOCAL / "tls" / "ca.crt"),
        "web_dist": str(ROOT / "web" / "dist"),
    }
    write("settings.json", json.dumps(settings, indent=2) + "\n")
    write(
        "test-settings.json",
        json.dumps({**settings, "database_url": database + "keeptabs_test"}, indent=2) + "\n",
    )
    write(
        "operator.json",
        json.dumps(
            {
                "migration_url": migrator + "keeptabs",
                "test_migration_url": migrator + "keeptabs_test",
                "app_port": port,
                "app_origin": app_origin,
                "issuer": issuer,
            },
            indent=2,
        )
        + "\n",
    )
    project = hashlib.sha256(str(ROOT).encode()).hexdigest()[:10]
    write(
        "compose.env",
        f"COMPOSE_PROJECT_NAME=keeptabs-{project}\n"
        f"POSTGRES_PORT={port + 2}\nOIDC_PORT={port + 1}\n"
        f"KEYCLOAK_DB_PASSWORD={identity_db}\n",
    )
    write("postgres-password", admin)
    # Only fixed identifiers and locally generated hex strings enter bootstrap SQL.
    write(
        "bootstrap.sql",
        f"""
CREATE ROLE keeptabs_migrator LOGIN PASSWORD '{migration}'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE keeptabs_runtime LOGIN PASSWORD '{runtime}'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE keycloak_local LOGIN PASSWORD '{identity_db}'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE DATABASE keeptabs OWNER keeptabs_migrator;
CREATE DATABASE keeptabs_test OWNER keeptabs_migrator;
CREATE DATABASE keycloak OWNER keycloak_local;
REVOKE ALL ON DATABASE keeptabs, keeptabs_test FROM PUBLIC;
GRANT CONNECT ON DATABASE keeptabs, keeptabs_test TO keeptabs_runtime;
REVOKE ALL ON DATABASE keycloak FROM PUBLIC;
""",
    )
    realm = {
        "realm": "keeptabs",
        "enabled": True,
        "sslRequired": "all",
        "registrationAllowed": False,
        "resetPasswordAllowed": False,
        "loginWithEmailAllowed": False,
        "duplicateEmailsAllowed": False,
        "bruteForceProtected": True,
        "clients": [
            {
                "clientId": "keeptabs-web",
                "enabled": True,
                "protocol": "openid-connect",
                "publicClient": False,
                "secret": client,
                "standardFlowEnabled": True,
                "implicitFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "serviceAccountsEnabled": False,
                "redirectUris": [app_origin + "/auth/callback"],
                "webOrigins": [],
                "attributes": {"pkce.code.challenge.method": "S256"},
            }
        ],
        "users": [
            {
                "id": "11111111-1111-4111-8111-111111111111",
                "username": "local-alice",
                "firstName": "Local",
                "lastName": "Alice",
                "email": "local-alice@example.invalid",
                "emailVerified": True,
                "enabled": True,
                "credentials": [{"type": "password", "value": alice, "temporary": False}],
            },
            {
                "id": "22222222-2222-4222-8222-222222222222",
                "username": "local-bob",
                "firstName": "Local",
                "lastName": "Bob",
                "email": "local-bob@example.invalid",
                "emailVerified": True,
                "enabled": True,
                "credentials": [{"type": "password", "value": bob, "temporary": False}],
            },
        ],
    }
    write("realm.json", json.dumps(realm, indent=2) + "\n")
    write(
        "test-accounts.json",
        json.dumps(
            {
                "alice": {
                    "username": "local-alice",
                    "firstName": "Local",
                    "lastName": "Alice",
                    "email": "local-alice@example.invalid",
                    "emailVerified": True,
                    "password": alice,
                },
                "bob": {
                    "username": "local-bob",
                    "firstName": "Local",
                    "lastName": "Bob",
                    "email": "local-bob@example.invalid",
                    "emailVerified": True,
                    "password": bob,
                },
            },
            indent=2,
        )
        + "\n",
    )
    # Container users may read these mounted files; the enclosing directory stays 0700.
    for name in ("realm.json", "bootstrap.sql", "postgres-password"):
        (LOCAL / name).chmod(0o644)


if __name__ == "__main__":
    main()
