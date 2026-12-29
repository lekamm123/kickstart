"""FRED economic data adapter (P0, spec 8.1) and Alpha Vantage fixtures.

Fixtures are deterministic, clearly labeled (``fixture=True`` on every
observation) and cover the series used in the demo and tests. They carry the
same provenance shape as live observations so the whole pipeline is honest
about what it serves.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from app.integrations.base import (
    EconomicDataProvider,
    ProviderUnavailableError,
    StockQuoteProvider,
)
from app.integrations.news import NewsArticle
from app.models.evidence import MarketObservation, PriceHistory, PricePoint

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

# symbol -> (price, previous close, volume). Invented, not market history.
_QUOTE_FIXTURES: dict[str, tuple[str, str, int]] = {
    "SPY": ("590.10", "586.40", 61_200_000),
    "VTI": ("289.70", "288.10", 3_400_000),
    "VOO": ("542.30", "539.00", 5_200_000),
    "QQQ": ("498.60", "501.10", 38_900_000),
    "BND": ("73.20", "73.35", 6_100_000),
    "VXUS": ("62.10", "61.80", 3_900_000),
    "AAPL": ("235.40", "232.60", 48_300_000),
    "MSFT": ("428.90", "431.20", 21_700_000),
    "GOOGL": ("172.50", "170.90", 24_500_000),
    "AMZN": ("205.80", "203.10", 37_400_000),
    "NVDA": ("138.20", "141.50", 210_500_000),
    "TSLA": ("321.40", "314.60", 92_300_000),
    "JNJ": ("154.30", "154.90", 7_100_000),
    "KO": ("63.80", "63.50", 13_800_000),
    "JPM": ("243.70", "241.20", 9_600_000),
}


class FredFixtureAdapter(EconomicDataProvider):
    """Deterministic FRED double for demo mode/tests. Always labeled fixture."""

    @property
    def name(self) -> str:
        return "fred-fixture"

    @property
    def is_fixture(self) -> bool:
        return True

    async def economic_series(self, series_id: str, *, limit: int = 1) -> list[MarketObservation]:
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

    async def stock_quote(self, symbol: str) -> MarketObservation:
        symbol = symbol.upper()
        meta = _QUOTE_FIXTURES.get(symbol)
        if meta is None:
            raise ProviderUnavailableError(f"no fixture quote for symbol {symbol}")
        return MarketObservation(
            provider=self.name,
            series_or_symbol=symbol,
            value=Decimal(meta[0]),
            previous_close=Decimal(meta[1]),
            volume=meta[2],
            unit="USD",
            observed_at=FIXTURE_AS_OF,
            fetched_at=FIXTURE_FETCHED_AT,
            stale=False,
            source_url=f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}",
            fixture=True,
            notes=[f"Fixture quote for {symbol}; 15+ min delayed data typical of free tiers."],
        )

    async def price_history(self, symbol: str) -> PriceHistory:
        """100 invented prices that end at the sample quote."""
        quote = await self.stock_quote(symbol)
        assert quote.previous_close is not None
        day = date.fromisoformat(FIXTURE_AS_OF)
        days = [day]
        while len(days) < 100:
            day -= timedelta(days=1)
            if day.weekday() < 5:
                days.append(day)
        closes = [quote.value, quote.previous_close]
        seed = sum(map(ord, quote.series_or_symbol))
        for n in range(2, len(days)):
            # Steps of -1.0% to +1.0%, and about 0.1% a day of growth.
            step = Decimal((n * n * 7 + n * seed) % 21 - 10) / 1000 + Decimal("0.001")
            closes.append((closes[-1] / (1 + step)).quantize(Decimal("0.01")))
        points = [
            PricePoint(date=d.isoformat(), close=c) for d, c in zip(days, closes, strict=True)
        ]
        return PriceHistory(
            provider=self.name,
            symbol=quote.series_or_symbol,
            points=points[::-1],
            fetched_at=FIXTURE_FETCHED_AT,
            source_url=f"https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&symbol={quote.series_or_symbol}",
            fixture=True,
            notes=["Invented sample prices. They are not market history."],
        )


# (title, text, topic words). Generic on purpose, so nobody takes them for real events.
_NEWS_FIXTURES = [
    (
        "[Sample] Stock indexes end the week slightly higher",
        "Sample article: broad stock indexes rose modestly while trading volume was light. "
        "Analysts pointed to company earnings and interest-rate expectations.",
        "stock stocks market markets index indexes shares earnings investing",
    ),
    (
        "[Sample] Central bank leaves its policy rate unchanged",
        "Sample article: policymakers kept the benchmark interest rate where it was and said "
        "future decisions depend on inflation and employment data.",
        "interest rate rates fed federal reserve central bank inflation economy",
    ),
    (
        "[Sample] Inflation report shows slower price growth",
        "Sample article: consumer prices grew more slowly than a month earlier, with energy "
        "falling and housing costs still rising.",
        "inflation prices cpi consumer cost economy housing",
    ),
    (
        "[Sample] Bond yields drift lower as investors seek stability",
        "Sample article: yields on government bonds slipped. Bond prices move in the opposite "
        "direction to yields, so existing bonds gained value.",
        "bond bonds yield yields treasury rates",
    ),
    (
        "[Sample] Technology companies report mixed results",
        "Sample article: some large technology companies beat revenue expectations and others "
        "missed them, leaving the sector little changed.",
        "technology tech apple microsoft nvidia amazon google earnings companies",
    ),
    (
        "[Sample] Savers compare accounts as deposit rates change",
        "Sample article: banks adjusted the rates paid on savings accounts, and consumer groups "
        "suggested comparing fees as well as rates.",
        "savings bank banks deposit saver consumer accounts",
    ),
]


class NewsFixtureAdapter:
    """Offline stand-in for the news services. Every article is labeled."""

    @property
    def name(self) -> str:
        return "news-fixture"

    @property
    def is_fixture(self) -> bool:
        return True

    async def search_news(self, query: str, *, limit: int = 5) -> list[NewsArticle]:
        asked = set(re.findall(r"[a-z]+", query.lower()))
        scored = [
            (len(asked & set(topics.split())), number, title, text)
            for number, (title, text, topics) in enumerate(_NEWS_FIXTURES, start=1)
        ]
        # A general request ("today's news") matches nothing and gets the first few.
        matching = [s for s in scored if s[0]] or scored
        return [
            NewsArticle(
                title=title,
                url=f"https://finassist-ai.example/sample-news/{number}",
                source="FinAssist sample data",
                published_at=FIXTURE_AS_OF,
                snippet=text,
                provider=self.name,
                fetched_at=FIXTURE_FETCHED_AT,
                fixture=True,
            )
            for _, number, title, text in sorted(matching, key=lambda s: -s[0])[:limit]
        ]
