"""Mutation/audit atomicity, private session storage and bounded authority."""

import secrets
from uuid import uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from keeptabs.app import digest
from keeptabs.config import Settings
from keeptabs.db.store import bind_context
from tests.security.conftest import Account


def test_session_defaults_and_no_raw_handle(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with operator.connect() as connection:
        row = connection.execute(
            text(
                "SELECT token_hash, expires_at - created_at AS lifetime, revoked_at "
                "FROM auth.sessions WHERE token_hash = :h"
            ),
            {"h": digest(alice.token)},
        ).one()
        assert row[0] != alice.token
        assert row[1].total_seconds() == pytest.approx(86400, abs=1)
        assert row[2] is None
        columns = (
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'auth' AND table_name IN ('sessions', 'events')"
                )
            )
            .scalars()
            .all()
        )
        for name in ("access_token", "refresh_token", "id_token", "body", "content", "password"):
            assert name not in columns
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        rows = connection.execute(text("SELECT operation FROM public.audit_events")).scalars().all()
        assert rows == ["workspace.provisioned"]


def test_unknown_identity_cannot_provision(runtime: Engine, settings: Settings) -> None:
    with runtime.begin() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT * FROM auth.create_session(:issuer, :subject, :h, :csrf, :r, "
                    "clock_timestamp())"
                ),
                {
                    "issuer": settings.oidc_issuer,
                    "subject": "not-enrolled-" + str(uuid4()),
                    "h": digest(secrets.token_urlsafe(48)),
                    "csrf": "obviously-fake-csrf",
                    "r": uuid4(),
                },
            ).all()
            == []
        )


def test_provisioning_is_idempotent(
    runtime: Engine, accounts: tuple[Account, Account], settings: Settings
) -> None:
    alice, _ = accounts
    with runtime.begin() as connection:
        row = connection.execute(
            text(
                "SELECT * FROM auth.create_session(:issuer, :subject, :h, :csrf, :r, "
                "clock_timestamp())"
            ),
            {
                "issuer": settings.oidc_issuer,
                "subject": alice.subject,
                "h": digest(secrets.token_urlsafe(48)),
                "csrf": "obviously-fake-csrf",
                "r": uuid4(),
            },
        ).one()
        assert row[1] == alice.tenant_id
        bind_context(connection, alice.principal)
        assert connection.execute(text("SELECT count(*) FROM public.workspaces")).scalar_one() == 1
        assert (
            connection.execute(text("SELECT count(*) FROM public.audit_events")).scalar_one() == 1
        )


def test_audit_failure_rolls_back_session_and_workspace(
    runtime: Engine, operator: Engine, settings: Settings
) -> None:
    user, tenant, subject = uuid4(), uuid4(), "rollback-" + str(uuid4())
    handle = digest(secrets.token_urlsafe(48))
    with operator.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth.users(id, workspace_id, issuer, subject) "
                "VALUES (:id, :tenant, :issuer, :sub)"
            ),
            {"id": user, "tenant": tenant, "issuer": settings.oidc_issuer, "sub": subject},
        )
        connection.exec_driver_sql("""
CREATE FUNCTION auth.test_reject_audit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'synthetic audit failure'; END; $$;
CREATE TRIGGER test_reject_audit BEFORE INSERT ON public.audit_events
FOR EACH ROW EXECUTE FUNCTION auth.test_reject_audit();
""")
    try:
        with pytest.raises(DBAPIError), runtime.begin() as connection:
            connection.execute(
                text(
                    "SELECT * FROM auth.create_session(:issuer, :sub, :h, :csrf, :r, "
                    "clock_timestamp())"
                ),
                {
                    "issuer": settings.oidc_issuer,
                    "sub": subject,
                    "h": handle,
                    "csrf": "obviously-fake-csrf",
                    "r": uuid4(),
                },
            )
        with operator.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('keeptabs.tenant_id', :tenant, true), "
                    "set_config('keeptabs.user_id', :user, true)"
                ),
                {"tenant": str(tenant), "user": str(user)},
            )
            assert (
                connection.execute(
                    text("SELECT id FROM public.workspaces WHERE id = :id"), {"id": tenant}
                ).all()
                == []
            )
            assert (
                connection.execute(
                    text("SELECT token_hash FROM auth.sessions WHERE token_hash = :h"),
                    {"h": handle},
                ).all()
                == []
            )
    finally:
        with operator.begin() as connection:
            connection.exec_driver_sql(
                "DROP TRIGGER test_reject_audit ON public.audit_events; "
                "DROP FUNCTION auth.test_reject_audit()"
            )
            connection.execute(text("DELETE FROM auth.users WHERE id = :id"), {"id": user})


def test_login_expiry_and_one_use(runtime: Engine, operator: Engine) -> None:
    state, browser = digest(secrets.token_urlsafe(48)), digest(secrets.token_urlsafe(48))
    with runtime.begin() as connection:
        assert connection.execute(
            text("SELECT auth.begin_login(:s,:b,:n,:v,:r)"),
            {"s": state, "b": browser, "n": "fake-nonce", "v": "fake-verifier", "r": uuid4()},
        ).scalar_one()
    with operator.connect() as connection:
        seconds = connection.execute(
            text(
                "SELECT extract(epoch FROM expires_at - clock_timestamp()) "
                "FROM auth.login_transactions WHERE state_hash = :s"
            ),
            {"s": state},
        ).scalar_one()
        assert 290 < seconds <= 300
    with runtime.begin() as connection:
        assert (
            len(
                connection.execute(
                    text("SELECT * FROM auth.consume_login(:s,:b,:r)"),
                    {"s": state, "b": browser, "r": uuid4()},
                ).all()
            )
            == 1
        )
    with runtime.begin() as connection:
        assert (
            connection.execute(
                text("SELECT * FROM auth.consume_login(:s,:b,:r)"),
                {"s": state, "b": browser, "r": uuid4()},
            ).all()
            == []
        )


@pytest.mark.parametrize("action", ["disable", "revoke-sessions"])
def test_operator_revocation_is_audited_and_immediate(
    runtime: Engine,
    operator: Engine,
    settings: Settings,
    accounts: tuple[Account, Account],
    monkeypatch: pytest.MonkeyPatch,
    action: str,
) -> None:
    from keeptabs.db.store import authenticate
    from keeptabs.manage import main
    from tests.security.conftest import session_for

    alice, _ = accounts
    second, _ = session_for(runtime, settings, alice.subject)
    monkeypatch.setattr(
        "sys.argv",
        [
            "manage",
            action,
            "--issuer",
            settings.oidc_issuer,
            "--subject",
            alice.subject,
            "--test-database",
        ],
    )
    main()
    with runtime.begin() as connection:
        assert authenticate(connection, digest(alice.token)) is None
        assert authenticate(connection, digest(second)) is None
    with operator.connect() as connection:
        event = connection.execute(
            text(
                "SELECT actor_kind, actor_id, database_actor, operation FROM auth.events "
                "WHERE target_user_id = :user ORDER BY id DESC LIMIT 1"
            ),
            {"user": alice.user_id},
        ).one()
        assert event[0:3] == ("operator", None, "keeptabs_migrator")
        assert event[3] == (
            "account.disabled" if action == "disable" else "account.sessions_revoked"
        )


def test_expiry_is_rechecked_after_waiting_for_a_lock(
    runtime: Engine, operator: Engine, accounts: tuple[Account, Account]
) -> None:
    import time
    from concurrent.futures import ThreadPoolExecutor

    from keeptabs.db.store import authenticate

    alice, _ = accounts

    def resolve() -> bool:
        with runtime.begin() as connection:
            return authenticate(connection, digest(alice.token)) is not None

    with ThreadPoolExecutor(max_workers=1) as workers:
        with operator.begin() as connection:
            connection.execute(
                text("SELECT id FROM auth.users WHERE id = :id FOR UPDATE"), {"id": alice.user_id}
            )
            connection.execute(
                text(
                    "UPDATE auth.sessions SET expires_at = clock_timestamp() "
                    "+ interval '250 milliseconds' WHERE token_hash = :h"
                ),
                {"h": digest(alice.token)},
            )
            pending = workers.submit(resolve)
            time.sleep(0.4)
            assert not pending.done()
        assert pending.result(timeout=5) is False
