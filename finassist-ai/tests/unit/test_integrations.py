"""Integration-adapter tests (spec 14.1): FRED live adapter against mocks,
fixtures labeling, cache behavior, rate limits, timeouts.

Live adapter behavior is tested with a stubbed transport (no network in CI).
Fixture adapters are tested directly. Nothing here calls a real provider.
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import httpx
import pytest
from app.integrations.alpha_vantage import AlphaVantageAdapter
from app.integrations.base import ProviderUnavailableError, RateLimitError, TTLCache
from app.integrations.fixtures import AlphaVantageFixtureAdapter, FredFixtureAdapter
from app.integrations.fred import FredAdapter


async def _no_wait(_seconds):
    return None


class TestFixtureAdapters:
    def test_fred_fixture_labeled(self):
        obs = asyncio.run(FredFixtureAdapter().economic_series("UNRATE", limit=1))
        assert len(obs) == 1
        assert obs[0].fixture is True
        assert obs[0].provider == "fred-fixture"
        assert obs[0].observed_at
        assert obs[0].source_url.startswith("https://fred.stlouisfed.org/")

    def test_fred_fixture_deterministic(self):
        a = asyncio.run(FredFixtureAdapter().economic_series("CPIAUCSL", limit=3))
        b = asyncio.run(FredFixtureAdapter().economic_series("CPIAUCSL", limit=3))
        assert [o.model_dump() for o in a] == [o.model_dump() for o in b]

    def test_fred_fixture_dates_run_back_from_the_latest_month(self):
        dates = [
            o.observed_at
            for o in asyncio.run(FredFixtureAdapter().economic_series("UNRATE", limit=12))
        ]
        assert dates[0] == "2026-11-01"
        assert dates[10:] == ["2026-01-01", "2025-12-01"]

    def test_fred_fixture_unknown_series_empty(self):
        assert asyncio.run(FredFixtureAdapter().economic_series("NOT_A_SERIES")) == []

    def test_quote_fixture_labeled(self):
        quote = asyncio.run(AlphaVantageFixtureAdapter().stock_quote("SPY"))
        assert quote.fixture is True
        assert quote.series_or_symbol == "SPY"
        assert Decimal(quote.value) > 0


class TestFredLiveAdapter:
    """Mocked HTTP: never hits the network in tests."""

    def _adapter(self, transport: httpx.MockTransport, ttl: float = 0):
        return FredAdapter(
            api_key="test-key",
            timeout_seconds=5.0,
            cache_ttl_seconds=ttl,
            transport=transport,
        )

    def test_success(self):
        body = {
            "observations": [
                {"date": "2026-10-01", "value": "4.1"},
                {"date": "2026-09-01", "value": "4.2"},
            ]
        }

        def handler(request: httpx.Request) -> httpx.Response:
            assert "api_key" not in str(request.url.path)
            return httpx.Response(200, json=body)

        adapter = self._adapter(httpx.MockTransport(handler))
        obs = asyncio.run(adapter.economic_series("UNRATE", limit=2))
        assert len(obs) == 2
        assert obs[0].value == Decimal("4.1")
        assert obs[0].observed_at == "2026-10-01"
        assert obs[0].fixture is False

    def test_error_inside_200_body(self):
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"error_message": "bad key"})

        adapter = self._adapter(httpx.MockTransport(handler))
        with pytest.raises(ProviderUnavailableError):
            asyncio.run(adapter.economic_series("UNRATE"))

    def test_missing_value_sentinel_skipped(self):
        body = {"observations": [{"date": "2026-10-01", "value": "."}]}

        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=body)

        adapter = self._adapter(httpx.MockTransport(handler))
        assert asyncio.run(adapter.economic_series("UNRATE")) == []

    def test_429_raises_rate_limit(self):
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(429, headers={"Retry-After": "3"}, json={})

        adapter = self._adapter(httpx.MockTransport(handler))
        with pytest.raises(RateLimitError) as exc:
            asyncio.run(adapter.economic_series("UNRATE"))
        assert exc.value.retry_after_seconds == 3.0

    def test_400_not_retried(self):
        calls = {"n": 0}

        def handler(_: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(400, json={})

        adapter = self._adapter(httpx.MockTransport(handler))
        with pytest.raises(ProviderUnavailableError):
            asyncio.run(adapter.economic_series("UNRATE"))
        assert calls["n"] == 1  # no retry on client errors

    def test_500_retried_then_raises(self):
        calls = {"n": 0}

        def handler(_: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(503, json={})

        adapter = self._adapter(httpx.MockTransport(handler))
        with pytest.raises(ProviderUnavailableError):
            asyncio.run(adapter.economic_series("UNRATE"))
        assert calls["n"] == 3  # initial + 2 retries

    def test_timeout_raises_unavailable(self):
        def handler(_: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timed out")

        adapter = self._adapter(httpx.MockTransport(handler))
        with pytest.raises(ProviderUnavailableError):
            asyncio.run(adapter.economic_series("UNRATE"))

    def test_no_api_key_raises(self):
        with pytest.raises(ProviderUnavailableError):
            FredAdapter(api_key="")

    def test_cache_used_within_ttl(self):
        calls = {"n": 0}

        def handler(_: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(
                200, json={"observations": [{"date": "2026-10-01", "value": "4.1"}]}
            )

        adapter = self._adapter(httpx.MockTransport(handler), ttl=60)
        asyncio.run(adapter.economic_series("UNRATE"))
        after_first = calls["n"]
        asyncio.run(adapter.economic_series("UNRATE"))
        assert calls["n"] == after_first  # second call served from cache

    @pytest.mark.parametrize(
        ("metadata", "unit"),
        [
            (
                httpx.Response(200, json={"seriess": [{"units": "Percent", "title": "Jobless"}]}),
                "Percent",
            ),
            (httpx.Response(500), "(unit not available)"),
            (httpx.Response(429), "(unit not available)"),
            (httpx.Response(200, json={"seriess": []}), "(unit not available)"),
        ],
    )
    def test_unit_is_looked_up_but_never_costs_the_figure(self, metadata, unit, monkeypatch):
        monkeypatch.setattr("app.integrations.retry.asyncio.sleep", _no_wait)

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/observations"):
                return httpx.Response(
                    200, json={"observations": [{"date": "2026-10-01", "value": "4.1"}]}
                )
            return metadata

        observation = asyncio.run(
            self._adapter(httpx.MockTransport(handler)).economic_series("UNRATE")
        )[0]
        assert observation.value == Decimal("4.1")
        assert observation.unit == unit


def test_fred_network_error_hides_the_key(monkeypatch):
    def handler(request):
        raise httpx.ReadTimeout(f"timed out: {request.url}", request=request)

    monkeypatch.setattr("app.integrations.retry.asyncio.sleep", _no_wait)
    adapter = FredAdapter(api_key="secret-key", transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderUnavailableError) as caught:
        asyncio.run(adapter.economic_series("UNRATE"))
    assert "secret-key" not in str(caught.value)


class TestAlphaVantageLiveAdapter:
    QUOTE = {"Global Quote": {"05. price": "101.25", "07. latest trading day": "2026-11-02"}}  # noqa: RUF012

    def _adapter(self, handler):
        return AlphaVantageAdapter(api_key="secret-key", transport=httpx.MockTransport(handler))

    def test_success_is_dated_and_cached(self):
        calls = []

        def handler(request):
            calls.append(request.url.params["symbol"])
            return httpx.Response(200, json=self.QUOTE)

        adapter = self._adapter(handler)
        quote = asyncio.run(adapter.stock_quote("spy"))
        asyncio.run(adapter.stock_quote("SPY"))
        assert quote.value == Decimal("101.25")
        assert quote.observed_at == "2026-11-02"
        assert quote.fixture is False
        assert "secret-key" not in quote.source_url
        assert calls == ["SPY"]

    @pytest.mark.parametrize(
        ("response", "error"),
        [
            (httpx.Response(429), RateLimitError),
            (httpx.Response(200, json={"Information": "API rate limit reached"}), RateLimitError),
            (httpx.Response(500), ProviderUnavailableError),
            (httpx.Response(200, text="<html>"), ProviderUnavailableError),
            (httpx.Response(200, json={"Global Quote": {}}), ProviderUnavailableError),
        ],
    )
    def test_bad_responses_raise_typed_errors(self, response, error):
        with pytest.raises(error):
            asyncio.run(self._adapter(lambda _request: response).stock_quote("SPY"))

    def test_timeout_is_unavailable_and_hides_the_key(self):
        def handler(request):
            raise httpx.ReadTimeout(f"timed out: {request.url}", request=request)

        with pytest.raises(ProviderUnavailableError) as caught:
            asyncio.run(self._adapter(handler).stock_quote("SPY"))
        assert "secret-key" not in str(caught.value)


class TestTTLCache:
    def test_set_get_clear(self):
        cache = TTLCache(ttl_seconds=60)
        cache.set("k", "v")
        assert cache.get("k") == "v"
        cache.clear()
        assert cache.get("k") is None

    def test_expiry(self, monkeypatch):
        import time

        cache = TTLCache(ttl_seconds=10)
        cache.set("k", "v")
        real_monotonic = time.monotonic
        monkeypatch.setattr(time, "monotonic", lambda: real_monotonic() + 11)
        assert cache.get("k") is None

    def test_zero_ttl_disables_cache(self):
        cache = TTLCache(ttl_seconds=0)
        cache.set("k", "v")
        assert cache.get("k") is None  # ttl=0 => never cache


# Alpha Vantage error-body shapes (JSON helpers)
def test_fred_payload_is_json_serializable():
    obs = asyncio.run(FredFixtureAdapter().economic_series("FEDFUNDS", limit=1))[0]
    assert json.loads(obs.model_dump_json())  # round-trips cleanly
