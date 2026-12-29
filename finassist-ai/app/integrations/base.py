"""Shared provider contracts for external data (spec 8.1).

A common interface + typed errors means the research/investment agents never
know which adapter (live FRED, fixture, future provider) they are talking to.
Caching honors a configurable TTL. Transient failures are retried with
exponential backoff (see retry.py).
"""

from __future__ import annotations

import threading
import time
from typing import Protocol

from app.models.evidence import MarketObservation, PriceHistory
from app.observability.logging import metrics


class DataProviderError(Exception):
    """Base error for data adapters."""


class ProviderUnavailableError(DataProviderError):
    """Missing credentials / unreachable provider / unusable response."""


class RateLimitError(DataProviderError):
    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class EconomicDataProvider(Protocol):
    """FRED-style economic series provider."""

    async def economic_series(self, series_id: str, *, limit: int = 1) -> list[MarketObservation]:
        """Return the most recent observations for a series, newest first."""
        ...

    @property
    def name(self) -> str: ...

    @property
    def is_fixture(self) -> bool: ...


class StockQuoteProvider(Protocol):
    """Alpha Vantage-style quote provider."""

    async def stock_quote(self, symbol: str) -> MarketObservation:
        """Return the latest quote for one ticker symbol."""
        ...

    async def price_history(self, symbol: str) -> PriceHistory:
        """Return about 100 trading days of closing prices for one symbol."""
        ...

    @property
    def name(self) -> str: ...

    @property
    def is_fixture(self) -> bool: ...


class TTLCache:
    """Minimal thread-safe in-memory TTL cache (spec 8.1: configurable TTL).

    ``ttl_seconds <= 0`` disables caching (reads always miss).
    """

    def __init__(self, ttl_seconds: float, *, name: str = "unnamed") -> None:
        self._ttl = ttl_seconds
        self._name = name
        self._data: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> object | None:
        value = self._lookup(key)
        metrics.observe_cache(self._name, hit=value is not None)
        return value

    def _lookup(self, key: str) -> object | None:
        with self._lock:
            if self._ttl <= 0:
                return None  # caching disabled
            entry = self._data.get(key)
            if entry is None:
                return None
            stored_at, value = entry
            if (time.monotonic() - stored_at) > self._ttl:
                return None
            return value

    def get_expired(self, key: str) -> object | None:
        """The last value whatever its age, for when a refresh is impossible."""
        with self._lock:
            entry = self._data.get(key)
        return entry[1] if entry and self._ttl > 0 else None

    def set(self, key: str, value: object) -> None:
        with self._lock:
            self._data[key] = (time.monotonic(), value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
