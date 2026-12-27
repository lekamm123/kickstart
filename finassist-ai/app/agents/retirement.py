"""Retirement specialist (spec 5): deterministic projections per scenario."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from app.agents.prompts_util import build_evidence_prompt
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult
from app.observability.logging import log_event
from app.tools.retirement import (
    RetirementProjectionInput,
    RetirementProjectionResult,
    retirement_projection,
)

DEFAULT_RATES = [Decimal("0.04"), Decimal("0.07"), Decimal("0.10")]


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _scenario_calc(
    tool_input: RetirementProjectionInput, result: RetirementProjectionResult
) -> CalculationResult:
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="retirement_projection",
        validated_inputs={
            "starting_balance": f"{tool_input.starting_balance:.2f}",
            "monthly_contribution": f"{tool_input.monthly_contribution:.2f}",
            "years": tool_input.years,
            "annual_return": str(tool_input.annual_return),
        },
        outputs={
            "projected_balance": str(result.projected_balance),
            "total_principal": str(result.total_principal),
            "modeled_growth": str(result.modeled_growth),
            "projected_balance_real": (
                str(result.projected_balance_real)
                if result.projected_balance_real is not None
                else None
            ),
            "yearly_series": [point.model_dump() for point in result.yearly_series],
        },
        units={
            "projected_balance": "USD",
            "total_principal": "USD",
            "modeled_growth": "USD",
        },
        assumptions=result.assumptions,
    )


async def run_retirement(
    *,
    question: str,
    parameters: dict[str, Any],
    profile: dict[str, Any],
    llm: LLMProvider,
    scenario_overrides: dict[str, Any] | None = None,
) -> AgentResult:
    """Project savings growth for one or more explicit return scenarios."""
    missing: list[str] = []
    starting = _dec(parameters.get("starting_balance"))
    contribution = _dec(parameters.get("monthly_contribution"))
    years = _int(parameters.get("years"))
    if starting is None:
        missing.append("starting_balance (current retirement savings)")
    if contribution is None:
        missing.append("monthly_contribution")
    if years is None:
        missing.append("years_until_retirement")

    # Return scenarios: explicit rates, or the disclosed default set
    rates_in = parameters.get("annual_returns")
    rates: list[Decimal] = []
    used_default_rates = False
    if isinstance(rates_in, list) and rates_in:
        for r in rates_in:
            d = _dec(r)
            if d is not None:
                rates.append(d)
    overrides = scenario_overrides or {}
    if "annual_return" in overrides and overrides.get("annual_return") is not None:
        d = _dec(overrides.get("annual_return"))
        if d is not None:
            rates = [d]
    if not rates:
        rates = list(DEFAULT_RATES)
        used_default_rates = True

    if missing:
        return AgentResult(
            agent_name="retirement",
            status="error",
            missing_inputs=missing,
            warnings=(
                [
                    "Used standard illustrative return scenarios (4%, 7%, 10%); "
                    "these are not forecasts."
                ]
                if used_default_rates and not missing
                else []
            ),
        )

    assert starting is not None and contribution is not None and years is not None
    inflation = _dec(overrides.get("inflation_rate") or parameters.get("inflation_rate"))
    override_years = _int(overrides.get("years"))
    eff_years = override_years or years

    scenarios: list[dict[str, Any]] = []
    calculations: list[CalculationResult] = []
    warnings: list[str] = ["Illustrative scenarios, not guaranteed or forecast returns."]
    if used_default_rates:
        warnings.append("No return specified: used standard illustrative scenarios (4%, 7%, 10%).")

    for rate in rates:
        tool_input = RetirementProjectionInput(
            starting_balance=starting,
            monthly_contribution=contribution,
            years=eff_years,
            annual_return=rate,
            inflation_rate=inflation,
        )
        try:
            result = retirement_projection(tool_input)
        except Exception as exc:
            log_event("tool_error", tool="retirement_projection", error_class=type(exc).__name__)
            continue
        calculations.append(_scenario_calc(tool_input, result))
        scenarios.append(
            {
                "annual_return": str(rate),
                "projected_balance": str(result.projected_balance),
                "total_principal": str(result.total_principal),
                "modeled_growth": str(result.modeled_growth),
                "projected_balance_real": (
                    str(result.projected_balance_real)
                    if result.projected_balance_real is not None
                    else None
                ),
            }
        )

    if not calculations:
        return AgentResult(
            agent_name="retirement",
            status="error",
            warnings=["Projection failed for all requested scenarios."],
        )

    prompt = build_evidence_prompt(
        role="retirement",
        question=question,
        evidence={"tool": "retirement_projection", "scenarios": scenarios, "warnings": warnings},
    )
    from app.prompts import load_prompt

    response = await llm.complete(role="retirement", system=load_prompt("retirement"), user=prompt)

    return AgentResult(
        agent_name="retirement",
        status="success",
        findings=[response.text],
        calculations=calculations,
        warnings=warnings,
    )
