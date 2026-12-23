"""Budget tool unit tests (spec 14.1: surplus 2400, deficit, zero income, rounding)."""

from decimal import Decimal

import pytest
from app.errors import MissingInputError
from app.tools.budget import BudgetInput, budget_summary, require_budget_inputs
from pydantic import ValidationError


def test_canonical_surplus():
    """Spec example: income 8000, expenses 5600 -> net 2400."""
    result = budget_summary(
        BudgetInput(
            monthly_take_home_income=Decimal("8000"),
            monthly_expenses=Decimal("5600"),
        )
    )
    assert result.net_cash_flow == Decimal("2400.00")
    assert result.status == "surplus"
    assert result.total_outflows == Decimal("5600.00")


def test_deficit():
    result = budget_summary(
        BudgetInput(
            monthly_take_home_income=Decimal("2000"),
            monthly_expenses=Decimal("2500"),
        )
    )
    assert result.net_cash_flow == Decimal("-500.00")
    assert result.status == "deficit"


def test_zero_income_has_warning_and_undefined_ratio():
    result = budget_summary(
        BudgetInput(monthly_take_home_income=Decimal("0"), monthly_expenses=Decimal("300"))
    )
    assert result.status == "deficit"
    assert result.savings_ratio is None
    assert any("zero" in w.lower() for w in result.warnings)


def test_balanced():
    result = budget_summary(
        BudgetInput(monthly_take_home_income=Decimal("1000"), monthly_expenses=Decimal("1000"))
    )
    assert result.status == "balanced"
    assert result.net_cash_flow == Decimal("0.00")


def test_explicit_rounding_to_cents():
    """Half-up rounding at the cent boundary; no float artifacts."""
    result = budget_summary(
        BudgetInput(
            monthly_take_home_income=Decimal("100.005"),
            monthly_expenses=Decimal("0.004"),
        )
    )
    assert result.net_cash_flow == Decimal("100.00")  # 100.001 -> 100.00
    assert result.total_outflows == Decimal("0.00")


def test_debt_payments_counted_once_with_warning_on_double_count_risk():
    result = budget_summary(
        BudgetInput(
            monthly_take_home_income=Decimal("8000"),
            monthly_expenses=Decimal("5600"),
            monthly_debt_payments=Decimal("6000"),  # exceeds expenses -> warning
        )
    )
    assert result.total_outflows == Decimal("11600.00")
    assert result.net_cash_flow == Decimal("-3600.00")
    assert any("double counting" in w for w in result.warnings)


def test_savings_ratio_and_discretionary():
    result = budget_summary(
        BudgetInput(
            monthly_take_home_income=Decimal("8000"),
            monthly_expenses=Decimal("5600"),
            monthly_planned_savings=Decimal("1500"),
        )
    )
    assert result.savings_ratio == Decimal("18.75")  # 1500/8000*100
    # discretionary = income - expenses (before planned savings allocation)
    assert result.discretionary_income == Decimal("2400.00")
    # net cash flow counts planned savings as an outflow
    assert result.net_cash_flow == Decimal("900.00")
    assert result.total_outflows == Decimal("7100.00")


def test_negative_income_rejected():
    with pytest.raises(ValidationError):
        BudgetInput(monthly_take_home_income=Decimal("-1"), monthly_expenses=Decimal("1"))


def test_missing_inputs_raise_typed_error():
    with pytest.raises(MissingInputError) as exc:
        require_budget_inputs(income=None, expenses=Decimal("1"))
    assert "monthly_take_home_income" in exc.value.details["missing_inputs"]


def test_nonfinite_rejected():
    """NaN fails the ge=0 constraint; Infinity fails the finite check."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        BudgetInput(monthly_take_home_income=Decimal("NaN"), monthly_expenses=Decimal("1"))
    with pytest.raises(ValidationError):
        BudgetInput(monthly_take_home_income=Decimal("Infinity"), monthly_expenses=Decimal("1"))


def test_extra_fields_forbidden():
    with pytest.raises(ValidationError):
        BudgetInput(
            monthly_take_home_income=Decimal("1"),
            monthly_expenses=Decimal("1"),
            surprise="no",
        )
