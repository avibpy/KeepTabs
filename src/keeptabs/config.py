"""Deployment-owned configuration; request data never selects identity infrastructure."""

import json
import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError, model_validator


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

    @model_validator(mode="after")
    def validate_urls(self) -> "Settings":
        for value in (
            self.app_origin,
            self.oidc_issuer,
            self.oidc_authorization_endpoint,
            self.oidc_token_endpoint,
            self.oidc_jwks_uri,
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
