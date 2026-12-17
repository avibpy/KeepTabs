"""RT-TEN-01 / RT-DB-01/02: actual PostgreSQL runtime role, not SQLite or mocks."""

from uuid import uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from keeptabs.app import digest
from keeptabs.db.store import authenticate, bind_context, workspace
from tests.security.conftest import Account


def test_runtime_role_and_forced_rls(runtime: Engine) -> None:
    with runtime.connect() as connection:
        role = connection.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreaterole FROM pg_roles "
                "WHERE rolname = current_user"
            )
        ).one()
        assert role == (False, False, False)
        rows = connection.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity, "
                "pg_get_userbyid(relowner) <> current_user FROM pg_class "
                "WHERE oid IN ('public.workspaces'::regclass, 'public.audit_events'::regclass)"
            )
        ).all()
        assert len(rows) == 2
        assert all(tuple(row[1:]) == (True, True, True) for row in rows)


def test_missing_context_and_pool_reuse_deny(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with runtime.begin() as connection:
        assert connection.execute(text("SELECT id FROM public.workspaces")).all() == []
        bind_context(connection, alice.principal)
        assert (
            connection.execute(text("SELECT id FROM public.workspaces")).scalar_one()
            == alice.tenant_id
        )
    with runtime.begin() as connection:
        assert connection.execute(text("SELECT id FROM public.workspaces")).all() == []
        assert connection.execute(text("SELECT id FROM public.audit_events")).all() == []
    with runtime.connect() as connection:
        trans = connection.begin()
        bind_context(connection, alice.principal)
        trans.rollback()
        assert connection.execute(text("SELECT id FROM public.workspaces")).all() == []


def test_two_tenant_reads_and_history(runtime: Engine, accounts: tuple[Account, Account]) -> None:
    alice, bob = accounts
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        assert workspace(connection, alice.principal) == alice.tenant_id
        assert (
            connection.execute(
                text("SELECT id FROM public.workspaces WHERE id = :id"), {"id": bob.tenant_id}
            ).all()
            == []
        )
        assert connection.execute(
            text("SELECT tenant_id FROM public.audit_events")
        ).scalars().all() == [alice.tenant_id]
        # A mismatched principal and tenant is denied independently by RLS.
        connection.execute(
            text("SELECT set_config('keeptabs.user_id', :id, true)"), {"id": str(bob.user_id)}
        )
        assert connection.execute(text("SELECT id FROM public.workspaces")).all() == []


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE public.workspaces SET active = false WHERE id = :id",
        "DELETE FROM public.workspaces WHERE id = :id",
        "INSERT INTO public.workspaces(id, owner_id) VALUES (:id, :owner)",
        "UPDATE public.audit_events SET operation = 'workspace.provisioned'",
        "DELETE FROM public.audit_events",
        "SELECT * FROM auth.sessions",
        "SELECT * FROM auth.users",
        "SELECT * FROM auth.login_transactions",
        "SET ROLE keeptabs_migrator",
    ],
)
def test_runtime_cannot_write_or_read_auth_storage(
    runtime: Engine, accounts: tuple[Account, Account], statement: str
) -> None:
    alice, bob = accounts
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        with pytest.raises(DBAPIError):
            connection.execute(text(statement), {"id": bob.tenant_id, "owner": bob.user_id})


def test_forced_rls_rejects_cross_tenant_writes_even_for_owner(
    operator: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    with operator.begin() as connection:
        bind_context(connection, alice.principal)
        with pytest.raises(DBAPIError):
            connection.execute(
                text("INSERT INTO public.workspaces(id, owner_id) VALUES (:id, :owner)"),
                {"id": uuid4(), "owner": bob.user_id},
            )


def test_session_binds_identity_without_client_context(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, bob = accounts
    with runtime.begin() as connection:
        bind_context(connection, bob.principal)
        principal = authenticate(connection, digest(alice.token))
        assert principal == alice.principal
        assert (
            connection.execute(text("SELECT id FROM public.workspaces")).scalar_one()
            == alice.tenant_id
        )


def test_failed_auth_clears_transaction_identity(
    runtime: Engine, accounts: tuple[Account, Account]
) -> None:
    alice, _ = accounts
    with runtime.begin() as connection:
        bind_context(connection, alice.principal)
        assert authenticate(connection, digest("obviously-fake-session")) is None
        assert connection.execute(text("SELECT id FROM public.workspaces")).all() == []


def test_auth_functions_are_not_public(runtime: Engine) -> None:
    with runtime.connect() as connection:
        count = connection.execute(
            text(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
                "WHERE n.nspname = 'auth' AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'"
            )
        ).scalar_one()
        assert count == 0


def test_runtime_refuses_migration_credentials(operator: Engine) -> None:
    from keeptabs.db.store import validate_runtime_role

    with pytest.raises(RuntimeError, match="restricted non-owner runtime role"):
        validate_runtime_role(operator)
