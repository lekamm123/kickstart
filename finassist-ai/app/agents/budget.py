"""Budget specialist (spec 5): cash flow analysis via the deterministic tool."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from app.agents.prompts_util import build_evidence_prompt
from app.errors import CalculationError
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult
from app.observability.logging import log_event
from app.tools.budget import BudgetInput, budget_summary


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


async def run_budget(
    *,
    question: str,
    parameters: dict[str, Any],
    profile: dict[str, Any],
    llm: LLMProvider,
) -> AgentResult:
    """Execute the budget task: tool first, then LLM phrasing of findings."""
    missing: list[str] = []
    income = _dec(parameters.get("monthly_take_home_income"))
    expenses = _dec(parameters.get("monthly_expenses"))
    if income is None:
        missing.append("monthly_take_home_income")
    if expenses is None:
        missing.append("monthly_expenses")

    if missing:
        return AgentResult(
            agent_name="budget",
            status="error",
            findings=[],
            warnings=[],
            missing_inputs=missing,
        )

    assert income is not None and expenses is not None
    debt = _dec(parameters.get("monthly_debt_payments"))
    planned = _dec(parameters.get("monthly_planned_savings"))

    tool_input = BudgetInput(
        monthly_take_home_income=income,
        monthly_expenses=expenses,
        monthly_debt_payments=debt,
        monthly_planned_savings=planned,
    )
    try:
        summary = budget_summary(tool_input)
    except CalculationError as exc:
        log_event("tool_error", tool="budget_summary", error_class=type(exc).__name__)
        return AgentResult(agent_name="budget", status="error", warnings=[exc.message])

    calc = CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="budget_summary",
        validated_inputs={
            "monthly_take_home_income": f"{income:.2f}",
            "monthly_expenses": f"{expenses:.2f}",
            **({"monthly_debt_payments": f"{debt:.2f}"} if debt is not None else {}),
            **({"monthly_planned_savings": f"{planned:.2f}"} if planned is not None else {}),
        },
        outputs={
            "net_cash_flow": str(summary.net_cash_flow),
            "status": summary.status,
            "total_outflows": str(summary.total_outflows),
            **(
                {"savings_ratio": str(summary.savings_ratio)}
                if summary.savings_ratio is not None
                else {}
            ),
            "discretionary_income": str(summary.discretionary_income),
        },
        units={
            "net_cash_flow": "USD/month",
            "total_outflows": "USD/month",
            "discretionary_income": "USD/month",
        },
        assumptions=[
            "Monthly figures; take-home income (after taxes/deductions)",
            "Values as provided by the user",
        ],
    )

    # LLM phrases findings from the tool result (fixture: deterministic text)
    prompt = build_evidence_prompt(
        role="budget",
        question=question,
        evidence={
            "tool": "budget_summary",
            "outputs": calc.outputs,
            "warnings": summary.warnings,
        },
    )
    from app.prompts import load_prompt

    response = await llm.complete(role="budget", system=load_prompt("budget"), user=prompt)

    return AgentResult(
        agent_name="budget",
        status="success",
        findings=[response.text],
        calculations=[calc],
        warnings=summary.warnings,
    )
