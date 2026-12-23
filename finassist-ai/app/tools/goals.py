"""Savings goal tool (P1, spec 8.2).

Solves the same FV equation used by the retirement projection for the required
monthly contribution C, handling the zero-rate case and zero horizon:

    C = (FV - P*(1+i)^n) * i / ((1+i)^n - 1)   when i != 0
    C = (FV - P) / n                           when i == 0 and n > 0
    undefined (error)                          when n == 0 and P < FV
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.errors import CalculationError

CENTS = Decimal("0.01")


class GoalContributionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_balance: Decimal = Field(ge=0)
    current_balance: Decimal = Field(default=Decimal("0"), ge=0)
    months: int = Field(ge=0, le=1200)
    annual_return: Decimal = Field(default=Decimal("0"), ge=-1, le=10)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")

    @model_validator(mode="after")
    def _finite(self) -> GoalContributionInput:
        for name in ("target_balance", "current_balance", "annual_return"):
            if not getattr(self, name).is_finite():
                raise CalculationError(f"{name} must be finite")
        return self


class GoalContributionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_monthly_contribution: Decimal | None
    target_already_reached: bool
    months: int
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


def goal_contribution(data: GoalContributionInput) -> GoalContributionResult:
    """Solve for the monthly contribution needed to reach target_balance."""
    reached = data.current_balance >= data.target_balance
    assumptions = [
        "Contributions made at the end of each month",
        f"Annual return {data.annual_return * 100}% compounded monthly (illustrative)",
    ]

    if reached:
        return GoalContributionResult(
            required_monthly_contribution=Decimal("0.00"),
            target_already_reached=True,
            months=data.months,
            warnings=["Target balance is already reached with the current balance."],
            assumptions=assumptions,
        )

    if data.months == 0:
        return GoalContributionResult(
            required_monthly_contribution=None,
            target_already_reached=False,
            months=0,
            warnings=[
                "Horizon is zero months and the target is not yet reached: "
                "no monthly contribution schedule can reach it."
            ],
            assumptions=assumptions,
        )

    n = data.months
    i = data.annual_return / Decimal("12")
    fv_target = data.target_balance

    if i == 0:
        required = (fv_target - data.current_balance) / Decimal(n)
    else:
        growth = (Decimal("1") + i) ** n
        from_principal = data.current_balance * growth
        needed_from_contribs = fv_target - from_principal
        if needed_from_contribs <= 0:
            # Existing balance alone reaches the target under this return
            required = Decimal("0.00")
        else:
            annuity_factor = (growth - Decimal("1")) / i
            required = needed_from_contribs / annuity_factor

    return GoalContributionResult(
        required_monthly_contribution=required.quantize(CENTS, rounding=ROUND_HALF_UP),
        target_already_reached=False,
        months=n,
        warnings=[],
        assumptions=assumptions,
    )
