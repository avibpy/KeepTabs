"""Deployment-owned configuration; request data never selects identity infrastructure."""

import json
import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, model_validator


class MCPSettings(BaseModel):
    """Fixed resource-server configuration, absent unless the operator enables it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    introspection_endpoint: str
    resource_client_id: str = Field(min_length=1, max_length=200)
    resource_client_secret: SecretStr
    public_client_ids: tuple[str, ...] = Field(min_length=1, max_length=8)
    public_client_redirects: dict[str, str]

    @model_validator(mode="after")
    def validate_clients(self) -> "MCPSettings":
        if (
            len(set(self.public_client_ids)) != len(self.public_client_ids)
            or self.resource_client_id in self.public_client_ids
            or not self.resource_client_secret.get_secret_value()
            or any(
                not identifier
                or len(identifier) > 200
                or not identifier.isascii()
                or any(char.isspace() for char in identifier)
                for identifier in self.public_client_ids
            )
        ):
            raise ValueError("Invalid fixed MCP registration")
        if set(self.public_client_redirects) != set(self.public_client_ids):
            raise ValueError("Every fixed client requires its registered callback")
        for redirect in self.public_client_redirects.values():
            parsed = urlsplit(redirect)
            if (
                parsed.scheme != "http"
                or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
                or parsed.path != "/callback"
                or parsed.port is None
                or not 1024 <= parsed.port <= 65535
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "Fixed native callbacks require an exact loopback host, port and path"
                )
        return self


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app_origin: str
    database_url: SecretStr
    oidc_issuer: str
    oidc_client_id: str
    oidc_client_secret: SecretStr
    oidc_authorization_endpoint: str
    oidc_token_endpoint: str
    oidc_jwks_uri: str
    ca_file: str | None = None
    web_dist: Path = Path("web/dist")
    mcp: MCPSettings | None = None

    @model_validator(mode="after")
    def validate_urls(self) -> "Settings":
        for value in (
            self.app_origin,
            self.oidc_issuer,
            self.oidc_authorization_endpoint,
            self.oidc_token_endpoint,
            self.oidc_jwks_uri,
            *((self.mcp.introspection_endpoint,) if self.mcp else ()),
        ):
            parsed = urlsplit(value)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("OIDC and application URLs must be fixed HTTPS URLs")
        if urlsplit(self.app_origin).path or self.app_origin.endswith("/"):
            raise ValueError("app_origin must contain only scheme and authority")
        if urlsplit(self.app_origin).hostname == urlsplit(self.oidc_issuer).hostname:
            raise ValueError("Use separate application and IdP hosts to isolate host-only cookies")
        if not self.database_url.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("A PostgreSQL Psycopg runtime connection is required")
        if self.mcp:
            endpoint = urlsplit(self.mcp.introspection_endpoint)
            issuer = urlsplit(self.oidc_issuer)
            if (endpoint.scheme, endpoint.netloc) != (issuer.scheme, issuer.netloc):
                raise ValueError("Introspection must use the configured issuer origin")
        return self

    @property
    def redirect_uri(self) -> str:
        return self.app_origin + "/auth/callback"

    def tls_context(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=self.ca_file)


def load_settings() -> Settings:
    path = Path(os.environ.get("KEEPTABS_CONFIG", ".context/local/settings.json"))
    try:
        return Settings.model_validate(json.loads(path.read_text()))
    except (OSError, ValueError, ValidationError):
        raise RuntimeError("Invalid deployment configuration") from None
