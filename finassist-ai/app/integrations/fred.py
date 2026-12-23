"""FRED API adapter (live mode, spec 8.1).

Endpoint: https://api.stlouisfed.org/fred/series/observations
Free API key required (https://fred.stlouisfed.org/docs/api/api_key.html).

Behavior per spec 8.1:
- server-side key, HTTPS-only host allowlist, bounded timeout
- retries only for transient failures (connection errors, 5xx, HTTP 429
  honoring Retry-After); no retries on 4xx auth/validation errors
- TTL cache (keyed by series/limit) with configurable TTL
- responses validated with Pydantic; missing observations handled explicitly
- keys are never logged or included in error text
"""

from __future__ import annotations

import time
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.integrations.base import (
    ProviderUnavailableError,
    RateLimitError,
    TTLCache,
)
from app.integrations.freshness import is_stale, series_max_age
from app.models.evidence import MarketObservation

FRED_HOST = "https://api.stlouisfed.org"
MAX_RETRIES_TRANSIENT = 2


class FredAdapter:
    """Real FRED client (requires API key)."""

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
                "FRED adapter requires an API key (set FRED_API_KEY for live mode)"
            )
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._cache = TTLCache(cache_ttl_seconds, name="fred")
        client_kwargs: dict[str, Any] = {"timeout": timeout_seconds}
        if transport is not None:
            client_kwargs["transport"] = transport
        self._http = httpx.Client(**client_kwargs)

    @property
    def name(self) -> str:
        return "fred"

    @property
    def is_fixture(self) -> bool:
        return False

    def economic_series(self, series_id: str, *, limit: int = 1) -> list[MarketObservation]:
        """Fetch the newest `limit` observations for series_id."""
        series_id = series_id.upper()
        count = max(1, min(limit, 100))
        cache_key = f"{series_id}:{count}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return [o.model_copy() for o in cached]  # type: ignore[attr-defined]

        data = self._request_observations(series_id, count)
        observations = self._parse_observations(series_id, data)
        if observations:
            self._cache.set(cache_key, observations)
        return observations

    # ------------------------------------------------------------------ http

    def _request_observations(self, series_id: str, limit: int) -> dict[str, Any]:
        params: dict[str, str | int] = {
            "series_id": series_id,
            "api_key": self._api_key,
            "file_type": "json",
            "sort_order": "desc",
            "limit": limit,
        }
        reason = ""
        for attempt in range(MAX_RETRIES_TRANSIENT + 1):
            try:
                resp = self._http.get(
                    f"{FRED_HOST}/fred/series/observations",
                    params=params,
                )
            except httpx.HTTPError as exc:
                # Name the error only: its text can contain the URL and the key.
                reason = type(exc).__name__
                time.sleep(0.5 * (attempt + 1))
                continue

            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                raise RateLimitError(
                    "FRED rate limit exceeded",
                    retry_after_seconds=float(retry_after) if retry_after else None,
                )
            if resp.status_code >= 500:
                reason = f"HTTP {resp.status_code}"
                time.sleep(0.5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                # Non-retryable: bad key, unknown series, malformed request.
                # Never include the key or full query string in errors.
                raise ProviderUnavailableError(
                    f"FRED rejected the request (HTTP {resp.status_code})"
                )
            try:
                return resp.json()
            except ValueError as exc:
                raise ProviderUnavailableError("FRED returned non-JSON body") from exc

        raise ProviderUnavailableError(f"FRED unavailable after retries ({reason})")

    def _parse_observations(self, series_id: str, data: dict[str, Any]) -> list[MarketObservation]:
        # FRED encodes some errors inside HTTP 200 bodies (spec 8.1).
        if "error_message" in data:
            raise ProviderUnavailableError("FRED API error (see status endpoint)")
        observations = data.get("observations", [])
        results: list[MarketObservation] = []
        for obs in observations:
            raw_value = str(obs.get("value", "."))
            if raw_value in {".", ""}:  # missing value sentinel in FRED
                continue
            try:
                value = Decimal(raw_value)
            except InvalidOperation:
                continue
            results.append(
                MarketObservation(
                    provider=self.name,
                    series_or_symbol=series_id,
                    value=value,
                    unit="see series metadata",
                    observed_at=str(obs.get("date", "")),
                    fetched_at=_utc_now_iso(),
                    stale=is_stale(str(obs.get("date", "")), series_max_age(series_id)),
                    source_url=f"https://fred.stlouisfed.org/series/{series_id}",
                    fixture=False,
                    notes=[],
                )
            )
        return results


def _utc_now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()
