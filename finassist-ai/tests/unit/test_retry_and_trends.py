"""Exponential backoff, price history and trends. No network is used and no test waits."""

from __future__ import annotations

import asyncio
from decimal import Decimal

import httpx
import pytest
from app.config import Settings
from app.dependencies import create_quote_provider
from app.integrations import retry
from app.integrations.alpha_vantage import AlphaVantageAdapter
from app.integrations.base import ProviderUnavailableError, RateLimitError
from app.integrations.fallback import FallbackQuotes
from app.integrations.fixtures import AlphaVantageFixtureAdapter
from app.integrations.news import TavilyNews
from app.models.evidence import PriceHistory, PricePoint
from app.tools.descriptions import describe_price_trend
from app.tools.market import price_trend

KEY = "secret-test-key"
DAYS = {
    "Time Series (Daily)": {
        "2026-12-24": {"4. close": "110.00"},
        "2026-12-23": {"4. close": "100.00"},
        "2026-12-22": {"4. close": "bad"},
    }
}


@pytest.fixture()
def waits(monkeypatch):
    """Records each wait instead of waiting."""
    recorded = []

    async def record(seconds):
        recorded.append(seconds)

    monkeypatch.setattr("app.integrations.retry.asyncio.sleep", record)
    return recorded


def _answers(*replies):
    """A service that gives these replies in turn, and a list of the requests it got."""
    left, seen = list(replies), []

    def handler(request):
        seen.append(request)
        reply = left.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return httpx.MockTransport(handler), seen


def _alpha(transport, ttl=1800.0):
    return AlphaVantageAdapter(
        api_key=KEY, seconds_between=0, cache_ttl_seconds=ttl, transport=transport
    )


def test_each_wait_doubles_up_to_a_limit(monkeypatch):
    monkeypatch.setattr(retry.random, "uniform", lambda low, high: 0)
    assert [retry.backoff_seconds(n) for n in range(1, 7)] == [0.5, 1, 2, 4, 8, 8]
    monkeypatch.setattr(retry.random, "uniform", lambda low, high: high)
    assert retry.backoff_seconds(1) == 0.625


@pytest.mark.parametrize("problem", [httpx.Response(503), httpx.ConnectError("no route")])
def test_a_passing_problem_is_retried_with_growing_waits(waits, problem):
    transport, seen = _answers(problem, problem, httpx.Response(200))

    async def ask():
        async with httpx.AsyncClient(transport=transport) as http:
            return await retry.send_with_retry(
                lambda: http.get("https://example.test"), service="test", retries=2
            )

    assert asyncio.run(ask()).status_code == 200
    assert len(seen) == 3
    assert 0.5 <= waits[0] <= 0.625
    assert 1.0 <= waits[1] <= 1.25


def test_a_refused_request_is_not_repeated(waits):
    transport, seen = _answers(httpx.Response(429))
    with pytest.raises(RateLimitError):
        asyncio.run(_alpha(transport).stock_quote("AAPL"))
    assert len(seen) == 1
    assert waits == []


def test_a_retry_counts_against_the_daily_allowance(waits):
    transport, _ = _answers(httpx.Response(502), httpx.Response(200, json=DAYS))
    adapter = _alpha(transport)
    asyncio.run(adapter.price_history("AAPL"))
    assert len(adapter._sent) == 2


def test_news_is_retried_once(waits):
    article = {"title": "T", "url": "https://a.test/1", "content": "c"}
    transport, seen = _answers(
        httpx.ConnectTimeout("slow"), httpx.Response(200, json={"results": [article]})
    )
    found = asyncio.run(TavilyNews(api_key=KEY, transport=transport).search_news("rates"))
    assert [a.title for a in found] == ["T"]
    assert len(seen) == 2


def test_history_is_oldest_first_cached_and_kept_apart_from_quotes():
    quote = {"Global Quote": {"05. price": "111.00", "07. latest trading day": "2026-12-24"}}
    transport, seen = _answers(httpx.Response(200, json=DAYS), httpx.Response(200, json=quote))

    async def ask():
        adapter = _alpha(transport)
        first = await adapter.price_history("aapl")
        again = await adapter.price_history("AAPL")
        return first, again, await adapter.stock_quote("AAPL")

    first, again, price = asyncio.run(ask())
    assert [(p.date, p.close) for p in first.points] == [
        ("2026-12-23", Decimal("100.00")),
        ("2026-12-24", Decimal("110.00")),
    ]
    assert first == again
    assert price.value == Decimal("111.00")
    assert [r.url.params["function"] for r in seen] == ["TIME_SERIES_DAILY", "GLOBAL_QUOTE"]
    assert KEY not in first.source_url


def test_an_older_history_is_reused_and_marked(waits):
    transport, _ = _answers(httpx.Response(200, json=DAYS), httpx.Response(429))

    async def ask():
        adapter = _alpha(transport, ttl=0.0001)
        await adapter.price_history("AAPL")
        adapter._cache._data["price history:AAPL"] = (
            -1.0,
            adapter._cache.get_expired("price history:AAPL"),
        )
        return await adapter.price_history("AAPL")

    history = asyncio.run(ask())
    assert history.stale is True
    assert "earlier one is shown" in history.warning


@pytest.mark.parametrize("body", [{}, {"Time Series (Daily)": {}}, {"Error Message": "bad"}])
def test_no_usable_history_is_a_typed_error(body):
    transport, _ = _answers(httpx.Response(200, json=body))
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(_alpha(transport).price_history("AAPL"))


def test_sample_history_ends_at_the_sample_quote():
    adapter = AlphaVantageFixtureAdapter()
    history = asyncio.run(adapter.price_history("aapl"))
    quote = asyncio.run(adapter.stock_quote("AAPL"))
    assert history.fixture is True
    assert len(history.points) == 100
    assert history.points[-1].close == quote.value
    assert history.points[-2].close == quote.previous_close
    dates = [p.date for p in history.points]
    assert dates == sorted(set(dates))


def test_sample_history_replaces_a_failed_one_with_a_warning(waits):
    transport, _ = _answers(httpx.Response(429), httpx.Response(429))
    quotes = FallbackQuotes(_alpha(transport), AlphaVantageFixtureAdapter())
    history = asyncio.run(quotes.price_history("AAPL"))
    assert history.fixture is True
    assert "SAMPLE" in history.warning
    with pytest.raises(RateLimitError):
        asyncio.run(quotes.price_history("ZZZZ"))


def test_without_a_key_or_samples_history_is_unavailable():
    settings = Settings(_env_file=None, app_mode="live", mock_data_fallback=False)
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(create_quote_provider(settings).price_history("AAPL"))


def _history(*closes):
    points = [PricePoint(date=f"2026-01-{n:02d}", close=c) for n, c in enumerate(closes, 1)]
    return PriceHistory(
        provider="t", symbol="T", points=points, fetched_at="now", source_url="https://t.test"
    )


def test_trend_figures():
    trend = price_trend(_history(*range(100, 121)))  # 100, 101 ... 120
    out = trend.outputs
    assert (out["change"], out["change_percent"]) == ("20.00", "20.00")
    assert (out["highest_close"], out["lowest_close"]) == ("120", "100")
    averages = [point["average"] for point in out["line"]]
    assert averages[:19] == [None] * 19
    assert averages[19:] == ["109.50", "110.50"]  # 100 to 119, then 101 to 120


@pytest.mark.parametrize(
    ("closes", "words"),
    [((100, 90), "fell 10%"), ((100, 125), "rose 25%"), ((100, 100), "did not move")],
)
def test_trend_in_words(closes, words):
    history = _history(*closes)
    assert words in describe_price_trend(history, price_trend(history))
