"""Evidence models: calculations, citations, and market observations.

These objects are the only currency agents are allowed to trade in. Synthesis
and compliance consume typed evidence; they never fabricate numbers or
citations (spec Sections 4.3, 6.4, 13).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Citation(BaseModel):
    """A reference to a real retrieved chunk — ids verified against retrieval."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    retrieved_at: str
    effective_date: str | None = None
    chunk_id: str = Field(min_length=1)
    excerpt: str = Field(min_length=1, max_length=600)

    @field_validator("url")
    @classmethod
    def _http_only(cls, v: str) -> str:
        if not (v.startswith("https://") or v.startswith("http://")):
            raise ValueError("citation url must be http(s)")
        return v


class CalculationResult(BaseModel):
    """Output of a deterministic financial tool. Inputs are echoed validated."""

    model_config = ConfigDict(extra="forbid")

    calculation_id: str = Field(min_length=1)
    tool_name: str = Field(min_length=1)
    validated_inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)

    @field_validator("validated_inputs", "outputs")
    @classmethod
    def _finite_values(cls, v: dict[str, Any]) -> dict[str, Any]:
        for key, val in v.items():
            if isinstance(val, Decimal) and not val.is_finite():
                raise ValueError(f"output '{key}' must be finite")
        return v


class MarketObservation(BaseModel):
    """A single observation from an external provider, with full provenance."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1)
    series_or_symbol: str = Field(min_length=1)
    value: Decimal
    unit: str = Field(min_length=1)
    observed_at: str | None = None  # date the data refers to (e.g. release date)
    fetched_at: str
    stale: bool = False
    source_url: str = Field(min_length=1)
    fixture: bool = Field(default=False)  # true => labeled fixture value
    warning: str | None = None  # why sample data replaced a live figure
    previous_close: Decimal | None = None  # quotes only
    volume: int | None = Field(default=None, ge=0)  # quotes only
    notes: list[str] = Field(default_factory=list)

    @field_validator("value")
    @classmethod
    def _finite(cls, v: Decimal) -> Decimal:
        if not v.is_finite():
            raise ValueError("observation value must be finite")
        return v


class PricePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    close: Decimal = Field(gt=0)


class PriceHistory(BaseModel):
    """Daily closing prices of one symbol, oldest first."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    points: list[PricePoint] = Field(min_length=2)
    fetched_at: str
    stale: bool = False
    source_url: str = Field(min_length=1)
    fixture: bool = False
    warning: str | None = None  # why sample or older data is shown
    notes: list[str] = Field(default_factory=list)
