"""Arithmetic for stock quotes and price trends."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from app.models.evidence import CalculationResult, MarketObservation, PriceHistory

CENTS = Decimal("0.01")
TREND_DAYS = 20  # about one month of trading


def quote_change(quote: MarketObservation) -> CalculationResult | None:
    """The move since the previous close, or None when that close is unknown."""
    if not quote.previous_close:
        return None
    change = quote.value - quote.previous_close
    percent = change / quote.previous_close * 100
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="quote_change",
        validated_inputs={
            "symbol": quote.series_or_symbol,
            "price": str(quote.value),
            "previous_close": str(quote.previous_close),
        },
        outputs={
            "change": str(change.quantize(CENTS, rounding=ROUND_HALF_UP)),
            "change_percent": str(percent.quantize(CENTS, rounding=ROUND_HALF_UP)),
        },
        units={"change": "USD", "change_percent": "percent"},
        assumptions=["The change is measured from the previous trading day's closing price"],
    )


def price_trend(history: PriceHistory) -> CalculationResult:
    """The move over the period, its range, and a smoothed line to draw."""
    closes = [p.close for p in history.points]
    change = closes[-1] - closes[0]
    line = [
        {
            "date": point.date,
            "close": str(point.close),
            # No average until there are enough days to take one of.
            "average": str(_cents(sum(closes[n + 1 - TREND_DAYS : n + 1], Decimal(0)) / TREND_DAYS))
            if n + 1 >= TREND_DAYS
            else None,
        }
        for n, point in enumerate(history.points)
    ]
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="price_trend",
        validated_inputs={
            "symbol": history.symbol,
            "first_day": history.points[0].date,
            "last_day": history.points[-1].date,
            "trading_days": len(closes),
        },
        outputs={
            "first_close": str(closes[0]),
            "last_close": str(closes[-1]),
            "change": str(_cents(change)),
            "change_percent": str(_cents(change / closes[0] * 100)),
            "highest_close": str(max(closes)),
            "lowest_close": str(min(closes)),
            "line": line,
        },
        units={"change": "USD", "change_percent": "percent"},
        assumptions=[
            f"The trend line is the average closing price of the latest {TREND_DAYS} trading days",
            "Past prices do not show what a price will do next",
        ],
    )


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENTS, rounding=ROUND_HALF_UP)
