"""Alpha Vantage quote adapter (P1, spec FR-13).

Free key: https://www.alphavantage.co/support/#api-key
Endpoint: GLOBAL_QUOTE. Free tier is heavily rate-limited (25/day); the
adapter caches and surfaces rate-limit errors as typed RateLimitError.
Quotes are labeled as potentially delayed; the observation carries its as-of
date, and live data is never presented as real-time.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.integrations.base import ProviderUnavailableError, RateLimitError, TTLCache
from app.integrations.freshness import QUOTE_MAX_AGE_DAYS, is_stale
from app.models.evidence import MarketObservation

AV_HOST = "https://www.alphavantage.co"


class AlphaVantageAdapter:
    """Real Alpha Vantage client (requires API key)."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: float = 300.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ProviderUnavailableError(
                "Alpha Vantage adapter requires an API key (set ALPHA_VANTAGE_API_KEY)"
            )
        self._api_key = api_key
        self._http = httpx.Client(timeout=timeout_seconds, transport=transport)
        self._cache = TTLCache(cache_ttl_seconds, name="alpha-vantage")

    @property
    def name(self) -> str:
        return "alpha-vantage"

    @property
    def is_fixture(self) -> bool:
        return False

    def stock_quote(self, symbol: str) -> MarketObservation:
        symbol = symbol.upper()
        cached = self._cache.get(symbol)
        if cached is not None:
            return cached.model_copy()  # type: ignore[attr-defined]

        try:
            resp = self._http.get(
                f"{AV_HOST}/query",
                params={
                    "function": "GLOBAL_QUOTE",
                    "symbol": symbol,
                    "apikey": self._api_key,
                },
            )
        except httpx.HTTPError as exc:
            # Name the error only: its text can contain the URL and the key.
            raise ProviderUnavailableError(
                f"Alpha Vantage request failed ({type(exc).__name__})"
            ) from None
        if resp.status_code == 429:
            raise RateLimitError("Alpha Vantage rate limit exceeded")
        if resp.status_code >= 400:
            raise ProviderUnavailableError(f"Alpha Vantage returned HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderUnavailableError("Alpha Vantage returned non-JSON body") from exc

        # AV encodes errors and rate limits inside HTTP 200 bodies.
        note = data.get("Note") or data.get("Information")
        if note:
            if "rate limit" in str(note).lower():
                raise RateLimitError("Alpha Vantage rate limit exceeded")
            raise ProviderUnavailableError("Alpha Vantage error response")
        quote: dict[str, Any] | None = data.get("Global Quote")
        if not quote or not quote.get("05. price"):
            raise ProviderUnavailableError(f"No quote returned for {symbol}")

        try:
            value = Decimal(str(quote["05. price"]))
        except InvalidOperation as exc:
            raise ProviderUnavailableError("Unparseable price in quote") from exc
        as_of = str(quote.get("07. latest trading day", "")) or None

        observation = MarketObservation(
            provider=self.name,
            series_or_symbol=symbol,
            value=value,
            unit="USD",
            observed_at=as_of,
            fetched_at=_utc_now_iso(),
            stale=is_stale(as_of, QUOTE_MAX_AGE_DAYS),
            source_url=f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}",
            fixture=False,
            notes=["Free-tier quotes may be delayed; not real-time data."],
        )
        self._cache.set(symbol, observation)
        return observation


def _utc_now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()
