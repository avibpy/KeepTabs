"""Static strict tool schemas; no identity, policy, URL or execution arguments."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from keeptabs.records.models import Content, ExpectedVersion
from keeptabs.records.organization import Filters


class ListRecords(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    filters: Filters = Field(default_factory=Filters)
    limit: StrictInt = Field(default=5, ge=1, le=10)
    cursor: str | None = Field(default=None, min_length=20, max_length=128)


class SearchRecords(ListRecords):
    query: str = Field(min_length=1, max_length=200)


class GetRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    record_id: UUID
    expected_version: StrictInt | None = Field(default=None, ge=1, le=2147483647)
    description_offset: StrictInt = Field(default=0, ge=0, le=10000)


class GetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    filters: Filters = Field(default_factory=Filters)


class ProposeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)

    def content(self) -> Content:
        return Content(title=self.title, description=self.description)


class ProposeUpdate(ProposeRecord, ExpectedVersion):
    record_id: UUID
    description: str = Field(max_length=10000)
