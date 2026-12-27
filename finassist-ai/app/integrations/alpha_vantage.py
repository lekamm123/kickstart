"""Alpha Vantage quote adapter (P1, spec FR-13).

Free key: https://www.alphavantage.co/support/#api-key
Endpoint: GLOBAL_QUOTE. The free tier allows 25 requests a day and one a second,
so the adapter spaces its requests out and stops at the daily limit. It keeps quotes
for 30 minutes, and reuses an older one, marked stale, rather than fail.
Quotes are labeled as potentially delayed; the observation carries its as-of
date, and live data is never presented as real-time.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from decimal import Decimal, InvalidOperation
from typing import Any, cast

import httpx

from app.integrations.base import ProviderUnavailableError, RateLimitError, TTLCache
from app.integrations.freshness import QUOTE_MAX_AGE_DAYS, is_stale
from app.models.evidence import MarketObservation

AV_HOST = "https://www.alphavantage.co"
SECONDS_BETWEEN = 1.1  # the service refuses a second request within one second
PER_DAY = 25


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
        symbol = symbol.upper()
        async with self._lock:
            cached = self._cache.get(symbol)
            if cached is not None:
                return cast(MarketObservation, cached).model_copy()
            try:
                observation = await self._fetch(symbol)
            except (ProviderUnavailableError, RateLimitError) as exc:
                old = self._cache.get_expired(symbol)
                if old is None:
                    raise
                return cast(MarketObservation, old).model_copy(
                    update={
                        "stale": True,
                        "warning": f"A newer {symbol} quote is unavailable ({exc}). "
                        "An earlier one is shown.",
                    }
                )
            self._cache.set(symbol, observation)
            return observation.model_copy()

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

    async def _fetch(self, symbol: str) -> MarketObservation:
        await self._use_allowance()
        try:
            resp = await self._http.get(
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
        finally:
            # Counted from the reply, so a slow first connection cannot shorten the gap.
            self._next_allowed = time.monotonic() + self._seconds_between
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
