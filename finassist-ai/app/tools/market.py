"""Arithmetic for stock quotes."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from app.models.evidence import CalculationResult, MarketObservation

CENTS = Decimal("0.01")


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
