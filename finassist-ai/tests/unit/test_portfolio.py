"""Portfolio arithmetic and the ways holdings can be given."""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.errors import AppValidationError
from app.tools.portfolio import (
    Holding,
    analyze_portfolio,
    parse_portfolio_csv,
    parse_portfolio_text,
)


def _by_value(**values):
    return [Holding(symbol=s, value=Decimal(v)) for s, v in values.items()]


def test_weights_mix_and_labels():
    result = analyze_portfolio(_by_value(VTI=5000, BND=3000, AAPL=2000))
    assert result.total_value == Decimal("10000.00")
    assert [p.symbol for p in result.positions] == ["VTI", "BND", "AAPL"]
    assert result.asset_classes == {"us_stock": Decimal("70.00"), "bond": Decimal("30.00")}
    assert result.largest_company_percent == Decimal("20.00")
    assert result.concentration == "high"
    assert result.risk_level == "moderate"
    assert result.effect_of_20_percent_stock_fall == Decimal("14.00")
    assert result.effective_holdings == Decimal("2.6")  # 1 / (0.25 + 0.09 + 0.04)


def test_a_large_fund_is_not_a_single_company():
    result = analyze_portfolio(_by_value(VTI=9000, BND=1000))
    assert result.concentration == "low"
    assert result.risk_level == "higher"


def test_the_same_symbol_twice_is_one_position():
    holdings = [*_by_value(AAPL=600), *_by_value(AAPL=400), *_by_value(BND=1000)]
    result = analyze_portfolio(holdings)
    assert result.holding_count == 2
    assert result.largest_company_percent == Decimal("50.00")


def test_unknown_symbols_are_reported_and_not_guessed():
    result = analyze_portfolio(_by_value(ZZZZ=5000, BND=5000))
    assert result.concentration == "unknown"
    assert result.risk_level == "unknown"
    assert "ZZZZ" in result.warnings[0]


def test_percentages_that_miss_100_are_scaled_with_a_warning():
    holdings = [Holding(symbol="AAPL", weight_percent=60), Holding(symbol="BND", weight_percent=20)]
    result = analyze_portfolio(holdings)
    assert result.largest_weight_percent == Decimal("75.00")
    assert "80%" in result.warnings[0]
    assert result.total_value is None


@pytest.mark.parametrize(
    "holdings",
    [
        [],
        [Holding(symbol="AAPL", shares=1)],  # no price
        [Holding(symbol="AAPL", weight_percent=50), Holding(symbol="BND", value=10)],
    ],
)
def test_unusable_holdings_are_refused(holdings):
    with pytest.raises(AppValidationError):
        analyze_portfolio(holdings)


def test_csv_accepts_common_broker_formats():
    text = 'Ticker,Quantity,Last Price\naapl,10,"$1,235.40"\nVTI,2.5,289.70\n'
    first, second = parse_portfolio_csv(text)
    assert (first.symbol, first.shares, first.price) == ("AAPL", Decimal(10), Decimal("1235.40"))
    assert second.shares == Decimal("2.5")


def test_every_bad_csv_row_is_named():
    with pytest.raises(AppValidationError) as error:
        parse_portfolio_csv("symbol,value\nAAPL,100\nMSFT,abc\nBND,-5\nKO,\nVTI,NaN\n")
    rows = error.value.details["row_errors"]
    assert [r.split(":")[0] for r in rows] == ["row 3", "row 4", "row 5", "row 6"]


@pytest.mark.parametrize("text", ["symbol\nAAPL\n", "name,value\nApple,5\n", "symbol,value\n"])
def test_csv_without_the_needed_columns_or_rows(text):
    with pytest.raises(AppValidationError):
        parse_portfolio_csv(text)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("I own 60% AAPL and 40% MSFT.", {"AAPL": "60", "MSFT": "40"}),
        ("My mix is VTI 70%, BND 30%", {"VTI": "70", "BND": "30"}),
        ("50 percent in Apple and 50 percent in BND", {"AAPL": "50", "BND": "50"}),
        ("What does 5% APR mean?", {}),
        ("Is my portfolio risky?", {}),
    ],
)
def test_percentages_in_a_question(question, expected):
    found = {h.symbol: str(h.weight_percent) for h in parse_portfolio_text(question)}
    assert found == expected


def test_dollars_and_shares_in_a_question():
    dollars = parse_portfolio_text("I have $6,000 in TSLA and $4k in BND")
    assert [h.value for h in dollars] == [Decimal(6000), Decimal(4000)]
    shares = parse_portfolio_text("I hold 10 shares of AAPL and 5 KO shares")
    assert [(h.symbol, h.shares) for h in shares] == [("AAPL", 10), ("KO", 5)]
