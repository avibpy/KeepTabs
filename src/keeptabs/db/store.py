"""The runtime role can access auth data only through narrow database functions."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, create_engine, text

from keeptabs.config import Settings


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    tenant_id: UUID
    csrf_token: str


def create_db(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url.get_secret_value(),
        isolation_level="READ COMMITTED",
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        hide_parameters=True,
        echo=False,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=10000 "
            "-c lock_timeout=3000 -c idle_in_transaction_session_timeout=10000 -c timezone=UTC",
        },
    )


def bind_context(connection: Connection, principal: Principal) -> None:
    connection.execute(
        text(
            "SELECT set_config('keeptabs.tenant_id', :tenant, true), "
            "set_config('keeptabs.user_id', :user, true), "
            "set_config('keeptabs.channel','browser',true), "
            "set_config('keeptabs.connection_id','',true)"
        ),
        {"tenant": str(principal.tenant_id), "user": str(principal.user_id)},
    )


def authenticate(
    connection: Connection, digest: str, *, touch: bool = False, request_id: UUID | None = None
) -> Principal | None:
    row = (
        connection.execute(
            text("SELECT * FROM auth.resolve_session(:digest, :touch, :request)"),
            {"digest": digest, "touch": touch, "request": request_id or uuid4()},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    return Principal(UUID(str(row["user_id"])), UUID(str(row["tenant_id"])), str(row["csrf_token"]))


def workspace(connection: Connection, principal: Principal) -> UUID | None:
    bind_context(connection, principal)
    value = connection.execute(
        text("SELECT id FROM public.workspaces WHERE id = :tenant AND owner_id = :user AND active"),
        {"tenant": principal.tenant_id, "user": principal.user_id},
    ).scalar_one_or_none()
    return None if value is None else UUID(str(value))


def validate_runtime_role(engine: Engine) -> None:
    with engine.connect() as connection:
        role = connection.execute(
            text(
                "SELECT current_user = 'keeptabs_runtime' AND NOT rolsuper AND NOT rolbypassrls "
                "AND NOT rolcreaterole AND NOT rolcreatedb FROM pg_roles "
                "WHERE rolname = current_user"
            )
        ).scalar_one()
        tables = (
            connection.execute(
                text(
                    "SELECT pg_get_userbyid(relowner) <> current_user AND relrowsecurity "
                    "AND relforcerowsecurity FROM pg_class WHERE oid IN "
                    "('public.workspaces'::regclass,'public.audit_events'::regclass,"
                    "'public.records'::regclass,'public.record_versions'::regclass,"
                    "'public.record_proposals'::regclass)"
                )
            )
            .scalars()
            .all()
        )
        if not role or len(tables) != 5 or not all(tables):
            raise RuntimeError("Application requires the restricted non-owner runtime role and RLS")
