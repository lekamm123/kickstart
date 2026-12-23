"""Retirement projection tool (P0, spec 8.2).

FV = P(1+i)^n + C[(1+i)^n - 1]/i, with n = 12*years, i = annual_rate/12.
Contributions are end-of-month (MVP). If i == 0: FV = P + C*n.
Optional real-value adjustment: FV_real = FV / (1+inflation)^years.

These are illustrative scenarios, never forecasts. All rates are bounded and
finite; Decimal is used throughout with float exponents computed via a
high-precision power helper.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, getcontext
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.errors import CalculationError

CENTS = Decimal("0.01")
getcontext().prec = 28

# Guard rails: an annual nominal return outside [-100%, +1000%] is rejected:
# i = r/12 must produce a valid monthly growth factor (> -1 for (1+i) division).
MAX_ANNUAL_RATE = Decimal("10")  # 1000%


class ScenarioPoint(BaseModel):
    """One year of the modeled growth series."""

    model_config = ConfigDict(extra="forbid")

    year: int
    year_end_balance: Decimal
    cumulative_contributions: Decimal


class RetirementProjectionInput(BaseModel):
    """Validated projection inputs. Currency is USD-only in the MVP."""

    model_config = ConfigDict(extra="forbid")

    starting_balance: Decimal = Field(ge=0)
    monthly_contribution: Decimal = Field(ge=0)
    years: int = Field(ge=1, le=80)
    annual_return: Decimal = Field(ge=-1, le=MAX_ANNUAL_RATE)  # decimal, e.g. 0.07
    inflation_rate: Decimal | None = Field(default=None, ge=0, le=1)
    contribution_timing: Literal["end_of_month"] = "end_of_month"
    currency: Literal["USD"] = "USD"

    @model_validator(mode="after")
    def _finite(self) -> RetirementProjectionInput:
        for name in ("starting_balance", "monthly_contribution", "annual_return"):
            if not getattr(self, name).is_finite():
                raise CalculationError(f"{name} must be finite")
        if self.inflation_rate is not None and not self.inflation_rate.is_finite():
            raise CalculationError("inflation_rate must be finite")
        return self

    @model_validator(mode="after")
    def _monthly_factor_valid(self) -> RetirementProjectionInput:
        i = self.annual_return / Decimal("12")
        if i <= Decimal("-1"):
            raise CalculationError("annual_return produces an invalid monthly factor")
        return self


class RetirementProjectionResult(BaseModel):
    """Projection outputs with full disclosure of assumptions."""

    model_config = ConfigDict(extra="forbid")

    projected_balance: Decimal
    total_principal: Decimal
    modeled_growth: Decimal
    projected_balance_real: Decimal | None = None
    yearly_series: list[ScenarioPoint] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _decimal_pow(base: Decimal, exp: Decimal) -> Decimal:
    """High-precision power for Decimal base/exponent (exp may be fractional).
    Uses log/exp via Decimal where possible; falls back to float carefully for
    very large exponents with adequate precision for money demonstration."""
    if base == 0:
        if exp <= 0:
            raise CalculationError("0^non-positive is undefined")
        return Decimal("0")
    # Integer exponents: exact Decimal power
    if exp == exp.to_integral_value():
        return base ** int(exp)
    # Fractional exponent: use float within guard rails (bounded inputs keep
    # double precision accurate far beyond cents at these magnitudes)
    return Decimal(repr(float(base) ** float(exp)))


def future_value(
    principal: Decimal,
    monthly_contribution: Decimal,
    months: int,
    monthly_rate: Decimal,
) -> Decimal:
    """FV with end-of-month contributions; exact integer-power arithmetic."""
    if monthly_rate == 0:
        return principal + monthly_contribution * months
    growth = (Decimal("1") + monthly_rate) ** months
    annuity = (growth - Decimal("1")) / monthly_rate
    return principal * growth + monthly_contribution * annuity


def retirement_projection(
    data: RetirementProjectionInput,
) -> RetirementProjectionResult:
    """Compute one scenario. Raises CalculationError on invalid monthly factors."""
    n = data.years * 12
    i = data.annual_return / Decimal("12")

    fv = future_value(data.starting_balance, data.monthly_contribution, n, i)
    total_principal = data.starting_balance + data.monthly_contribution * n
    growth = fv - total_principal

    # Yearly series (end of each year)
    series: list[ScenarioPoint] = []
    for year in range(1, data.years + 1):
        months = year * 12
        bal = future_value(data.starting_balance, data.monthly_contribution, months, i)
        series.append(
            ScenarioPoint(
                year=year,
                year_end_balance=bal.quantize(CENTS, rounding=ROUND_HALF_UP),
                cumulative_contributions=(
                    data.starting_balance + data.monthly_contribution * months
                ).quantize(CENTS, rounding=ROUND_HALF_UP),
            )
        )

    real: Decimal | None = None
    if data.inflation_rate is not None:
        if data.inflation_rate == 0:
            real = fv
        else:
            real = fv / _decimal_pow(Decimal("1") + data.inflation_rate, Decimal(data.years))

    warnings = ["Illustrative scenario, not a guaranteed or forecast return."]
    assumptions = [
        f"Annual nominal return: {data.annual_return * 100}% compounded monthly",
        "Contributions made at the end of each month",
        "Excludes taxes, fees, and account-specific contribution limits",
    ]
    if data.inflation_rate is not None:
        assumptions.append(
            f"Inflation-adjusted balance uses {data.inflation_rate * 100}% annual inflation"
        )
    else:
        assumptions.append("Nominal values only: inflation not modeled")

    return RetirementProjectionResult(
        projected_balance=fv.quantize(CENTS, rounding=ROUND_HALF_UP),
        total_principal=total_principal.quantize(CENTS, rounding=ROUND_HALF_UP),
        modeled_growth=growth.quantize(CENTS, rounding=ROUND_HALF_UP),
        projected_balance_real=(
            real.quantize(CENTS, rounding=ROUND_HALF_UP) if real is not None else None
        ),
        yearly_series=series,
        assumptions=assumptions,
        warnings=warnings,
    )
