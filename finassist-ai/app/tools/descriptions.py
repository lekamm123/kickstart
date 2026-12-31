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
        f"The money you have left each month is {money(outputs.get('net_cash_flow'))} "
        f"({outputs.get('status', 'unknown')}). "
        f"In total, {money(outputs.get('total_outflows'))} goes out each month."
    )
    if outputs.get("savings_ratio") is not None:
        text += f" You save {outputs['savings_ratio']}% of your income."
    return text


def describe_projection(scenario: Mapping[str, Any]) -> str:
    text = (
        f"At a {percent(scenario.get('annual_return'))} yearly return, you would have "
        f"{money(scenario.get('projected_balance'))}: {money(scenario.get('total_principal'))} "
        f"that you put in, and {money(scenario.get('modeled_growth'))} from growth."
    )
    if scenario.get("projected_balance_real") is not None:
        text += (
            " After the stated inflation, that would buy what "
            f"{money(scenario['projected_balance_real'])} buys today."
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
    rate = outputs.get("annual_return")
    assumed = f" with a {percent(rate)} yearly return" if rate is not None else ""
    return f"To reach your goal{assumed}, save about {money(required)} per month."


def _share(value: Any) -> str:
    try:
        return f"{Decimal(str(value)).normalize():f}%"
    except InvalidOperation:
        return "an unknown share"


def describe_portfolio(outputs: Mapping[str, Any]) -> str:
    """One short point for each result, with the term explained beside it."""
    mix = sorted(outputs["asset_classes"].items(), key=lambda kv: -Decimal(str(kv[1])))
    parts = ", ".join(f"{_share(v)} {ASSET_CLASS_NAMES.get(k, k)}" for k, v in mix)
    total = outputs.get("total_value")
    text = f"Your {outputs['holding_count']} holding(s) "
    text += f"are worth {money(total)} in total." if total is not None else "were analyzed."
    points = [
        f"**Mix:** {parts}.",
        f"**Largest holding:** {outputs['largest_symbol']}, "
        f"{_share(outputs['largest_weight_percent'])} of the total.",
    ]
    company = outputs.get("largest_company_symbol")
    concentration = {
        "high": f"high. A large part depends on one company, {company}.",
        "moderate": f"moderate. {company} is the largest single company.",
        "low": "low. No single company makes up a large part.",
        "unknown": "unknown, because some holdings are not recognized.",
    }[outputs["concentration"]]
    fall = _share(outputs["effect_of_20_percent_stock_fall"])
    risk = {
        "higher": "higher, because most of it is in stocks, and their prices can move a lot.",
        "moderate": "moderate, with a balance of stocks and other investments.",
        "lower": "lower, because less than 40% is in stocks.",
        "unknown": "unknown, because some holdings are not recognized.",
    }[outputs["risk_level"]]
    points += [
        f"**Concentration** (how much depends on one company): {concentration}",
        f"**Risk level** (how much the value could rise or fall): {risk}",
    ]
    if outputs.get("diversification_score") is not None:
        points.append(
            "**Diversification score** (how widely the money is spread): "
            f"{outputs['diversification_score']} out of 100, which this app calls "
            f"{outputs['diversification']}."
        )
    if outputs.get("expense_ratio_percent") is not None:
        cost = outputs.get("yearly_fund_cost")
        points.append(
            "**Fund fees** (taken out of the funds for you): "
            f"{_share(outputs['expense_ratio_percent'])} of the total each year"
            + (f", or about {money(cost)}." if cost is not None else ".")
        )
    points.append(
        "**Example:** if every stock fell 20% and nothing else changed, the whole portfolio "
        f"would fall about {fall}."
    )
    return f"{text}\n\n" + "\n".join(f"- {point}" for point in points)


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
