"""Fixed sentences for calculator results.

Used by the offline LLM double, and by the compliance repair when a model's own
wording contains a figure the calculators did not produce.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any


def money(value: Any) -> str:
    """Format a tool value as dollars: -400 becomes -$400.00."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return "an unavailable amount"
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


def percent(rate: Any) -> str:
    """Format a decimal rate as a percentage: 0.07 becomes 7%."""
    try:
        return f"{(Decimal(str(rate)) * 100).normalize():f}%"
    except InvalidOperation:
        return "an unspecified rate"


def describe_budget(outputs: Mapping[str, Any]) -> str:
    text = (
        f"Based on your figures, your monthly net cash flow is "
        f"{money(outputs.get('net_cash_flow'))} ({outputs.get('status', 'unknown')}). "
        f"Total monthly outflows are {money(outputs.get('total_outflows'))}."
    )
    if outputs.get("savings_ratio") is not None:
        text += f" Your savings ratio is {outputs['savings_ratio']}%."
    return text


def describe_projection(scenario: Mapping[str, Any]) -> str:
    text = (
        f"At a {percent(scenario.get('annual_return'))} nominal annual return, the "
        f"projected balance is {money(scenario.get('projected_balance'))} "
        f"(total principal {money(scenario.get('total_principal'))}, modeled growth "
        f"{money(scenario.get('modeled_growth'))})."
    )
    if scenario.get("projected_balance_real") is not None:
        text += (
            " After the stated inflation, that is worth "
            f"{money(scenario['projected_balance_real'])} in today's dollars."
        )
    return text


def describe_debt_payoff(outputs: Mapping[str, Any]) -> str:
    months = outputs.get("payoff_months")
    if months is None:
        return "This payment does not pay off the debt; see the warnings for details."
    return (
        f"With the given payment, the debt is paid off in {months} months, with total "
        f"interest of {money(outputs.get('total_interest'))}."
    )


def describe_goal(outputs: Mapping[str, Any]) -> str:
    if outputs.get("target_already_reached"):
        return "Your current balance already meets the savings target."
    required = outputs.get("required_monthly_contribution")
    if required is None:
        return "No monthly contribution can reach the target with this horizon."
    return f"Reaching the savings target requires about {money(required)} per month."


_DESCRIBE = {
    "budget_summary": describe_budget,
    "retirement_projection": describe_projection,
    "debt_payoff": describe_debt_payoff,
    "goal_contribution": describe_goal,
}


def describe_calculation(
    tool_name: str, inputs: Mapping[str, Any], outputs: Mapping[str, Any]
) -> str | None:
    """One calculation in words, or None for a tool without a description."""
    describe = _DESCRIBE.get(tool_name)
    return describe({**inputs, **outputs}) if describe else None
