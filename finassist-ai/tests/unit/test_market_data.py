"""Quote allowance, sample-data fallback and news adapters. No network is used."""

from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from itertools import pairwise

import httpx
import pytest
from app.agents.news import news_topic
from app.config import Settings
from app.dependencies import create_news_provider, create_quote_provider
from app.integrations.alpha_vantage import SECONDS_BETWEEN, AlphaVantageAdapter
from app.integrations.base import ProviderUnavailableError, RateLimitError
from app.integrations.fallback import FallbackNews, FallbackQuotes
from app.integrations.fixtures import AlphaVantageFixtureAdapter, NewsFixtureAdapter
from app.integrations.news import NewsWithBackup, SerpApiNews, TavilyNews
from app.tools.market import quote_change

KEY = "secret-test-key"


def _quote_body(request):
    return {
        "Global Quote": {
            "01. symbol": request.url.params["symbol"],
            "05. price": "110.00",
            "06. volume": "1234",
            "07. latest trading day": "2026-12-24",
            "08. previous close": "100.00",
        }
    }


def _alpha(handler, ttl=1800.0, gap=0.0):
    transport = httpx.MockTransport(handler)
    return AlphaVantageAdapter(
        api_key=KEY, cache_ttl_seconds=ttl, seconds_between=gap, transport=transport
    )


class TestAlphaVantageAllowance:
    def test_repeated_symbol_uses_one_request(self):
        sent = []

        def handler(request):
            sent.append(request)
            return httpx.Response(200, json=_quote_body(request))

        async def ask():
            adapter = _alpha(handler)
            return await asyncio.gather(*(adapter.stock_quote("AAPL") for _ in range(4)))

        quotes = asyncio.run(ask())
        assert len(sent) == 1
        assert quotes[0].previous_close == Decimal("100.00")
        assert quotes[0].volume == 1234

    def test_requests_are_spaced_out(self):
        """The free plan refuses a second request within one second."""
        sent = []

        def handler(request):
            sent.append(time.perf_counter())
            return httpx.Response(200, json=_quote_body(request))

        async def ask():
            adapter = _alpha(handler, gap=0.2)
            symbols = ("AA", "BB", "CC", "DD", "EE", "FF")
            return await asyncio.gather(*(adapter.stock_quote(s) for s in symbols))

        assert len(asyncio.run(ask())) == 6
        gaps = [later - earlier for earlier, later in pairwise(sent)]
        assert min(gaps) > 0.15  # the Windows timer is only accurate to about 0.016 s

    def test_the_normal_gap_is_over_a_second(self):
        assert SECONDS_BETWEEN > 1

    def test_stops_at_the_daily_limit(self, monkeypatch):
        clock = [0.0]
        monkeypatch.setattr("app.integrations.alpha_vantage.time.monotonic", lambda: clock[0])
        adapter = _alpha(lambda request: httpx.Response(200, json=_quote_body(request)))

        async def ask(symbol):
            clock[0] += 20
            await adapter.stock_quote(symbol)

        async def day():
            for n in range(25):
                await ask(f"S{n}")
            with pytest.raises(RateLimitError, match="a day"):
                await ask("LAST")
            clock[0] += 86_400
            await ask("LAST")

        asyncio.run(day())

    def test_an_expired_quote_is_reused_and_marked(self):
        answers = [200, 500, 500]  # the failure is retried once

        def handler(request):
            return httpx.Response(answers.pop(0), json=_quote_body(request))

        async def ask():
            adapter = _alpha(handler, ttl=0.001)
            await adapter.stock_quote("AAPL")
            await asyncio.sleep(0.05)
            return await adapter.stock_quote("AAPL")

        quote = asyncio.run(ask())
        assert quote.stale is True
        assert quote.fixture is False
        assert "earlier one is shown" in quote.warning


def test_quote_change_is_measured_from_the_previous_close():
    quote = asyncio.run(AlphaVantageFixtureAdapter().stock_quote("AAPL"))
    assert quote_change(quote).outputs == {"change": "2.80", "change_percent": "1.20"}
    assert quote_change(quote.model_copy(update={"previous_close": None})) is None


class _Failing:
    name = "failing"
    is_fixture = False

    async def stock_quote(self, _symbol):
        raise RateLimitError("daily limit used")

    async def search_news(self, _query, *, limit=5):
        raise ProviderUnavailableError("service down")


class TestFallback:
    def test_sample_quote_says_it_is_a_sample_and_why(self):
        provider = FallbackQuotes(_Failing(), AlphaVantageFixtureAdapter())
        quote = asyncio.run(provider.stock_quote("AAPL"))
        assert quote.fixture is True
        assert "SAMPLE data" in quote.warning
        assert "daily limit used" in quote.warning

    def test_without_a_sample_the_real_error_is_kept(self):
        provider = FallbackQuotes(_Failing(), AlphaVantageFixtureAdapter())
        with pytest.raises(RateLimitError, match="daily limit used"):
            asyncio.run(provider.stock_quote("ZZZZ"))

    def test_sample_news_carries_the_warning(self):
        provider = FallbackNews(_Failing(), NewsFixtureAdapter())
        articles = asyncio.run(provider.search_news("inflation"))
        assert articles
        assert all(a.fixture and "service down" in a.warning for a in articles)

    def test_it_can_be_turned_off(self):
        settings = Settings(
            _env_file=None, app_mode="live", llm_provider="fixture", mock_data_fallback=False
        )
        with pytest.raises(ProviderUnavailableError):
            asyncio.run(create_quote_provider(settings).stock_quote("AAPL"))
        with pytest.raises(ProviderUnavailableError):
            asyncio.run(create_news_provider(settings).search_news("stocks"))


class TestNewsAdapters:
    def test_tavily_request_and_answer(self):
        seen = []

        def handler(request):
            seen.append(request)
            rows = [
                {
                    "title": "Rates hold",
                    "url": "https://news.example/a",
                    "content": "Text  here",
                    "published_date": "2026-12-24",
                },
                {"title": "Unsafe", "url": "javascript:alert(1)", "content": "x"},
                {"title": "No address"},
            ]
            return httpx.Response(200, json={"results": rows})

        async def ask():
            news = TavilyNews(api_key=KEY, transport=httpx.MockTransport(handler))
            await news.search_news("Interest Rates")
            return await news.search_news("interest  rates")

        (article,) = asyncio.run(ask())
        assert len(seen) == 1  # the second search came from the cache
        assert seen[0].headers["Authorization"] == f"Bearer {KEY}"
        assert (article.source, article.snippet) == ("news.example", "Text here")
        assert article.fixture is False

    def test_serpapi_answer(self):
        row = {
            "title": "Stocks rise",
            "link": "https://news.example/b",
            "source": "Example",
            "date": "2 hours ago",
            "snippet": "Up.",
        }
        transport = httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"news_results": [row]})
        )
        news = SerpApiNews(api_key=KEY, transport=transport)
        (article,) = asyncio.run(news.search_news("stocks"))
        assert (article.url, article.source) == ("https://news.example/b", "Example")

    @pytest.mark.parametrize("adapter", [TavilyNews, SerpApiNews])
    @pytest.mark.parametrize(
        ("status", "error"),
        [(429, RateLimitError), (401, ProviderUnavailableError), (500, ProviderUnavailableError)],
    )
    def test_failures_are_typed(self, adapter, status, error):
        transport = httpx.MockTransport(lambda _r: httpx.Response(status, json={}))
        with pytest.raises(error):
            asyncio.run(adapter(api_key=KEY, transport=transport).search_news("stocks"))

    @pytest.mark.parametrize("adapter", [TavilyNews, SerpApiNews])
    def test_errors_do_not_show_the_key(self, adapter):
        def handler(request):
            raise httpx.ConnectError(f"cannot reach {request.url} {KEY}")

        news = adapter(api_key=KEY, transport=httpx.MockTransport(handler))
        with pytest.raises(ProviderUnavailableError) as error:
            asyncio.run(news.search_news("stocks"))
        assert KEY not in str(error.value)

    @pytest.mark.parametrize("adapter", [TavilyNews, SerpApiNews])
    def test_repeated_articles_are_dropped(self, adapter):
        found = [
            ("Apple (AAPL) Stock Price", "https://news.example/1"),
            ("Apple (AAPL)  stock price", "https://news.example/2"),
            ("Another title", "https://news.example/1"),
            ("Apple opens a store", "https://news.example/3"),
        ]
        rows = [{"title": t, "url": u, "link": u} for t, u in found]
        body = {"results": rows, "news_results": rows}
        transport = httpx.MockTransport(lambda _r: httpx.Response(200, json=body))
        news = adapter(api_key=KEY, transport=transport)
        articles = asyncio.run(news.search_news("apple", limit=2))
        assert [a.url[-1] for a in articles] == ["1", "3"]


class TestNewsBackup:
    @staticmethod
    def _search(serpapi, tavily):
        """Each argument is a status and article titles. Returns articles and services asked."""
        asked = []

        def service(adapter, answer):
            status, titles = answer

            def handler(_request):
                asked.append(adapter.label)
                urls = [f"https://news.example/{t}" for t in titles]
                rows = [
                    {"title": t, "url": u, "link": u} for t, u in zip(titles, urls, strict=True)
                ]
                return httpx.Response(status, json={"results": rows, "news_results": rows})

            return adapter(api_key=KEY, transport=httpx.MockTransport(handler))

        news = NewsWithBackup(service(SerpApiNews, serpapi), service(TavilyNews, tavily))
        articles = asyncio.run(news.search_news("stocks"))
        return [(a.title, a.provider) for a in articles], asked

    def test_backup_is_not_asked_when_the_first_answers(self):
        assert self._search((200, ["A"]), (200, ["B"])) == ([("A", "serpapi")], ["SerpApi"])

    @pytest.mark.parametrize("first", [(429, []), (401, []), (500, []), (200, [])])
    def test_backup_answers_when_the_first_cannot(self, first):
        articles, asked = self._search(first, (200, ["B"]))
        assert articles == [("B", "tavily")]
        tries = 2 if first[0] == 500 else 1  # only a failure that may pass is retried
        assert asked == ["SerpApi"] * tries + ["Tavily"]

    def test_both_failing_gives_both_reasons(self):
        with pytest.raises(ProviderUnavailableError, match=r"SerpApi request limit.*Tavily"):
            self._search((429, []), (500, []))

    def test_nothing_found_is_not_a_failure(self):
        assert self._search((200, []), (500, []))[0] == []

    @pytest.mark.parametrize(
        ("keys", "expected"),
        [
            ({"tavily_api_key": KEY, "serpapi_api_key": KEY}, NewsWithBackup),
            ({"serpapi_api_key": KEY}, SerpApiNews),
            ({"tavily_api_key": KEY}, TavilyNews),
        ],
    )
    def test_keys_choose_the_service(self, keys, expected):
        settings = Settings(
            _env_file=None,
            app_mode="live",
            llm_provider="openai",
            openai_api_key=KEY,
            openai_model="test-model",
            mock_data_fallback=False,
            **keys,
        )
        assert isinstance(create_news_provider(settings), expected)


def test_only_a_short_topic_goes_to_the_news_service():
    question = "I'm 45 and have [REDACTED-SSN]. What are the latest headlines about inflation?"
    topic = news_topic(question, {})
    assert "inflation" in topic
    assert "REDACTED" not in topic
    assert len(topic.split()) <= 8
