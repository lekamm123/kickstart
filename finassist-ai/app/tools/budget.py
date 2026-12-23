"""Budget summary tool (P0, spec 8.2).

Pure function: monthly take-home income vs. expenses. Missing values raise
``MissingInputError`` — they are never assumed to be zero (spec 6).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.errors import CalculationError, MissingInputError

CENTS = Decimal("0.01")


def _money(v: Decimal) -> Decimal:
    """Round to cents for display; never round during computation."""
    return v.quantize(CENTS, rounding=ROUND_HALF_UP)


class BudgetInput(BaseModel):
    """Validated budget inputs. Income/expenses are required; the rest optional."""

    model_config = ConfigDict(extra="forbid")

    monthly_take_home_income: Decimal = Field(ge=0)
    monthly_expenses: Decimal = Field(ge=0)
    # Only supply these if NOT already included in monthly_expenses (spec 8.2).
    monthly_debt_payments: Decimal | None = Field(default=None, ge=0)
    monthly_planned_savings: Decimal | None = Field(default=None, ge=0)
    currency: Literal["USD"] = "USD"

    @model_validator(mode="after")
    def _nonnegative(self) -> BudgetInput:
        for name in (
            "monthly_take_home_income",
            "monthly_expenses",
            "monthly_debt_payments",
            "monthly_planned_savings",
        ):
            v = getattr(self, name)
            if v is not None and not v.is_finite():
                raise CalculationError(f"{name} must be finite")
        return self


class BudgetSummary(BaseModel):
    """Typed output consumed by agents and the API."""

    model_config = ConfigDict(extra="forbid")

    net_cash_flow: Decimal
    status: Literal["surplus", "deficit", "balanced"]
    total_outflows: Decimal
    savings_ratio: Decimal | None  # None when income is zero (undefined)
    discretionary_income: Decimal | None
    warnings: list[str] = Field(default_factory=list)


def budget_summary(data: BudgetInput) -> BudgetSummary:
    """Compute monthly cash flow. Example: 8000 income, 5600 expenses -> 2400."""
    income = data.monthly_take_home_income
    expenses = data.monthly_expenses

    total_outflows = expenses
    if data.monthly_debt_payments is not None:
        total_outflows += data.monthly_debt_payments
        if data.monthly_debt_payments > Decimal("0"):
            pass  # counted once, explicitly
    if data.monthly_planned_savings is not None:
        total_outflows += data.monthly_planned_savings

    net = income - total_outflows
    if net > 0:
        status: Literal["surplus", "deficit", "balanced"] = "surplus"
    elif net < 0:
        status = "deficit"
    else:
        status = "balanced"

    warnings: list[str] = []
    if data.monthly_debt_payments is not None and data.monthly_debt_payments > expenses:
        warnings.append(
            "Reported monthly debt payments exceed total monthly expenses; "
            "verify debt payments are not already included in expenses to avoid double counting."
        )
    if income == 0:
        warnings.append(
            "Monthly take-home income is zero; savings ratio is undefined and the "
            "budget shows a deficit equal to expenses."
        )

    savings_ratio: Decimal | None = None
    if income > 0 and data.monthly_planned_savings is not None:
        savings_ratio = _money(data.monthly_planned_savings / income * Decimal("100"))

    # Discretionary income: what is left after committed outflows (expenses and
    # debt payments) but BEFORE planned savings — i.e. what could be allocated.
    discretionary = income - expenses
    if data.monthly_debt_payments is not None:
        discretionary -= data.monthly_debt_payments

    return BudgetSummary(
        net_cash_flow=_money(net),
        status=status,
        total_outflows=_money(total_outflows),
        savings_ratio=savings_ratio,
        discretionary_income=_money(discretionary),
        warnings=warnings,
    )


def require_budget_inputs(
    *,
    income: Decimal | None,
    expenses: Decimal | None,
) -> tuple[Decimal, Decimal]:
    """Helper used by agents: turn optional profile values into required tool
    inputs, or raise ``MissingInputError`` naming what is missing."""
    missing: list[str] = []
    if income is None:
        missing.append("monthly_take_home_income")
    if expenses is None:
        missing.append("monthly_expenses")
    if missing:
        raise MissingInputError(
            "Budget analysis requires monthly take-home income and monthly expenses.",
            details={"missing_inputs": missing},
        )
    assert income is not None and expenses is not None  # for type checkers
    if income < 0 or expenses < 0:
        raise CalculationError("income and expenses must be non-negative")
    return income, expenses
