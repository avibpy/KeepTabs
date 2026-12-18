"""Real PostgreSQL fixtures. Missing services/configuration fail, never skip."""

import json
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text

from keeptabs.app import create_app, digest
from keeptabs.config import Settings
from keeptabs.db.store import Principal, create_db


@pytest.fixture(scope="session")
def settings() -> Settings:
    path = Path(".context/local/test-settings.json")
    if not path.is_file():
        raise RuntimeError("Run scripts/local.sh setup-ci (or setup) before integration tests")
    result = Settings.model_validate_json(path.read_text())
    if not result.database_url.get_secret_value().endswith("/keeptabs_test"):
        raise RuntimeError("Security tests require the separate keeptabs_test database")
    return result


@pytest.fixture(scope="session")
def runtime(settings: Settings) -> Iterator[Engine]:
    engine = create_db(settings)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT current_user")).scalar_one() == "keeptabs_runtime"
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def operator(settings: Settings) -> Iterator[Engine]:
    config = json.loads(Path(".context/local/operator.json").read_text())
    engine = create_engine(config["test_migration_url"], hide_parameters=True)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT current_database()")).scalar_one() == "keeptabs_test"
    yield engine
    engine.dispose()


@dataclass(frozen=True)
class Account:
    user_id: UUID
    tenant_id: UUID
    subject: str
    token: str
    csrf: str

    @property
    def principal(self) -> Principal:
        return Principal(self.user_id, self.tenant_id, self.csrf)


def session_for(runtime: Engine, settings: Settings, subject: str) -> tuple[str, str]:
    token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    with runtime.begin() as connection:
        row = connection.execute(
            text(
                "SELECT * FROM auth.create_session(:issuer, :sub, :hash, :csrf, :r, "
                "clock_timestamp())"
            ),
            {
                "issuer": settings.oidc_issuer,
                "sub": subject,
                "hash": digest(token),
                "csrf": csrf,
                "r": uuid4(),
            },
        ).one()
        assert row is not None
    return token, csrf


@pytest.fixture
def accounts(
    operator: Engine, runtime: Engine, settings: Settings
) -> Iterator[tuple[Account, Account]]:
    result: list[Account] = []
    for _ in range(2):
        user_id, tenant_id, subject = uuid4(), uuid4(), "synthetic-" + str(uuid4())
        with operator.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO auth.users(id, workspace_id, issuer, subject) "
                    "VALUES (:id, :tenant, :issuer, :sub)"
                ),
                {
                    "id": user_id,
                    "tenant": tenant_id,
                    "issuer": settings.oidc_issuer,
                    "sub": subject,
                },
            )
        token, csrf = session_for(runtime, settings, subject)
        result.append(Account(user_id, tenant_id, subject, token, csrf))
    yield result[0], result[1]
    # Keep test evidence attributable, but remove synthetic identity/session data.
    # FK order and transaction-local RLS context are intentional.
    for account in result:
        with operator.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('keeptabs.tenant_id', :tenant, true), "
                    "set_config('keeptabs.user_id', :user, true)"
                ),
                {"tenant": str(account.tenant_id), "user": str(account.user_id)},
            )
            connection.execute(
                text("DELETE FROM auth.sessions WHERE user_id = :id"), {"id": account.user_id}
            )
            connection.execute(
                text("DELETE FROM public.record_versions WHERE tenant_id = :id"),
                {"id": account.tenant_id},
            )
            connection.execute(
                text("DELETE FROM public.records WHERE tenant_id = :id"),
                {"id": account.tenant_id},
            )
            connection.execute(
                text("DELETE FROM public.audit_events WHERE tenant_id = :id"),
                {"id": account.tenant_id},
            )
            connection.execute(
                text("DELETE FROM public.workspaces WHERE id = :id"), {"id": account.tenant_id}
            )
            connection.execute(
                text("DELETE FROM auth.events WHERE actor_id = :id OR target_user_id = :id"),
                {"id": account.user_id},
            )
            connection.execute(
                text("DELETE FROM auth.users WHERE id = :id"), {"id": account.user_id}
            )


@pytest.fixture
def client(settings: Settings, operator: Engine) -> Iterator[TestClient]:
    with operator.begin() as connection:
        connection.execute(text("DELETE FROM auth.request_limits"))
    with TestClient(create_app(settings), base_url=settings.app_origin) as browser:
        yield browser
