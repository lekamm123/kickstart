"""Pydantic data contracts (spec Section 6).

Public input models use ``extra="forbid"`` so unsupported fields are rejected.
Money is ``Decimal``; missing financial values are ``None`` — never assumed
zero. Currency is USD-only in the MVP.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RiskTolerance = Literal["low", "medium", "high"]


class _Money(BaseModel):
    """Shared validation for any money-holding model."""

    @field_validator("*", mode="after")
    @classmethod
    def _require_finite(cls, v: object) -> object:
        if isinstance(v, Decimal) and not v.is_finite():
            raise ValueError("value must be finite")
        return v


class UserProfile(_Money):
    """Synthetic user profile. Never contains SSNs, bank logins or addresses."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=18, le=100)
    monthly_take_home_income: Decimal | None = Field(default=None, ge=0)
    monthly_expenses: Decimal | None = Field(default=None, ge=0)
    current_savings: Decimal | None = Field(default=None, ge=0)
    monthly_savings_contribution: Decimal | None = Field(default=None, ge=0)
    total_debt: Decimal | None = Field(default=None, ge=0)
    retirement_age: int | None = Field(default=None, ge=18, le=100)
    risk_tolerance: RiskTolerance | None = None
    financial_goals: list[str] = Field(default_factory=list, max_length=10)
    currency: Literal["USD"] = "USD"

    @field_validator("display_name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("display_name must not be blank")
        return v

    @field_validator("financial_goals")
    @classmethod
    def _validate_goals(cls, goals: list[str]) -> list[str]:
        cleaned: list[str] = []
        for g in goals:
            g = g.strip()
            if not g:
                raise ValueError("financial_goals must not contain blank entries")
            if len(g) > 80:
                raise ValueError("each financial goal must be at most 80 characters")
            cleaned.append(g)
        return cleaned

    @model_validator(mode="after")
    def validate_retirement_age(self) -> UserProfile:
        if self.age is not None and self.retirement_age is not None:
            if self.retirement_age <= self.age:
                raise ValueError("Retirement age must be greater than current age")
        return self


class ProfileRecord(UserProfile):
    """A stored profile: server-generated id + UTC timestamps, immutable audit fields."""

    model_config = ConfigDict(extra="forbid")

    profile_id: str = Field(min_length=1)
    created_at: str  # ISO-8601 UTC
    updated_at: str


class ProfileUpdate(BaseModel):
    """PATCH payload: only supplied fields are replaced, then the merged
    profile is fully revalidated (including cross-field rules)."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=18, le=100)
    monthly_take_home_income: Decimal | None = Field(default=None, ge=0)
    monthly_expenses: Decimal | None = Field(default=None, ge=0)
    current_savings: Decimal | None = Field(default=None, ge=0)
    monthly_savings_contribution: Decimal | None = Field(default=None, ge=0)
    total_debt: Decimal | None = Field(default=None, ge=0)
    retirement_age: int | None = Field(default=None, ge=18, le=100)
    risk_tolerance: RiskTolerance | None = None
    financial_goals: list[str] | None = Field(default=None, max_length=10)
    currency: Literal["USD"] = "USD"
