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
            return api.request(method, httpx.URL(url).raw_path.decode(), **kwargs)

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
    shown = _shown(page)
    assert "| **How you buy it** |" in shown
    assert "1. [ETFs versus Mutual Funds" in shown
    assert "[etf-vs-mutual-fund]" not in shown  # numbered, not the internal id
    assert "**Exchange-traded fund (ETF):**" in shown


def test_a_partly_answered_question_shows_a_note(page):
    question = "Give me the latest news on Apple and the price of AAPL"
    page.chat_input[0].set_value(question).run()
    assert not page.exception
    assert any("may be unanswered: a stock or fund quote" in w.value for w in page.warning)


@pytest.mark.parametrize(
    "question",
    ["My SSN is 123-45-6789. What is a Roth IRA?", "Buy a stock for me, SSN 123-45-6789"],
)
def test_personal_details_never_reach_the_screen(page, question):
    page.chat_input[0].set_value(question).run()
    assert not page.exception
    shown = _shown(page)
    assert "[REDACTED-SSN]" in shown
    assert "6789" not in shown
    assert "6789" not in str(page.session_state.history)
    assert any("Personal details were hidden" in c.value for c in page.caption)


def test_saving_a_profile_twice_edits_it(page):
    save = next(b for b in page.button if b.label == "Save profile")
    save.click().run()
    first = page.session_state.profile_id
    assert first
    page.sidebar.number_input[0].set_value(50)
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


def _press(page: AppTest, label: str) -> AppTest:
    return next(b for b in page.button if b.label == label).click().run()


def test_page_has_the_five_tabs(page):
    assert [t.label for t in page.tabs] == ["Chat", "Portfolio", "Markets", "Goals", "Knowledge"]


def test_every_answer_shows_the_disclaimer(page):
    page.chat_input[0].set_value("What is compound interest?").run()
    assert any("not financial, investment or tax advice" in c.value for c in page.caption)


def test_sample_portfolio_is_used_in_the_chat(page):
    _press(page, "Use sample portfolio")
    assert not page.exception
    assert len(page.session_state.holdings) == 6
    assert "Total value" in [m.label for m in page.metric]
    assert "Prices: 🟡 SAMPLE data, not real" in [c.value for c in page.caption]
    shown = {m.label: m.value for m in page.metric}
    assert shown["Diversification score"].endswith("/ 100")
    assert shown["Yearly fund fees"].endswith("%")
    assert any('"arc"' in c.proto.spec for c in page.get("vega_lite_chart"))
    page.chat_input[0].set_value("Is my portfolio diversified?").run()
    assert page.session_state.history[-1]["response"]["agents_used"][1] == "portfolio"
    page.checkbox(key="use_holdings").uncheck().run()
    page.chat_input[0].set_value("Is my portfolio diversified?").run()
    assert page.session_state.history[-1]["response"]["status"] == "clarification_required"
    _press(page, "Remove portfolio")
    assert page.session_state.holdings == []


def test_markets_tab(page):
    _press(page, "Get quote")
    (quote,) = page.metric
    assert (quote.label, quote.delta) == ("AAPL", "+2.80 (1.20%)")
    _press(page, "Show price trend")
    assert "20-day average" in page.get("vega_lite_chart")[0].proto.spec
    assert "SAMPLE prices" in _shown(page)
    _press(page, "Show indicators")
    assert len(page.get("vega_lite_chart")) == 2
    _press(page, "Find news")
    assert not page.exception
    assert "Unemployment rate" in list(page.dataframe[0].value["Indicator"])
    assert "https://" in _shown(page)


def test_goals_tab(page):
    _press(page, "Calculate")
    assert not page.exception
    # 20,000 = 2,000(1+i)^36 + C((1+i)^36 - 1)/i with i = 0.04/12 gives C = 464.765
    assert page.metric[0].value == "\\$464.77"


def test_knowledge_tab(page):
    box = next(t for t in page.text_input if t.label == "Search the articles")
    box.set_value("wash sale")
    _press(page, "Search")
    _press(page, "Read article")
    assert not page.exception
    assert "substantially identical" in _shown(page)
    assert "irs.gov" in _shown(page)


def test_glossary_search(page):
    box = next(t for t in page.text_input if t.label.startswith("Find one of"))
    box.set_value("expense").run()
    assert not page.exception
    (table,) = page.table
    assert list(table.value.index) == ["Expense ratio"]
