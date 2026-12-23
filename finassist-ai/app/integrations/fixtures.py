"""FRED economic data adapter (P0, spec 8.1) and Alpha Vantage fixtures.

Fixtures are deterministic, clearly labeled (``fixture=True`` on every
observation) and cover the series used in the demo and tests. They carry the
same provenance shape as live observations so the whole pipeline is honest
about what it serves.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.integrations.base import (
    EconomicDataProvider,
    ProviderUnavailableError,
    StockQuoteProvider,
)
from app.models.evidence import MarketObservation

# Fixture observation dates are pinned so tests are deterministic. The values
# are plausible magnitudes, explicitly labeled as fixture data everywhere.
FIXTURE_AS_OF = "2026-11-01"
FIXTURE_FETCHED_AT = "2026-11-05T14:00:00+00:00"

_FRED_FIXTURES: dict[str, dict[str, str]] = {
    "UNRATE": {
        "value": "4.2",
        "unit": "Percent",
        "title": "Unemployment Rate",
    },
    "CPIAUCSL": {
        "value": "320.500",
        "unit": "Index 1982-84=100",
        "title": "Consumer Price Index for All Urban Consumers: All Items",
    },
    "FEDFUNDS": {
        "value": "4.33",
        "unit": "Percent",
        "title": "Effective Federal Funds Rate",
    },
    "DGS10": {
        "value": "4.25",
        "unit": "Percent",
        "title": "10-Year Treasury Constant Maturity Rate",
    },
    "GDPC1": {
        "value": "23400.0",
        "unit": "Billions of Chained 2017 Dollars",
        "title": "Real Gross Domestic Product",
    },
    "A191RL1Q225SBEA": {
        "value": "2.8",
        "unit": "Percent Change from Preceding Period",
        "title": "Real Gross Domestic Product",
    },
}

_QUOTE_FIXTURES: dict[str, dict[str, str]] = {
    "SPY": {"value": "590.10", "unit": "USD"},
    "AAPL": {"value": "235.40", "unit": "USD"},
    "MSFT": {"value": "428.90", "unit": "USD"},
    "VTI": {"value": "289.70", "unit": "USD"},
}


class FredFixtureAdapter(EconomicDataProvider):
    """Deterministic FRED double for demo mode/tests. Always labeled fixture."""

    @property
    def name(self) -> str:
        return "fred-fixture"

    @property
    def is_fixture(self) -> bool:
        return True

    def economic_series(self, series_id: str, *, limit: int = 1) -> list[MarketObservation]:
        series_id = series_id.upper()
        meta = _FRED_FIXTURES.get(series_id)
        if meta is None:
            return []
        count = max(1, min(limit, 12))
        out: list[MarketObservation] = []
        for k in range(count):
            # Deterministic pseudo-history: step the value back slightly per month
            base = Decimal(meta["value"])
            value = base - Decimal(k) * Decimal("0.1")
            latest = date.fromisoformat(FIXTURE_AS_OF)
            year, month = divmod(latest.year * 12 + latest.month - 1 - k, 12)
            observed = f"{year:04d}-{month + 1:02d}-01"
            out.append(
                MarketObservation(
                    provider=self.name,
                    series_or_symbol=series_id,
                    value=value,
                    unit=meta["unit"],
                    observed_at=observed,
                    fetched_at=FIXTURE_FETCHED_AT,
                    stale=False,
                    source_url="https://fred.stlouisfed.org/series/" + series_id,
                    fixture=True,
                    notes=[f"Fixture value; FRED series {series_id} ({meta['title']})."],
                )
            )
        return out


class AlphaVantageFixtureAdapter(StockQuoteProvider):
    """Deterministic Alpha Vantage double for demo mode/tests."""

    @property
    def name(self) -> str:
        return "alpha-vantage-fixture"

    @property
    def is_fixture(self) -> bool:
        return True

    def stock_quote(self, symbol: str) -> MarketObservation:
        symbol = symbol.upper()
        meta = _QUOTE_FIXTURES.get(symbol)
        if meta is None:
            raise ProviderUnavailableError(f"no fixture quote for symbol {symbol}")
        return MarketObservation(
            provider=self.name,
            series_or_symbol=symbol,
            value=Decimal(meta["value"]),
            unit=meta["unit"],
            observed_at=FIXTURE_AS_OF,
            fetched_at=FIXTURE_FETCHED_AT,
            stale=False,
            source_url=f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}",
            fixture=True,
            notes=[f"Fixture quote for {symbol}; 15+ min delayed data typical of free tiers."],
        )
