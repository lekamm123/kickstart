"""Fixed sentences for calculator results.

Used by the offline LLM double, and by the compliance repair when a model's own
wording contains a figure the calculators did not produce.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

from app.models.evidence import CalculationResult, MarketObservation, PriceHistory
from app.tools.portfolio import ASSET_CLASS_NAMES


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


def _share(value: Any) -> str:
    try:
        return f"{Decimal(str(value)).normalize():f}%"
    except InvalidOperation:
        return "an unknown share"


def describe_portfolio(outputs: Mapping[str, Any]) -> str:
    mix = sorted(outputs["asset_classes"].items(), key=lambda kv: -Decimal(str(kv[1])))
    parts = ", ".join(f"{_share(v)} {ASSET_CLASS_NAMES.get(k, k)}" for k, v in mix)
    total = outputs.get("total_value")
    text = f"Your {outputs['holding_count']} holding(s) "
    text += f"are worth {money(total)} in total. " if total is not None else "were analyzed. "
    text += (
        f"The mix is {parts}. The largest position is {outputs['largest_symbol']} at "
        f"{_share(outputs['largest_weight_percent'])}. "
    )
    company = outputs.get("largest_company_symbol")
    concentration = {
        "high": f"Concentration is high: a large part depends on one company, {company}.",
        "moderate": f"Concentration is moderate: {company} is the largest single company.",
        "low": "Concentration in any single company is low.",
        "unknown": "Concentration is unknown, because some holdings are not recognized.",
    }[outputs["concentration"]]
    fall = _share(outputs["effect_of_20_percent_stock_fall"])
    risk = {
        "higher": "The risk level is higher, because most of it is in stocks.",
        "moderate": "The risk level is moderate, with a balance of stocks and other assets.",
        "lower": "The risk level is lower, because less than 40% is in stocks.",
        "unknown": "The risk level is unknown, because some holdings are not recognized.",
    }[outputs["risk_level"]]
    text += f"{concentration} {risk}"
    if outputs.get("diversification_score") is not None:
        text += (
            f" The diversification score is {outputs['diversification_score']} out of 100, which "
            f"this app calls {outputs['diversification']}."
        )
    if outputs.get("expense_ratio_percent") is not None:
        text += f" Fund fees take {_share(outputs['expense_ratio_percent'])} of it a year"
        cost = outputs.get("yearly_fund_cost")
        text += f", or about {money(cost)}." if cost is not None else "."
    return (
        f"{text} As an illustration, if every stock fell 20% and nothing else changed, the whole "
        f"portfolio would fall about {fall}."
    )


def describe_quote(quote: MarketObservation, change: CalculationResult | None) -> str:
    kind = "SAMPLE quote, not real" if quote.fixture else "quote, may be delayed"
    text = (
        f"{quote.series_or_symbol} was at {money(quote.value)} per share as of "
        f"{quote.observed_at or 'an unknown date'} ({quote.provider}, {kind})."
    )
    if change:
        text += " " + describe_quote_change({**change.validated_inputs, **change.outputs})
    if quote.volume is not None:
        text += f" {quote.volume:,} shares were traded that day."
    return text


def describe_quote_change(figures: Mapping[str, Any]) -> str:
    change = Decimal(str(figures["change"]))
    if change == 0:
        move = "unchanged from"
    else:
        size = f"{money(abs(change))} ({_share(abs(Decimal(str(figures['change_percent']))))})"
        move = f"{'up' if change > 0 else 'down'} {size} from"
    return (
        f"{figures['symbol']} is {move} its previous close of {money(figures['previous_close'])}."
    )


def describe_price_trend(history: PriceHistory, trend: CalculationResult) -> str:
    kind = "invented SAMPLE prices" if history.fixture else "closing prices"
    span, figures = trend.validated_inputs, trend.outputs
    change = Decimal(figures["change_percent"])
    move = f"{'rose' if change > 0 else 'fell'} {_share(abs(change))}" if change else "did not move"
    return (
        f"{history.symbol} {move} between {span['first_day']} and {span['last_day']}, from "
        f"{money(figures['first_close'])} to {money(figures['last_close'])} ({kind}). It closed "
        f"between {money(figures['lowest_close'])} and {money(figures['highest_close'])}."
    )


_DESCRIBE = {
    "portfolio_analysis": describe_portfolio,
    "quote_change": describe_quote_change,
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
