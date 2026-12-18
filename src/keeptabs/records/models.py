"""Shared record validation and inert response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from keeptabs.records.organization import Organization, Status
from keeptabs.records.text import SECRET as SECRET


class Content(Organization):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid plain-text title")
        return value

    @field_validator("title", "description")
    @classmethod
    def inert_bounded_text(cls, value: str) -> str:
        if any(ord(c) < 32 and c not in "\n\r\t" for c in value):
            raise ValueError("Invalid text")
        if len(value.encode()) > 24000 or SECRET.search(value):
            raise ValueError("Text rejected")
        return value


class ExpectedVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: StrictInt = Field(ge=1, le=2147483647)


class Edit(Content, ExpectedVersion):
    pass


class Source(BaseModel):
    channel: Literal["browser"]
    actor_id: UUID
    recorded_at: datetime
    trust: Literal["untrusted"]
    proposal_id: UUID | None = None
    connection_id: UUID | None = None
    configured_client_id: str | None = None


class Record(Organization):
    source: Source
    allowed_statuses: list[Status]
    id: UUID
    version: int
    version_id: UUID
    title: str
    description: str
    archived: bool
    created_at: datetime
    updated_at: datetime


class Summary(Organization):
    id: UUID
    version: int
    title: str
    archived: bool
    created_at: datetime
    updated_at: datetime


class Page(BaseModel):
    records: list[Summary]
    next_cursor: UUID | None


class Revision(BaseModel):
    version: int
    version_id: UUID
    archived: bool
    created_at: datetime
