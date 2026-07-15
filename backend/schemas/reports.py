from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ReportSort(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = "date"
    direction: Literal["asc", "desc"] = "asc"


class TaxYearDateScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["tax_year"]
    year: int


class CustomDateScope(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    mode: Literal["custom"]
    from_date: date = Field(alias="from")
    to: date


class ReportGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_type: str
    title: str | None = None
    subtitle: str | None = None
    notes: str | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    date_scope: TaxYearDateScope | CustomDateScope = Field(discriminator="mode")
    sort: ReportSort = Field(default_factory=ReportSort)
