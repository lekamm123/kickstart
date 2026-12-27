"""Debt & goals specialist (P1, spec FR-11)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from app.agents.prompts_util import build_evidence_prompt
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult
from app.observability.logging import log_event
from app.tools.debt import DebtPayoffInput, DebtPayoffResult, debt_payoff
from app.tools.goals import GoalContributionInput, GoalContributionResult, goal_contribution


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


def _debt_calc(inputs: DebtPayoffInput, result: DebtPayoffResult) -> CalculationResult:
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="debt_payoff",
        validated_inputs={
            "balance": f"{inputs.balance:.2f}",
            "apr": str(inputs.apr),
            "monthly_payment": f"{inputs.monthly_payment:.2f}",
        },
        outputs={
            "payoff_months": result.payoff_months,
            "total_interest": str(result.total_interest),
            "final_payment": str(result.final_payment) if result.final_payment else None,
        },
        units={"total_interest": "USD", "final_payment": "USD"},
        assumptions=result.assumptions,
    )


def _goal_calc(inputs: GoalContributionInput, result: GoalContributionResult) -> CalculationResult:
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="goal_contribution",
        validated_inputs={
            "target_balance": f"{inputs.target_balance:.2f}",
            "current_balance": f"{inputs.current_balance:.2f}",
            "months": inputs.months,
            "annual_return": str(inputs.annual_return),
        },
        outputs={
            "required_monthly_contribution": (
                str(result.required_monthly_contribution)
                if result.required_monthly_contribution is not None
                else None
            ),
            "target_already_reached": result.target_already_reached,
        },
        units={"required_monthly_contribution": "USD/month"},
        assumptions=result.assumptions,
    )


async def run_debt_goals(
    *,
    question: str,
    parameters: dict[str, Any],
    profile: dict[str, Any],
    llm: LLMProvider,
) -> AgentResult:
    """Compare debt payoff and savings-goal scenarios deterministically."""
    calculations: list[CalculationResult] = []
    evidence: dict[str, Any] = {"tool_runs": []}
    warnings: list[str] = []

    # --- debt payoff leg
    balance = _dec(parameters.get("balance"))
    apr = _dec(parameters.get("apr"))
    payment = _dec(parameters.get("monthly_payment"))
    if balance is not None and apr is not None and payment is not None:
        try:
            debt_input = DebtPayoffInput(balance=balance, apr=apr, monthly_payment=payment)
            debt_result = debt_payoff(debt_input)
            calculations.append(_debt_calc(debt_input, debt_result))
            evidence["tool_runs"].append(
                {
                    "tool": "debt_payoff",
                    "outputs": {
                        "payoff_months": debt_result.payoff_months,
                        "total_interest": str(debt_result.total_interest),
                    },
                    "warnings": debt_result.warnings,
                }
            )
            warnings.extend(debt_result.warnings)
        except Exception as exc:
            log_event("tool_error", tool="debt_payoff", error_class=type(exc).__name__)
            warnings.append("Debt payoff calculation failed with the given inputs.")
    elif parameters.get("target_balance") is None:
        missing = []
        if balance is None:
            missing.append("balance")
        if apr is None:
            missing.append("apr")
        if payment is None:
            missing.append("monthly_payment")
        return AgentResult(agent_name="debt_goals", status="error", missing_inputs=missing)

    # --- savings goal leg
    target = _dec(parameters.get("target_balance"))
    if target is not None:
        current = _dec(parameters.get("current_balance")) or Decimal("0")
        months = _int(parameters.get("months"))
        annual_return = _dec(parameters.get("annual_return")) or Decimal("0")
        if months is None:
            months = 36  # disclosed default horizon
            warnings.append(
                "No horizon stated: used a 36-month savings horizon for the "
                "required-contribution estimate."
            )
        goal_input = GoalContributionInput(
            target_balance=target,
            current_balance=current,
            months=months,
            annual_return=annual_return,
        )
        goal_result = goal_contribution(goal_input)
        calculations.append(_goal_calc(goal_input, goal_result))
        evidence["tool_runs"].append(
            {
                "tool": "goal_contribution",
                "outputs": {
                    "required_monthly_contribution": (
                        str(goal_result.required_monthly_contribution)
                        if goal_result.required_monthly_contribution is not None
                        else None
                    ),
                    "target_already_reached": goal_result.target_already_reached,
                },
                "warnings": goal_result.warnings,
            }
        )
        warnings.extend(goal_result.warnings)

    if not calculations:
        return AgentResult(
            agent_name="debt_goals",
            status="error",
            missing_inputs=["balance or target_balance with supporting amounts"],
        )

    prompt = build_evidence_prompt(role="debt_goals", question=question, evidence=evidence)
    from app.prompts import load_prompt

    response = await llm.complete(role="debt_goals", system=load_prompt("debt_goals"), user=prompt)

    return AgentResult(
        agent_name="debt_goals",
        status="success" if not warnings else "partial",
        findings=[response.text],
        calculations=calculations,
        warnings=warnings,
    )
