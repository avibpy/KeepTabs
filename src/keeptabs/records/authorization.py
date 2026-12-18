"""A server-established authority is resolved inside every business transaction.

A future authenticated gateway can implement this same credential boundary;
record ownership checks, RLS, validation and mutation rules stay in the service.
No MCP authority or transport exists in this slice.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from sqlalchemy import Connection, text

from keeptabs.db.store import Principal, authenticate


class Action(StrEnum):
    READ = "read"
    CREATE = "create"
    EDIT = "edit"
    ARCHIVE = "archive"
    PURGE = "purge"


class AccessDenied(Exception):
    pass


class Authority(Protocol):
    @property
    def channel(self) -> str: ...

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal: ...


@dataclass(frozen=True)
class BrowserSession:
    session_hash: str

    @property
    def channel(self) -> str:
        return "browser"

    def require(
        self, connection: Connection, action: Action, request_id: UUID, *, touch: bool = False
    ) -> Principal:
        if action not in frozenset(Action):
            raise AccessDenied
        principal = authenticate(connection, self.session_hash, touch=touch, request_id=request_id)
        if principal is None:
            raise AccessDenied
        connection.execute(
            text("SELECT set_config('keeptabs.request_id',:request,true)"),
            {"request": str(request_id)},
        )
        return principal
