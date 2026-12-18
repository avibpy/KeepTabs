"""Transport-independent classification, filters and explicit transition rules."""

import re
import unicodedata
from datetime import UTC, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from keeptabs.records.text import SECRET

type RecordType = Literal["task", "commitment", "decision", "question", "blocker", "note"]
type Status = Literal["open", "in_progress", "waiting", "done", "cancelled"]
type Priority = Literal["urgent", "high", "normal", "low"]

TRANSITIONS: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress", "waiting", "done", "cancelled"}),
    "in_progress": frozenset({"open", "waiting", "done", "cancelled"}),
    "waiting": frozenset({"open", "in_progress", "done", "cancelled"}),
    "done": frozenset({"open"}),
    "cancelled": frozenset({"open"}),
}
ACTIVE = ("open", "in_progress", "waiting")
OFFSET_DATETIME = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})"
)


def deadline(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str) and OFFSET_DATETIME.fullmatch(value):
        if value.endswith("-00:00") or (value[-6] in "+-" and int(value[-2:]) > 59):
            raise ValueError("Unknown or invalid timezone offset")
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Deadline requires an explicit UTC offset")
    try:
        return value.astimezone(UTC)
    except OverflowError:
        raise ValueError("Invalid deadline") from None


def tag(value: str) -> str:
    value = unicodedata.normalize("NFC", value.strip())
    if SECRET.search(value):
        raise ValueError("Tag rejected")
    value = value.casefold()
    if (
        not 1 <= len(value) <= 32
        or len(value.encode()) > 96
        or any(unicodedata.category(c) == "Cc" for c in value)
        or "," in value
    ):
        raise ValueError("Invalid tag")
    return value


class Organization(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    record_type: RecordType = "note"
    status: Status = "open"
    priority: Priority = "normal"
    tags: list[str] = Field(default_factory=list, max_length=10)
    deadline_at: datetime | None = None

    @field_validator("deadline_at", mode="before")
    @classmethod
    def aware_deadline(cls, value: object) -> datetime | None:
        return deadline(value)

    @field_validator("tags")
    @classmethod
    def canonical_tags(cls, values: list[str]) -> list[str]:
        return sorted({tag(value) for value in values})


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    record_type: RecordType | None = None
    status: Status | None = None
    priority: Priority | None = None
    tag: str | None = None
    q: str | None = Field(default=None, max_length=200)
    deadline: Literal["any", "overdue", "set", "none"] = "any"
    deadline_after: datetime | None = None
    deadline_before: datetime | None = None

    @field_validator("deadline_after", "deadline_before", mode="before")
    @classmethod
    def aware_boundary(cls, value: object) -> datetime | None:
        return deadline(value)

    @field_validator("tag")
    @classmethod
    def canonical_tag(cls, value: str | None) -> str | None:
        return None if value is None else tag(value)

    @field_validator("q")
    @classmethod
    def literal_query(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value or any(unicodedata.category(c) == "Cc" for c in value):
                raise ValueError("Invalid query")
        return value

    @model_validator(mode="after")
    def ordered_range(self) -> Self:
        if (
            self.deadline_after is not None
            and self.deadline_before is not None
            and self.deadline_after >= self.deadline_before
        ):
            raise ValueError("Invalid deadline interval")
        return self


class Counts(BaseModel):
    outstanding: int
    urgent: int
    overdue: int
    waiting: int
    as_of: datetime


ORGANIZATION_FIELDS = frozenset(Organization.model_fields)
