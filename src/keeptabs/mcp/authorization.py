"""Current bearer + database authority, shared by the SDK and business services."""

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from mcp.server.auth.provider import AccessToken
from sqlalchemy import Connection, Engine, text
from starlette.concurrency import run_in_threadpool

from keeptabs.db.store import Principal
from keeptabs.mcp.tokens import Introspector, TokenIdentity
from keeptabs.records.authorization import AccessDenied, Action, Authority


class MCPRateLimited(Exception):
    pass


@dataclass(frozen=True)
class MCPAuthority:
    introspector: Introspector
    token: str = field(repr=False)

    @property
    def channel(self) -> str:
        return "mcp"

    def resolve(
        self,
        connection: Connection,
        identity: TokenIdentity,
        request_id: UUID,
        *,
        proposing: bool = False,
    ) -> tuple[Principal, UUID, bool]:
        row = (
            connection.execute(
                text(
                    "SELECT * FROM auth.resolve_mcp(:issuer,:sub,:client,:issued,:scopes,"
                    ":request,:proposing)"
                ),
                {
                    "issuer": identity.issuer,
                    "sub": identity.subject,
                    "client": identity.client_id,
                    "issued": identity.issued_at,
                    "scopes": sorted(identity.scopes),
                    "request": request_id,
                    "proposing": proposing,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AccessDenied
        return (
            Principal(row["user_id"], row["tenant_id"], ""),
            row["connection_id"],
            row["proposal_allowed"],
        )

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        identity = self.introspector.verify(self.token)
        return self.require_identity(connection, identity, action, request_id)

    def prepare(self) -> Authority:
        return PreparedMCPAuthority(self, self.introspector.verify(self.token))

    def require_identity(
        self, connection: Connection, identity: TokenIdentity, action: Action, request_id: UUID
    ) -> Principal:
        if action not in {Action.READ, Action.PROPOSE}:
            raise AccessDenied
        if "memory:read" not in identity.scopes:
            raise AccessDenied
        if action == Action.PROPOSE:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:identity,551203))"),
                {"identity": repr((identity.issuer, identity.subject, identity.client_id))},
            )
        principal, _, propose = self.resolve(
            connection, identity, request_id, proposing=action == Action.PROPOSE
        )
        if action == Action.PROPOSE and not propose:
            raise AccessDenied
        return principal


@dataclass(frozen=True)
class PreparedMCPAuthority:
    authority: MCPAuthority
    identity: TokenIdentity

    @property
    def channel(self) -> str:
        return "mcp"

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        if touch:
            return self.authority.require_identity(connection, self.identity, action, request_id)
        return self.authority.require(connection, action, request_id)


class BearerVerifier:
    def __init__(self, introspector: Introspector, engine: Engine) -> None:
        self.introspector, self.engine = introspector, engine

    async def verify_token(self, token: str) -> AccessToken | None:
        def verify() -> AccessToken | None:
            try:
                identity = self.introspector.verify(token)
                with self.engine.begin() as connection:
                    authority = MCPAuthority(self.introspector, token)
                    _, cid, propose = authority.resolve(connection, identity, uuid4())
                    allowed = bool(
                        connection.execute(
                            text("SELECT auth.mcp_allow_request(:cid)"), {"cid": cid}
                        ).scalar_one()
                    )
                if not allowed:
                    raise MCPRateLimited
                return AccessToken(
                    token=token,
                    client_id=identity.client_id,
                    subject=identity.subject,
                    scopes=[
                        *(["memory:read"] if "memory:read" in identity.scopes else []),
                        *(["propose:memory"] if propose else []),
                    ],
                    expires_at=identity.expires_at,
                    resource=self.introspector.settings.app_origin + "/mcp",
                    claims={"iss": identity.issuer},
                )
            except AccessDenied:
                return None

        return await run_in_threadpool(verify)
