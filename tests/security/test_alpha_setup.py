"""Setup remains read only and the accepted image exception cannot self-extend."""

import json
import shlex
import tomllib
from datetime import date
from pathlib import Path

import pytest
from local.readiness import verify
from pydantic import SecretStr

from keeptabs.client_setup import render
from keeptabs.config import MCPSettings, Settings


@pytest.fixture
def profile(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "mcp": MCPSettings(
                introspection_endpoint=settings.oidc_issuer
                + "/protocol/openid-connect/token/introspect",
                resource_client_id="synthetic-resource",
                resource_client_secret=SecretStr("synthetic-server-secret"),
                public_client_ids=("keeptabs-claude-2-1-351", "keeptabs-codex-0-164-0"),
                public_client_redirects={
                    "keeptabs-claude-2-1-351": "http://localhost:59343/callback",
                    "keeptabs-codex-0-164-0": "http://127.0.0.1:59344/callback",
                },
            )
        }
    )


@pytest.mark.parametrize("proposals", [False, True])
def test_generated_profiles_are_public_fixed_and_read_only_by_default(
    profile: Settings, proposals: bool
) -> None:
    claude = render(profile, "claude", proposals=proposals)
    command = next(line for line in claude.splitlines() if line.startswith("claude mcp add-json"))
    config = json.loads(shlex.split(command)[-1])
    assert config["url"] == profile.app_origin + "/mcp"
    assert config["oauth"]["clientId"] == "keeptabs-claude-2-1-351"
    assert config["oauth"]["callbackPort"] == 59343
    scopes = ["memory:read", "offline_access"] + (["propose:memory"] if proposals else [])
    assert config["oauth"]["scopes"].split() == scopes
    codex = render(profile, "codex", proposals=proposals)
    parsed = tomllib.loads(codex)["mcp_servers"]["keeptabs"]
    assert parsed["scopes"] == scopes
    assert parsed["required"] is True
    assert parsed["oauth"]["callback_url"] == "http://127.0.0.1:59344/callback"
    for output in (claude, codex):
        assert "synthetic-server-secret" not in output
        assert profile.oidc_client_secret.get_secret_value() not in output
        assert "Browser consent and exact record-version grants are still required" in output


def test_unreviewed_or_nonlocal_profiles_are_not_generated(
    profile: Settings, settings: Settings
) -> None:
    with pytest.raises(ValueError, match="Choose"):
        render(settings, "claude")
    with pytest.raises(ValueError, match="Choose"):
        render(profile, "unknown-client")
    with pytest.raises(ValueError, match="loopback"):
        render(profile.model_copy(update={"app_origin": "https://unreviewed.invalid"}), "codex")


def test_reference_exception_expires_without_extension() -> None:
    review = json.loads(Path("docs/security/slice5-container-review.json").read_text())
    compose = Path("local/compose.yaml").read_text()
    assert review["exception"]["expires"] == "2026-12-31"
    verify(date(2026, 12, 31), review, compose)
    with pytest.raises(ValueError, match="expired"):
        verify(date(2027, 1, 1), review, compose)
    with pytest.raises(ValueError, match="differs"):
        verify(
            date(2026, 12, 18),
            review,
            compose.replace(review["selected_image"], "quay.io/keycloak/keycloak:latest"),
        )


def test_policy_setup_before_first_login_fails_with_actionable_message(
    operator: object,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from uuid import uuid4

    from sqlalchemy import Engine, text

    from keeptabs import manage

    assert isinstance(operator, Engine)
    user, tenant = uuid4(), uuid4()
    subject = "synthetic-unprovisioned-" + str(user)
    with operator.begin() as connection:
        connection.execute(
            text("INSERT INTO auth.users(id,workspace_id,issuer,subject) VALUES(:u,:t,:i,:s)"),
            {"u": user, "t": tenant, "i": settings.oidc_issuer, "s": subject},
        )
    try:
        monkeypatch.setattr(
            "sys.argv",
            [
                "manage",
                "enable-mcp",
                "--issuer",
                settings.oidc_issuer,
                "--subject",
                subject,
                "--test-database",
            ],
        )
        with pytest.raises(SystemExit) as stopped:
            manage.main()
        assert stopped.value.code == 2
        assert "Sign in once" in capsys.readouterr().err
        with operator.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT count(*) FROM auth.mcp_policies WHERE tenant_id=:t"), {"t": tenant}
                ).scalar_one()
                == 0
            )
    finally:
        with operator.begin() as connection:
            connection.execute(text("DELETE FROM auth.users WHERE id=:u"), {"u": user})
