"""Reproduce the reviewed user/session/FK lock cycle with real concurrent connections."""

import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import Engine, text

from keeptabs import manage
from keeptabs.app import digest
from keeptabs.config import Settings
from tests.security.conftest import Account


@pytest.mark.parametrize("operation", ["disable", "login"])
def test_disable_or_login_and_logout_commit_without_deadlock(
    runtime: Engine,
    operator: Engine,
    settings: Settings,
    accounts: tuple[Account, Account],
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    alice, _ = accounts
    monkeypatch.setattr(
        "sys.argv",
        [
            "manage",
            "disable",
            "--issuer",
            settings.oidc_issuer,
            "--subject",
            alice.subject,
            "--test-database",
        ],
    )
    with operator.begin() as connection:
        connection.exec_driver_sql("""
CREATE FUNCTION auth.test_pause_revocation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.operation = 'session.revoked' THEN PERFORM pg_advisory_xact_lock(551209); END IF;
    RETURN NEW;
END; $$;
CREATE TRIGGER test_pause_revocation BEFORE INSERT ON auth.events
FOR EACH ROW EXECUTE FUNCTION auth.test_pause_revocation();
""")

    def logout() -> None:
        with runtime.begin() as connection:
            connection.execute(
                text("SELECT auth.revoke_session(:h,gen_random_uuid())"), {"h": digest(alice.token)}
            )

    def replace_login() -> None:
        with runtime.begin() as connection:
            connection.execute(
                text(
                    "SELECT * FROM auth.create_session(:issuer,:sub,:h,:csrf,:r,clock_timestamp())"
                ),
                {
                    "issuer": settings.oidc_issuer,
                    "sub": alice.subject,
                    "h": digest(secrets.token_urlsafe(48)),
                    "csrf": "synthetic-csrf",
                    "r": uuid4(),
                },
            )
            connection.execute(
                text("SELECT auth.revoke_session(:h,gen_random_uuid())"), {"h": digest(alice.token)}
            )

    try:
        with operator.connect().execution_options(isolation_level="AUTOCOMMIT") as barrier:
            barrier.execute(text("SELECT pg_advisory_lock(551209)"))
            try:
                with ThreadPoolExecutor(max_workers=2) as workers:
                    revoking = workers.submit(logout)
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        waiting = barrier.execute(
                            text(
                                "SELECT count(*) FROM pg_locks WHERE locktype='advisory' "
                                "AND objid=551209 AND NOT granted"
                            )
                        ).scalar_one()
                        if waiting:
                            break
                        time.sleep(0.01)
                    assert waiting == 1
                    disabling = workers.submit(
                        manage.main if operation == "disable" else replace_login
                    )
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        if operation == "disable":
                            waiting_operator = barrier.execute(
                                text(
                                    "SELECT count(*) FROM pg_stat_activity WHERE "
                                    "application_name='keeptabs-operator' "
                                    "AND wait_event_type='Lock'"
                                )
                            ).scalar_one()
                        else:
                            waiting_operator = barrier.execute(
                                text(
                                    "SELECT count(*) FROM pg_locks WHERE locktype='transactionid' "
                                    "AND NOT granted"
                                )
                            ).scalar_one()
                        if waiting_operator:
                            break
                        time.sleep(0.01)
                    assert waiting_operator == 1
                    barrier.execute(text("SELECT pg_advisory_unlock(551209)"))
                    revoking.result(timeout=5)
                    disabling.result(timeout=5)
            finally:
                barrier.execute(text("SELECT pg_advisory_unlock(551209)"))
    finally:
        with operator.begin() as connection:
            connection.exec_driver_sql(
                "DROP TRIGGER test_pause_revocation ON auth.events; "
                "DROP FUNCTION auth.test_pause_revocation()"
            )
    with operator.connect() as connection:
        active = connection.execute(
            text("SELECT active FROM auth.users WHERE id=:u"), {"u": alice.user_id}
        ).scalar_one()
        remaining = connection.execute(
            text("SELECT count(*) FROM auth.sessions WHERE user_id=:u AND revoked_at IS NULL"),
            {"u": alice.user_id},
        ).scalar_one()
        assert active is (operation == "login")
        assert remaining == (1 if operation == "login" else 0)
