"""Retirement projection tests (spec 14.1).

Reference values computed independently (spreadsheet-style, monthly
compounding, end-of-month contributions)  -  not by this code.
"""

from decimal import Decimal

import pytest
from app.tools.retirement import (
    RetirementProjectionInput,
    future_value,
    retirement_projection,
)
from pydantic import ValidationError


def _proj(p: str, c: str, years: int, r: str, inflation: str | None = None):
    return retirement_projection(
        RetirementProjectionInput(
            starting_balance=Decimal(p),
            monthly_contribution=Decimal(c),
            years=years,
            annual_return=Decimal(r),
            inflation_rate=Decimal(inflation) if inflation else None,
        )
    )


def test_zero_rate_one_year():
    """FV = P + Cn when i=0: 1000 + 100*12 = 2200."""
    result = _proj("1000", "100", 1, "0")
    assert result.projected_balance == Decimal("2200.00")
    assert result.modeled_growth == Decimal("0.00")


def test_zero_contribution_growth_only():
    """P(1+i)^n: 1000 at 12% for 1 year -> 1000*(1.01)^12 = 1126.83."""
    result = _proj("1000", "0", 1, "0.12")
    assert result.projected_balance == Decimal("1126.83")
    assert result.modeled_growth == Decimal("126.83")


def test_one_year_known_result():
    """P=0, C=100, r=12%: FV = 100 * [((1.01)^12 - 1)/0.01] = 1268.25."""
    result = _proj("0", "100", 1, "0.12")
    assert result.projected_balance == Decimal("1268.25")


def _month_loop_reference(p: str, c: str, years: int, r: str) -> Decimal:
    """Independent reference: brute-force monthly simulation.

    Deliberately a different algorithm from the closed form in
    app.tools.retirement.future_value. If they disagree, one of them is wrong.
    """
    i = Decimal(r) / Decimal("12")
    bal = Decimal(p)
    for _ in range(years * 12):
        bal = bal * (Decimal("1") + i) + Decimal(c)
    return bal.quantize(Decimal("0.01"))


def test_20_year_reference_4_percent():
    """Month-loop reference: P=150k, C=1500, r=4%, Y=20 -> 883,549.25."""
    expected = _month_loop_reference("150000", "1500", 20, "0.04")
    assert expected == Decimal("883549.25")  # pinned reference value
    result = _proj("150000", "1500", 20, "0.04")
    assert result.projected_balance == expected
    assert result.total_principal == Decimal("510000.00")


def test_20_year_reference_7_percent():
    result = _proj("150000", "1500", 20, "0.07")
    assert result.projected_balance == Decimal("1387200.82")


def test_20_year_reference_10_percent():
    result = _proj("150000", "1500", 20, "0.10")
    assert result.projected_balance == Decimal("2238264.30")


def test_closed_form_matches_month_loop_across_rates():
    """Cross-check the closed form against the brute-force simulation."""
    for p, c, y, r in [
        ("1000", "100", 1, "0.12"),
        ("150000", "1500", 20, "0.04"),
        ("0", "500", 30, "0.07"),
        ("50000", "0", 10, "0.05"),
    ]:
        closed = _proj(p, c, y, r).projected_balance
        loop = _month_loop_reference(p, c, y, r)
        assert closed == loop, (p, c, y, r)


def test_yearly_series_shape():
    result = _proj("150000", "1500", 5, "0.07")
    assert len(result.yearly_series) == 5
    assert result.yearly_series[0].year == 1
    assert result.yearly_series[-1].year_end_balance == result.projected_balance
    # balances strictly increasing with positive rate and contributions
    balances = [p.year_end_balance for p in result.yearly_series]
    assert all(b > a for b, a in zip(balances[1:], balances, strict=False))


def test_inflation_adjustment():
    """FV_real = FV / (1+inflation)^Y; 2200 nominal, 0% return, 2% inflation, 1y."""
    result = _proj("1000", "100", 1, "0", inflation="0.02")
    # 2200 / 1.02 = 2156.86
    assert result.projected_balance_real == Decimal("2156.86")


def test_inflation_zero_equals_nominal():
    result = _proj("1000", "100", 1, "0", inflation="0")
    assert result.projected_balance_real == result.projected_balance


def test_assumptions_disclosed():
    result = _proj("1000", "100", 1, "0")
    assert any("Excludes taxes" in a for a in result.assumptions)
    assert any("inflation" in a.lower() for a in result.assumptions)
    assert result.warnings  # illustrative-scenario warning always present


def test_invalid_horizon_rejected():
    with pytest.raises(ValidationError):
        RetirementProjectionInput(
            starting_balance=Decimal("1"),
            monthly_contribution=Decimal("1"),
            years=0,
            annual_return=Decimal("0.07"),
        )


def test_invalid_rate_rejected():
    with pytest.raises(ValidationError):
        RetirementProjectionInput(
            starting_balance=Decimal("1"),
            monthly_contribution=Decimal("1"),
            years=10,
            annual_return=Decimal("11"),  # > 1000%
        )


def test_negative_monthly_factor_rejected():
    """annual_return below -100% is rejected by the field constraint (-1 bound);
    the model-level monthly-factor check is defense in depth for direct calls."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        RetirementProjectionInput(
            starting_balance=Decimal("1"),
            monthly_contribution=Decimal("1"),
            years=10,
            annual_return=Decimal("-2"),
        )


def test_future_value_zero_rate_helper():
    assert future_value(Decimal("100"), Decimal("10"), 12, Decimal("0")) == Decimal("220")


def test_extra_fields_forbidden():
    with pytest.raises(ValidationError):
        RetirementProjectionInput(
            starting_balance=Decimal("1"),
            monthly_contribution=Decimal("1"),
            years=1,
            annual_return=Decimal("0"),
            bogus=1,
        )
