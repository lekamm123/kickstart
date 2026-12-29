"""The base class every specialist shares, and the list of specialists."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import get_args

import pytest
from app.agents.base import BaseAgent, amount, whole
from app.agents.registry import SPECIALISTS
from app.agents.retirement import RetirementAgent
from app.config import Settings
from app.dependencies import build_container
from app.errors import CalculationError
from app.llm.fixture import FixtureLLM
from app.llm.provider import LLMError
from app.models.agent import AgentName
from app.prompts import load_prompt
from app.workflows.graph import FinanceOrchestrator
from app.workflows.routing import initial_state

from tests.agents import run_agent


def _raising(error):
    class Broken(BaseAgent):
        name = "tax"

        async def handle(self, request):
            raise error

    return Broken


def test_every_agent_name_has_one_specialist_and_a_prompt():
    names = [agent.name for agent in SPECIALISTS]
    assert sorted(names) == sorted(
        set(get_args(AgentName)) - {"supervisor", "synthesis", "compliance"}
    )
    assert all(issubclass(agent, BaseAgent) for agent in SPECIALISTS)
    assert all(load_prompt(name) for name in names)


def test_an_agent_must_implement_handle():
    with pytest.raises(TypeError):
        BaseAgent(None)  # type: ignore[abstract]


def test_an_unexpected_failure_becomes_an_error_result_without_its_details():
    result = asyncio.run(run_agent(_raising(RuntimeError("secret detail"))))
    assert result.status == "error"
    assert "secret detail" not in result.model_dump_json()


@pytest.mark.parametrize("error", [LLMError("down"), CalculationError("bad input")])
def test_typed_errors_reach_the_chat_service(error):
    with pytest.raises(type(error)):
        asyncio.run(run_agent(_raising(error)))


def test_one_broken_agent_does_not_cost_the_other_answers(monkeypatch):
    async def broken(self, request):
        raise RuntimeError("boom")

    monkeypatch.setattr(RetirementAgent, "handle", broken)
    orchestrator = FinanceOrchestrator(build_container(Settings(_env_file=None)))
    state = initial_state(
        request_id="r",
        session_id="broken-agent",
        question="I earn $8,000 and spend $5,600 monthly. I have $1,000 saved and add $100 a "
        "month. What will my retirement savings be in 20 years?",
        profile={},
        scenario_overrides={},
        mode="demo",
        history=[],
    )
    final = asyncio.run(orchestrator.run(state))
    assert {"budget", "retirement"} <= set(final["agents_used"])
    assert final["status"] == "partial"
    assert "$2,400.00" in final["answer"]
    assert any("retirement part could not be completed" in w for w in final["warnings"])


@pytest.mark.parametrize(
    ("value", "expected"),
    [("12.5", Decimal("12.5")), (0, Decimal(0)), ("-1", None), ("NaN", None), ("x", None)],
)
def test_amount(value, expected):
    assert amount(value) == expected


def test_whole():
    assert [whole(v) for v in ("7", 7.9, None, "x")] == [7, 7, None, None]


def test_the_fixture_model_phrases_a_calculation():
    result = asyncio.run(
        run_agent(
            RetirementAgent,
            parameters={"starting_balance": 0, "monthly_contribution": 100, "years": 1},
            llm=FixtureLLM(),
        )
    )
    assert len(result.calculations) == 3
