"""Standalone calculator endpoints (spec 10) + transaction analysis (FR-12).

These bypass the graph entirely: validated input -> deterministic tool ->
typed output. Clarification questions never occur here; missing values are
422s with the missing-input error code (spec 10).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings
from app.models.evidence import CalculationResult
from app.tools.budget import BudgetInput, budget_summary
from app.tools.debt import DebtPayoffInput, debt_payoff
from app.tools.goals import GoalContributionInput, goal_contribution
from app.tools.retirement import (
    RetirementProjectionInput,
    retirement_projection,
)
from app.tools.transactions import (
    TransactionAnalysis,
    analyze_transactions,
    parse_transactions_csv,
)

# Sync endpoints (plain def): FastAPI executes them in its worker threadpool,
# keeping blocking tool work off the event loop (spec 10).

router = APIRouter(prefix="/calculations", tags=["calculations"])


class BudgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monthly_take_home_income: Decimal = Field(ge=0)
    monthly_expenses: Decimal = Field(ge=0)
    monthly_debt_payments: Decimal | None = Field(default=None, ge=0)
    monthly_planned_savings: Decimal | None = Field(default=None, ge=0)
    currency: Literal["USD"] = "USD"


@router.post("/budget", response_model=CalculationResult)
def calculate_budget(req: BudgetRequest) -> CalculationResult:
    summary = budget_summary(
        BudgetInput(
            monthly_take_home_income=req.monthly_take_home_income,
            monthly_expenses=req.monthly_expenses,
            monthly_debt_payments=req.monthly_debt_payments,
            monthly_planned_savings=req.monthly_planned_savings,
        )
    )
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="budget_summary",
        validated_inputs=req.model_dump(),
        outputs=summary.model_dump(),
        units={
            "net_cash_flow": "USD/month",
            "total_outflows": "USD/month",
            "discretionary_income": "USD/month",
        },
        assumptions=["Monthly figures; take-home income after taxes/deductions"],
    )


class RetirementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starting_balance: Decimal = Field(ge=0)
    monthly_contribution: Decimal = Field(ge=0)
    years: int = Field(ge=1, le=80)
    annual_return: Decimal = Field(ge=-1, le=10)
    inflation_rate: Decimal | None = Field(default=None, ge=0, le=1)
    currency: Literal["USD"] = "USD"


@router.post("/retirement", response_model=CalculationResult)
def calculate_retirement(req: RetirementRequest) -> CalculationResult:
    result = retirement_projection(
        RetirementProjectionInput(
            starting_balance=req.starting_balance,
            monthly_contribution=req.monthly_contribution,
            years=req.years,
            annual_return=req.annual_return,
            inflation_rate=req.inflation_rate,
        )
    )
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="retirement_projection",
        validated_inputs=req.model_dump(),
        outputs={
            "projected_balance": str(result.projected_balance),
            "total_principal": str(result.total_principal),
            "modeled_growth": str(result.modeled_growth),
            "projected_balance_real": (
                str(result.projected_balance_real)
                if result.projected_balance_real is not None
                else None
            ),
            "yearly_series": [p.model_dump() for p in result.yearly_series],
        },
        units={
            "projected_balance": "USD",
            "total_principal": "USD",
            "modeled_growth": "USD",
        },
        assumptions=result.assumptions,
    )


class DebtPayoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    balance: Decimal = Field(ge=0)
    apr: Decimal = Field(ge=0, le=5)
    monthly_payment: Decimal = Field(ge=0)
    currency: Literal["USD"] = "USD"


@router.post("/debt-payoff", response_model=CalculationResult)
def calculate_debt_payoff(req: DebtPayoffRequest) -> CalculationResult:
    result = debt_payoff(
        DebtPayoffInput(balance=req.balance, apr=req.apr, monthly_payment=req.monthly_payment)
    )
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="debt_payoff",
        validated_inputs=req.model_dump(),
        outputs={
            "payoff_months": result.payoff_months,
            "total_interest": str(result.total_interest),
            "final_payment": (
                str(result.final_payment) if result.final_payment is not None else None
            ),
            "schedule_rows": len(result.schedule),
        },
        units={"total_interest": "USD", "final_payment": "USD"},
        assumptions=result.assumptions,
    )


class GoalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_balance: Decimal = Field(ge=0)
    current_balance: Decimal = Field(default=Decimal("0"), ge=0)
    months: int = Field(ge=0, le=1200)
    annual_return: Decimal = Field(default=Decimal("0"), ge=-1, le=10)
    currency: Literal["USD"] = "USD"


@router.post("/goal-contribution", response_model=CalculationResult)
def calculate_goal(req: GoalRequest) -> CalculationResult:
    result = goal_contribution(
        GoalContributionInput(
            target_balance=req.target_balance,
            current_balance=req.current_balance,
            months=req.months,
            annual_return=req.annual_return,
        )
    )
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="goal_contribution",
        validated_inputs=req.model_dump(),
        outputs=result.model_dump(),
        units={"required_monthly_contribution": "USD/month"},
        assumptions=result.assumptions,
    )


class CsvUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv_text: str = Field(min_length=10, max_length=500_000)


_transactions_router = APIRouter(prefix="/transactions", tags=["transactions"])


@_transactions_router.post("/analyze", response_model=TransactionAnalysis)
def analyze_csv(upload: CsvUpload) -> TransactionAnalysis:
    """Analyze a synthetic transaction CSV (FR-12)."""
    rows = parse_transactions_csv(upload.csv_text, max_rows=get_settings().max_csv_rows)
    return analyze_transactions(rows)


# Both routers are registered at /api/v1 in app.main: /calculations/* and
# /transactions/* (spec Section 10).
transactions_router = _transactions_router
