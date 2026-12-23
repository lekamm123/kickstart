"""Deterministic financial calculators (spec Section 8.2).

All money arithmetic uses ``Decimal``; no LLM ever computes a number.
Tools validate their own inputs and raise typed errors rather than guessing.
Display rounding happens only at the boundary (two decimal places); internal
computations keep full precision.
"""

from __future__ import annotations

from app.tools.budget import BudgetInput, BudgetSummary, budget_summary
from app.tools.debt import DebtPayoffInput, DebtPayoffResult, debt_payoff
from app.tools.goals import GoalContributionInput, GoalContributionResult, goal_contribution
from app.tools.retirement import (
    RetirementProjectionInput,
    RetirementProjectionResult,
    retirement_projection,
)
from app.tools.transactions import (
    TransactionAnalysis,
    TransactionRow,
    analyze_transactions,
    parse_transactions_csv,
)

__all__ = [
    "BudgetInput",
    "BudgetSummary",
    "DebtPayoffInput",
    "DebtPayoffResult",
    "GoalContributionInput",
    "GoalContributionResult",
    "RetirementProjectionInput",
    "RetirementProjectionResult",
    "TransactionAnalysis",
    "TransactionRow",
    "analyze_transactions",
    "budget_summary",
    "debt_payoff",
    "goal_contribution",
    "parse_transactions_csv",
    "retirement_projection",
]
