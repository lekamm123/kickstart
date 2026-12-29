"""Budget specialist (spec 5): cash flow analysis via the deterministic tool."""

from __future__ import annotations

from uuid import uuid4

from app.agents.base import AgentRequest, BaseAgent, amount
from app.errors import CalculationError
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult
from app.observability.logging import log_event
from app.tools.budget import BudgetInput, budget_summary


class BudgetAgent(BaseAgent):
    name = "budget"

    async def handle(self, request: AgentRequest) -> AgentResult:
        """Execute the budget task: tool first, then LLM phrasing of findings."""
        parameters = request.parameters
        missing: list[str] = []
        income = amount(parameters.get("monthly_take_home_income"))
        expenses = amount(parameters.get("monthly_expenses"))
        if income is None:
            missing.append("monthly_take_home_income")
        if expenses is None:
            missing.append("monthly_expenses")

        if missing:
            return self.result(
                "error",
                findings=[],
                warnings=[],
                missing_inputs=missing,
            )

        assert income is not None and expenses is not None
        debt = amount(parameters.get("monthly_debt_payments"))
        planned = amount(parameters.get("monthly_planned_savings"))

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
            return self.result("error", warnings=[exc.message])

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
        text = await self.phrase(
            request.question,
            {
                "tool": "budget_summary",
                "outputs": calc.outputs,
                "warnings": summary.warnings,
            },
        )

        return self.result(
            "success",
            findings=[text],
            calculations=[calc],
            warnings=summary.warnings,
        )
