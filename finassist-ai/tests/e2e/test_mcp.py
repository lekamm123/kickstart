"""The MCP server, used by a real MCP client and wired to the real API in-process."""

from __future__ import annotations

import asyncio
import json
import sys

import httpx
import pytest
from app.config import Settings
from app.main import create_app
from app.mcp_server import create_server
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters

TOOLS = {
    "ask_finassist",
    "summarize_budget",
    "project_savings",
    "plan_debt_payoff",
    "plan_savings_goal",
    "analyze_portfolio",
    "get_stock_quote",
    "get_price_trend",
    "get_economic_indicators",
    "find_financial_news",
    "search_finance_articles",
    "explain_term",
}


@pytest.fixture(scope="module")
def server():
    app = create_app(settings=Settings(_env_file=None))
    with TestClient(app):  # runs the startup that loads the articles
        yield create_server(transport=httpx.ASGITransport(app=app))


def _use(server, action):
    async def run():
        async with Client(server) as client:
            return await action(client)

    return asyncio.run(run())


def _call(server, name, arguments=None):
    result = _use(server, lambda c: c.call_tool(name, arguments or {}))
    return result, " ".join(block.text for block in result.content)


def test_tools_are_described_and_only_read(server):
    tools = _use(server, lambda c: c.list_tools()).tools
    assert {t.name for t in tools} == TOOLS
    assert all(t.description and t.annotations.read_only_hint for t in tools)


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        (
            "summarize_budget",
            {"monthly_take_home_income": 8000, "monthly_expenses": 5600},
            "2400.00",
        ),
        (
            "project_savings",
            {
                "starting_balance": 1000,
                "monthly_contribution": 0,
                "years": 1,
                "annual_return": 0.12,
            },
            "1126.83",
        ),
        ("plan_debt_payoff", {"balance": 1200, "apr": 0, "monthly_payment": 100}, "12"),
        ("plan_savings_goal", {"target_balance": 1200, "months": 12}, "100.00"),
        ("analyze_portfolio", {"holdings_csv": "symbol,value\nVTI,900\nAAPL,100\n"}, "VTI"),
        ("get_stock_quote", {"symbol": "AAPL"}, "235.40"),
        ("get_price_trend", {"symbol": "AAPL"}, "SAMPLE"),
        ("get_economic_indicators", {}, "UNRATE"),
        ("find_financial_news", {"topic": "inflation"}, "[Sample]"),
        ("search_finance_articles", {"query": "wash sale"}, "wash-sales"),
        ("explain_term", {"term": "expense ratio"}, "yearly fee"),
    ],
)
def test_each_tool_answers(server, name, arguments, expected):
    result, shown = _call(server, name, arguments)
    assert not result.is_error, shown
    assert expected in shown


def test_the_assistant_masks_personal_details_and_takes_follow_ups(server):
    question = "My SSN is 123-45-6789. I earn $8,000 and spend $5,600 monthly. What remains?"
    result, shown = _call(server, "ask_finassist", {"question": question})
    assert not result.is_error
    assert "$2,400.00" in shown
    assert "6789" not in shown
    first = json.loads(shown)
    again, shown = _call(
        server, "ask_finassist", {"question": "What is an ETF?", "session_id": first["session_id"]}
    )
    assert not again.is_error
    assert json.loads(shown)["session_id"] == first["session_id"]


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("get_stock_quote", {"symbol": "ZZZZ"}, "No quote for ZZZZ"),
        ("explain_term", {"term": "zebra"}, "not in the glossary"),
        ("analyze_portfolio", {"holdings_csv": "symbol,value\nAAPL,abc\n"}, "row"),
    ],
)
def test_problems_are_explained(server, name, arguments, expected):
    result, shown = _call(server, name, arguments)
    assert result.is_error
    assert expected in shown


def test_articles_and_the_glossary_are_resources(server):
    text = _use(server, lambda c: c.read_resource("finassist://articles/wash-sales"))
    assert "30 days" in text.contents[0].text
    terms = _use(server, lambda c: c.read_resource("finassist://glossary"))
    assert "Expense ratio" in terms.contents[0].text


def test_the_program_speaks_the_protocol_and_reports_a_missing_api():
    """The real start command, as Claude Desktop runs it, with no API behind it."""
    program = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={"API_BASE_URL": "http://127.0.0.1:9"},
    )

    async def run():
        async with Client(program) as client:
            tools = await client.list_tools()
            return tools, await client.call_tool("get_economic_indicators", {})

    tools, result = asyncio.run(run())
    assert len(tools.tools) == len(TOOLS)
    assert result.is_error
    assert "Start it first" in result.content[0].text
