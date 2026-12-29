"""Token usage, cache hits, request ids and stale-figure rules."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from app.agents.research import ResearchAgent
from app.integrations.alpha_vantage import AlphaVantageAdapter
from app.integrations.fred import FredAdapter
from app.integrations.freshness import is_stale, series_max_age
from app.llm.fixture import FixtureLLM
from app.llm.observed import ObservedLLM
from app.llm.openai_provider import OpenAILLM
from app.llm.provider import LLMError
from app.observability import logging as obs_logging
from app.observability.logging import Metrics, current_request_id
from langchain_core.messages import AIMessage

from tests.agents import run_agent


@pytest.fixture()
def metrics(monkeypatch):
    fresh = Metrics()
    monkeypatch.setattr("app.llm.observed.metrics", fresh)
    monkeypatch.setattr("app.integrations.base.metrics", fresh)
    return fresh


@pytest.fixture()
def events(monkeypatch):
    lines: list[dict] = []
    monkeypatch.setattr(obs_logging.logger, "info", lambda line: lines.append(json.loads(line)))
    return lines


async def _nothing(_query):
    return []


def _openai(usage):
    llm = OpenAILLM(api_key="secret-key", model="m")

    async def ainvoke(_messages):
        return AIMessage(content="private answer", usage_metadata=usage)

    llm._chat = SimpleNamespace(ainvoke=ainvoke)
    return ObservedLLM(llm)


class TestTokenUsage:
    def test_usage_is_counted_without_logging_text(self, metrics, events):
        llm = _openai({"input_tokens": 120, "output_tokens": 30, "total_tokens": 150})
        for role in ("supervisor", "synthesis"):
            asyncio.run(llm.complete(role=role, system="private system", user="private question"))
        assert metrics.snapshot()["llm"] == {
            "calls": 2,
            "failed_calls": 0,
            "input_tokens": 240,
            "output_tokens": 60,
        }
        assert events[0]["role"] == "supervisor"
        assert (events[0]["input_tokens"], events[0]["output_tokens"]) == (120, 30)
        assert "private" not in json.dumps(events)
        assert "secret-key" not in json.dumps(events)

    def test_unreported_usage_is_logged_as_unknown(self, metrics, events):
        asyncio.run(_openai(None).complete(role="budget", system="s", user="u"))
        assert events[0]["input_tokens"] is None

    def test_failure_is_counted_and_raised(self, metrics, events):
        class Down(FixtureLLM):
            async def complete(self, **_):
                raise LLMError("private detail")

        with pytest.raises(LLMError):
            asyncio.run(ObservedLLM(Down()).complete(role="budget", system="s", user="u"))
        assert metrics.snapshot()["llm"]["failed_calls"] == 1
        assert events[0]["event"] == "llm_call_failed"
        assert "private" not in json.dumps(events)


def test_events_carry_the_request_id(events):
    token = current_request_id.set("req-1")
    obs_logging.log_event("inside")
    current_request_id.reset(token)
    obs_logging.log_event("outside")
    assert events[0]["request_id"] == "req-1"
    assert "request_id" not in events[1]


def _fred(observed_at):
    body = {"observations": [{"date": observed_at, "value": "4.1"}]}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    return FredAdapter(api_key="k", transport=transport)


def test_cache_hits_are_counted(metrics):
    adapter = _fred("2026-11-01")
    for _ in range(3):
        asyncio.run(adapter.economic_series("UNRATE"))
    assert metrics.snapshot()["provider_cache"] == {"fred": {"hits": 2, "misses": 1}}


class TestStaleFigures:
    @pytest.mark.parametrize(
        ("series", "observed_at", "today", "stale"),
        [
            # The November figure is the newest one until mid-January.
            ("CPIAUCSL", "2026-11-01", date(2027, 1, 14), False),
            ("CPIAUCSL", "2026-11-01", date(2027, 3, 1), True),
            # Third-quarter GDP is the newest until late January.
            ("GDPC1", "2026-07-01", date(2027, 1, 29), False),
            ("GDPC1", "2026-01-01", date(2027, 1, 29), True),
            ("DGS10", "2026-12-24", date(2026, 12, 28), False),
            ("DGS10", "2026-12-01", date(2026, 12, 28), True),
            ("UNRATE", "", date(2026, 12, 28), True),
            ("UNRATE", None, date(2026, 12, 28), True),
        ],
    )
    def test_limits_follow_the_release_schedule(self, series, observed_at, today, stale):
        assert is_stale(observed_at, series_max_age(series), today=today) is stale

    def test_fred_marks_old_and_current_figures(self):
        assert asyncio.run(_fred("2001-01-01").economic_series("UNRATE"))[0].stale is True
        assert (
            asyncio.run(_fred(date.today().isoformat()).economic_series("UNRATE"))[0].stale is False
        )

    @pytest.mark.parametrize(("day", "stale"), [("2001-01-02", True), (None, False)])
    def test_quote_marks_old_and_current_prices(self, day, stale):
        quote = {"05. price": "10", "07. latest trading day": day or date.today().isoformat()}
        transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"Global Quote": quote}))
        adapter = AlphaVantageAdapter(api_key="k", transport=transport)
        assert asyncio.run(adapter.stock_quote("SPY")).stale is stale

    def test_user_is_warned_about_an_old_figure(self):
        result = asyncio.run(
            run_agent(
                ResearchAgent,
                question="What is the latest unemployment rate?",
                parameters={"use_market_data": True},
                llm=FixtureLLM(),
                retriever=SimpleNamespace(asearch=_nothing),
                economic_data=_fred("2001-01-01"),
            )
        )
        assert any("2001-01-01" in w and "out of date" in w for w in result.warnings)
