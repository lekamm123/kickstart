"""Streamlit UI tests: the real page, wired to the real API in-process."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

PAGE = Path("frontend/streamlit_app.py").resolve()


@pytest.fixture()
def page(monkeypatch):
    with TestClient(create_app(settings=Settings(_env_file=None))) as api:

        def send(method, url, **kwargs):
            kwargs.pop("timeout", None)
            return api.request(method, httpx.URL(url).path, **kwargs)

        monkeypatch.setattr(httpx, "request", send)
        monkeypatch.setattr(httpx, "get", lambda url, **kw: send("GET", url, **kw))
        monkeypatch.setattr(httpx, "delete", lambda url, **kw: send("DELETE", url, **kw))
        yield AppTest.from_file(PAGE, default_timeout=30).run()


def _shown(page: AppTest) -> str:
    parts = [*page.markdown, *page.info, *page.warning, *page.error, *page.subheader]
    return "\n".join(str(e.value) for e in parts)


def test_budget_answer_escapes_dollar_signs(page):
    page.chat_input[0].set_value("I earn $8,000 and spend $5,600 monthly. What remains?").run()
    assert not page.exception
    assert "\\$2,400.00 (surplus)" in _shown(page)


def test_scenarios_are_compared_in_one_table(page):
    question = "I have $150,000 and save $1,500 per month for 20 years. Compare 4%, 7% and 10%."
    page.chat_input[0].set_value(question).run()
    assert not page.exception
    table = page.dataframe[0].value
    assert list(table["Projected balance"]) == ["$883,549.25", "$1,387,200.82", "$2,238,264.30"]


def test_research_answer_lists_sources(page):
    page.chat_input[0].set_value("What is the difference between an ETF and a mutual fund?").run()
    assert not page.exception
    assert "ETFs versus Mutual Funds" in _shown(page)


def test_saving_a_profile_twice_edits_it(page):
    save = next(b for b in page.button if b.label == "Save profile")
    save.click().run()
    first = page.session_state.profile_id
    assert first
    page.number_input[0].set_value(50)
    next(b for b in page.button if b.label == "Save profile").click().run()
    assert not page.exception
    assert page.session_state.profile_id == first


def test_unreachable_api_shows_an_error(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "request", refuse)
    monkeypatch.setattr(httpx, "get", refuse)
    page = AppTest.from_file(PAGE, default_timeout=30).run()
    page.chat_input[0].set_value("What is an ETF?").run()
    assert not page.exception
    assert "connection refused" in _shown(page)


def test_single_projection_chart_plots_numbers(page):
    question = "I have $150,000 and save $1,500 per month for 20 years at 5%. What will I have?"
    page.chat_input[0].set_value(question).run()
    assert not page.exception
    (chart,) = page.get("vega_lite_chart")
    spec = json.loads(chart.proto.spec)
    assert spec["layer"][0]["encoding"]["y"]["type"] == "quantitative"
