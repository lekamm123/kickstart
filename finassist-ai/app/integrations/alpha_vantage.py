"""Alpha Vantage quote adapter (P1, spec FR-13).

Free key: https://www.alphavantage.co/support/#api-key
Endpoints: GLOBAL_QUOTE and TIME_SERIES_DAILY (the latest 100 trading days).
The free tier allows 25 requests a day and one a second, so the adapter spaces its
requests out and stops at the daily limit. It keeps answers for 30 minutes, and
reuses an older one, marked stale, rather than fail.
Quotes are labeled as potentially delayed; the observation carries its as-of
date, and live data is never presented as real-time.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable
from decimal import Decimal, InvalidOperation
from typing import Any, cast

import httpx

from app.integrations.base import ProviderUnavailableError, RateLimitError, TTLCache
from app.integrations.freshness import QUOTE_MAX_AGE_DAYS, is_stale
from app.integrations.retry import send_with_retry
from app.models.evidence import MarketObservation, PriceHistory, PricePoint

AV_HOST = "https://www.alphavantage.co"
SECONDS_BETWEEN = 1.1  # the service refuses a second request within one second
PER_DAY = 25
RETRIES = 1  # each retry uses one of the day's requests


class AlphaVantageAdapter:
    """Real Alpha Vantage client (requires API key)."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: float = 1800.0,
        seconds_between: float = SECONDS_BETWEEN,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ProviderUnavailableError(
                "Alpha Vantage adapter requires an API key (set ALPHA_VANTAGE_API_KEY)"
            )
        self._api_key = api_key
        self._http = httpx.AsyncClient(timeout=timeout_seconds, transport=transport)
        self._cache = TTLCache(cache_ttl_seconds, name="alpha-vantage")
        self._sent: deque[float] = deque(maxlen=PER_DAY)
        self._seconds_between = seconds_between
        self._next_allowed = 0.0
        self._lock = asyncio.Lock()  # one fetch at a time, so a symbol is never paid for twice

    @property
    def name(self) -> str:
        return "alpha-vantage"

    @property
    def is_fixture(self) -> bool:
        return False

    async def stock_quote(self, symbol: str) -> MarketObservation:
        return await self._cached("quote", symbol.upper(), self._fetch_quote)

    async def price_history(self, symbol: str) -> PriceHistory:
        return await self._cached("price history", symbol.upper(), self._fetch_history)

    async def _cached[T: (MarketObservation, PriceHistory)](
        self, what: str, symbol: str, fetch: Callable[[str], Awaitable[T]]
    ) -> T:
        """A copy from the cache, else a new one, else an older one marked stale."""
        key = f"{what}:{symbol}"
        async with self._lock:
            found = cast("T | None", self._cache.get(key))
            if found is None:
                try:
                    found = await fetch(symbol)
                except (ProviderUnavailableError, RateLimitError) as exc:
                    old = cast("T | None", self._cache.get_expired(key))
                    if old is None:
                        raise
                    warning = (
                        f"A newer {symbol} {what} is unavailable ({exc}). An earlier one is shown."
                    )
                    return old.model_copy(update={"stale": True, "warning": warning})
                self._cache.set(key, found)
            return found.model_copy()

    async def _use_allowance(self) -> None:
        """Refuse a request over the daily limit, or wait for this one's turn."""
        now = time.monotonic()
        if len(self._sent) == PER_DAY and now - self._sent[0] < 86_400:
            raise RateLimitError(
                f"the free limit of {PER_DAY} Alpha Vantage requests a day is used"
            )
        if now < self._next_allowed:
            await asyncio.sleep(self._next_allowed - now)
        self._sent.append(time.monotonic())

    async def _get(self, function: str, symbol: str) -> dict[str, Any]:
        """One answer of the service, with its errors turned into typed ones."""

        async def send() -> httpx.Response:
            # A retry is a request too: it waits its turn and counts against the day.
            await self._use_allowance()
            try:
                return await self._http.get(
                    f"{AV_HOST}/query",
                    params={"function": function, "symbol": symbol, "apikey": self._api_key},
                )
            finally:
                # Counted from the reply, so a slow first connection cannot shorten the gap.
                self._next_allowed = time.monotonic() + self._seconds_between

        try:
            resp = await send_with_retry(send, service=self.name, retries=RETRIES)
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
        return data

    async def _fetch_quote(self, symbol: str) -> MarketObservation:
        data = await self._get("GLOBAL_QUOTE", symbol)
        quote: dict[str, Any] | None = data.get("Global Quote")
        if not quote or not quote.get("05. price"):
            raise ProviderUnavailableError(f"No quote returned for {symbol}")

        try:
            value = Decimal(str(quote["05. price"]))
        except InvalidOperation as exc:
            raise ProviderUnavailableError("Unparseable price in quote") from exc
        as_of = str(quote.get("07. latest trading day", "")) or None

        return MarketObservation(
            provider=self.name,
            series_or_symbol=symbol,
            value=value,
            previous_close=_decimal(quote.get("08. previous close")),
            volume=_whole(quote.get("06. volume")),
            unit="USD",
            observed_at=as_of,
            fetched_at=_utc_now_iso(),
            stale=is_stale(as_of, QUOTE_MAX_AGE_DAYS),
            source_url=f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}",
            fixture=False,
            notes=["Free-tier quotes may be delayed; not real-time data."],
        )

    async def _fetch_history(self, symbol: str) -> PriceHistory:
        data = await self._get("TIME_SERIES_DAILY", symbol)
        days: dict[str, Any] = data.get("Time Series (Daily)") or {}
        points = [
            PricePoint(date=day, close=close)
            for day, row in sorted(days.items())
            if (close := _decimal(row.get("4. close"))) and close > 0
        ]
        if len(points) < 2:
            raise ProviderUnavailableError(f"No price history returned for {symbol}")
        return PriceHistory(
            provider=self.name,
            symbol=symbol,
            points=points,
            fetched_at=_utc_now_iso(),
            stale=is_stale(points[-1].date, QUOTE_MAX_AGE_DAYS),
            source_url=f"{AV_HOST}/query?function=TIME_SERIES_DAILY&symbol={symbol}",
            notes=[
                "Daily closing prices as traded. They are not adjusted for dividends or stock "
                "splits, so a split looks like a sudden fall."
            ],
        )


def _decimal(raw: object) -> Decimal | None:
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _whole(raw: object) -> int | None:
    return int(str(raw)) if str(raw).isdigit() else None


def _utc_now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()
