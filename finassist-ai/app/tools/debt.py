"""Debt payoff simulation (P1, spec 8.2).

Month-by-month simulation with Decimal. Detects payments that cannot cover
interest and refuses to report an impossible payoff date (spec 8.2). Bounded
horizon (max 1200 months = 100 years) prevents unbounded loops.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.errors import CalculationError

CENTS = Decimal("0.01")
MAX_HORIZON_MONTHS = 1200


class DebtPayoffInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    balance: Decimal = Field(ge=0)
    apr: Decimal = Field(ge=0, le=5)  # 0%..500% — covers credit cards, not absurd values
    monthly_payment: Decimal = Field(ge=0)
    currency: Literal["USD"] = "USD"

    @model_validator(mode="after")
    def _finite(self) -> DebtPayoffInput:
        for name in ("balance", "apr", "monthly_payment"):
            if not getattr(self, name).is_finite():
                raise CalculationError(f"{name} must be finite")
        return self


class PaymentMonth(BaseModel):
    """One row of the amortization schedule."""

    model_config = ConfigDict(extra="forbid")

    month: int
    payment: Decimal
    interest: Decimal
    principal: Decimal
    remaining_balance: Decimal


class DebtPayoffResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payoff_months: int | None  # None => never pays off with this payment
    total_interest: Decimal
    final_payment: Decimal | None = None
    schedule: list[PaymentMonth] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


def debt_payoff(data: DebtPayoffInput) -> DebtPayoffResult:
    """Simulate monthly payoff. Purely deterministic Decimal arithmetic."""
    if data.balance == 0:
        return DebtPayoffResult(
            payoff_months=0,
            total_interest=Decimal("0.00"),
            final_payment=Decimal("0.00"),
            schedule=[],
            warnings=["Balance is already zero; nothing to pay off."],
            assumptions=["APR fixed; no late fees or additional charges modeled"],
        )

    monthly_rate = data.apr / Decimal("12")
    balance = data.balance
    payment = data.monthly_payment
    first_interest = balance * monthly_rate

    if payment <= first_interest:
        # Payment cannot cover interest -> balance never shrinks (or grows).
        return DebtPayoffResult(
            payoff_months=None,
            total_interest=Decimal("0.00"),
            schedule=[],
            warnings=[
                "The monthly payment does not cover the first month's interest "
                f"({first_interest.quantize(CENTS, rounding=ROUND_HALF_UP)} USD). "
                "The balance would never be paid off; increase the payment."
            ],
            assumptions=["APR fixed; no late fees or additional charges modeled"],
        )

    schedule: list[PaymentMonth] = []
    total_interest = Decimal("0")
    month = 0
    final_payment: Decimal | None = None

    while balance > 0 and month < MAX_HORIZON_MONTHS:
        month += 1
        interest = (balance * monthly_rate).quantize(CENTS, rounding=ROUND_HALF_UP)
        applied = min(payment, balance + interest)
        principal = applied - interest
        if principal < 0:  # rounding edge: interest exceeds applied
            break
        balance = (balance - principal).quantize(CENTS, rounding=ROUND_HALF_UP)
        if balance < 0:
            balance = Decimal("0.00")
        total_interest += interest
        final_payment = applied.quantize(CENTS, rounding=ROUND_HALF_UP)
        schedule.append(
            PaymentMonth(
                month=month,
                payment=applied.quantize(CENTS, rounding=ROUND_HALF_UP),
                interest=interest,
                principal=principal.quantize(CENTS, rounding=ROUND_HALF_UP),
                remaining_balance=balance,
            )
        )

    payoff: int | None = None
    warnings: list[str] = []
    if balance == 0:
        payoff = month
    else:
        warnings.append(
            f"Balance not paid off within {MAX_HORIZON_MONTHS} months; "
            "increase the payment for a complete schedule."
        )

    return DebtPayoffResult(
        payoff_months=payoff,
        total_interest=total_interest.quantize(CENTS, rounding=ROUND_HALF_UP),
        final_payment=final_payment,
        schedule=schedule,
        warnings=warnings,
        assumptions=[
            "Interest accrues monthly on the remaining balance at APR/12",
            "Payments are fixed and made on time; no fees or new charges",
        ],
    )
