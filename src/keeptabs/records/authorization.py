"""A server-established authority is resolved inside every business transaction.

Browser sessions and MCP bearer authority implement this credential boundary;
record ownership checks, RLS, validation and mutation rules stay in the service.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import Connection, text

from keeptabs.db.store import Principal, authenticate


class Action(StrEnum):
    READ = "read"
    CREATE = "create"
    EDIT = "edit"
    ARCHIVE = "archive"
    PURGE = "purge"
    PROPOSE = "propose"


class AccessDenied(Exception):
    pass


class Authority(Protocol):
    @property
    def channel(self) -> str: ...

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal: ...


@runtime_checkable
class PreparableAuthority(Protocol):
    def prepare(self) -> Authority: ...


@dataclass(frozen=True)
class BrowserSession:
    session_hash: str

    @property
    def channel(self) -> str:
        return "browser"

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        if action not in frozenset(Action) or action == Action.PROPOSE:
            raise AccessDenied
        principal = authenticate(connection, self.session_hash, touch=touch, request_id=request_id)
        if principal is None:
            raise AccessDenied
        connection.execute(
            text(
                "SELECT set_config('keeptabs.request_id',:request,true), "
                "set_config('keeptabs.channel','browser',true), "
                "set_config('keeptabs.connection_id','',true)"
            ),
            {"request": str(request_id)},
        )
        return principal
