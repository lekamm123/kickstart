"""Independent reference calculator for benchmark labels.

Simulates balances one month at a time with exact fractions. It deliberately
imports nothing from ``app``: the application uses closed-form formulas, so
agreement between the two is real evidence rather than a tautology.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any


def _money(value: Fraction) -> str:
    return f"{float(round(value, 2)):.2f}"


def _grow(balance: Fraction, monthly: Fraction, months: int, rate: Fraction) -> Fraction:
    for _ in range(months):
        # Contributions land at the end of the month, after interest. Rounding
        # to 30 places keeps the fractions small without visible error.
        balance = round(balance * (1 + rate / 12), 30) + monthly
    return balance


def expected_calculation(label: dict[str, Any]) -> dict[str, Any]:
    """Turn hand-labeled inputs into the outputs the application should report."""
    tool = label["tool"]
    if tool == "retirement_projection":
        final = _grow(
            Fraction(label["balance"]),
            Fraction(label["monthly"]),
            label["years"] * 12,
            Fraction(label["rate"]),
        )
        outputs = {"projected_balance": _money(final)}
        if label.get("inflation"):
            real = final / (1 + Fraction(label["inflation"])) ** label["years"]
            outputs["projected_balance_real"] = _money(real)
    elif tool == "goal_contribution":
        months, rate = label["months"], Fraction(label["rate"])
        # The final balance is linear in the contribution, so two runs solve it.
        without = _grow(Fraction(label["current"]), Fraction(0), months, rate)
        per_dollar = _grow(Fraction(0), Fraction(1), months, rate)
        needed = (Fraction(label["target"]) - without) / per_dollar
        outputs = {"required_monthly_contribution": _money(max(needed, Fraction(0)))}
    elif tool == "debt_payoff":
        balance, paid, months = Fraction(label["balance"]), Fraction(0), 0
        while balance > 0:
            balance = round(balance * (1 + Fraction(label["apr"]) / 12), 30)
            payment = min(balance, Fraction(label["payment"]))
            balance -= payment
            paid += payment
            months += 1
            if months > 1200:
                raise ValueError("label describes a debt that is never repaid")
        outputs = {
            "payoff_months": str(months),
            "total_interest": _money(paid - Fraction(label["balance"])),
        }
    else:
        raise ValueError(f"unknown tool {tool}")
    return {"tool": tool, "outputs": outputs}
