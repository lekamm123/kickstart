"""Retirement specialist (spec 5): deterministic projections per scenario."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import uuid4

from app.agents.base import AgentRequest, BaseAgent, amount, whole
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult
from app.observability.logging import log_event
from app.tools.retirement import (
    RetirementProjectionInput,
    RetirementProjectionResult,
    retirement_projection,
)

DEFAULT_RATES = [Decimal("0.04"), Decimal("0.07"), Decimal("0.10")]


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


class RetirementAgent(BaseAgent):
    name = "retirement"

    async def handle(self, request: AgentRequest) -> AgentResult:
        """Project savings growth for one or more explicit return scenarios."""
        parameters = request.parameters
        missing: list[str] = []
        starting = amount(parameters.get("starting_balance"))
        contribution = amount(parameters.get("monthly_contribution"))
        years = whole(parameters.get("years"))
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
                d = amount(r)
                if d is not None:
                    rates.append(d)
        overrides = request.scenario_overrides
        if "annual_return" in overrides and overrides.get("annual_return") is not None:
            d = amount(overrides.get("annual_return"))
            if d is not None:
                rates = [d]
        if not rates:
            rates = list(DEFAULT_RATES)
            used_default_rates = True

        if missing:
            return self.result(
                "error",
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
        inflation = amount(overrides.get("inflation_rate") or parameters.get("inflation_rate"))
        override_years = whole(overrides.get("years"))
        eff_years = override_years or years

        scenarios: list[dict[str, Any]] = []
        calculations: list[CalculationResult] = []
        warnings: list[str] = ["Illustrative scenarios, not guaranteed or forecast returns."]
        if used_default_rates:
            warnings.append(
                "No return specified: used standard illustrative scenarios (4%, 7%, 10%)."
            )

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
                log_event(
                    "tool_error", tool="retirement_projection", error_class=type(exc).__name__
                )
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
            return self.result(
                "error",
                warnings=["Projection failed for all requested scenarios."],
            )

        text = await self.phrase(
            request.question,
            {"tool": "retirement_projection", "scenarios": scenarios, "warnings": warnings},
        )

        return self.result(
            "success",
            findings=[text],
            calculations=calculations,
            warnings=warnings,
        )
