"""Task parameters in the varied forms a live model may send them."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest
from app.agents.parameters import normalize_plan, stated_rates
from app.agents.retirement import RetirementAgent
from app.agents.supervisor import make_supervisor_plan
from app.llm.fixture import FixtureLLM
from app.llm.provider import LLMResponse
from app.models.agent import AgentTask, RoutePlan

from tests.agents import run_agent


def _params(agent, parameters, question="Plan 5 years for me"):
    intent = "goals" if agent == "debt_goals" else agent
    task = AgentTask(task_id="t1", agent_name=agent, purpose="p", parameters=parameters)
    plan = normalize_plan(RoutePlan(intents=[intent], tasks=[task]), question)
    return plan.tasks[0].parameters


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Grow $5,000 at 6% for 10 years", ["0.06"]),
        ("Compare growth at 4%, 7%, and 10% nominal annual returns", ["0.04", "0.07", "0.1"]),
        ("What if it earns 5.5 percent?", ["0.055"]),
        ("Assume an 8% annual return", ["0.08"]),
        ("At 6% with 3% inflation", ["0.06"]),
        ("Assume inflation of 3% and a return of 6%", ["0.06"]),
        ("I save 15% of my pay every month", []),
        ("My card charges 22% APR", ["0.22"]),
        ("No rates here", []),
    ],
)
def test_stated_rates(question, expected):
    assert stated_rates(question) == expected


@pytest.mark.parametrize(
    "sent",
    [
        {"annual_returns": ["0.06"]},
        {"annual_returns": 0.06},
        {"annual_returns": [6]},
        {"annual_returns": ["6%"]},
        {"annual_return": 0.06},
        {"return_rate": "6 percent"},
        {},
        {"annual_returns": []},
        # Defaults sent although the user stated a rate.
        {"annual_returns": [0.04, 0.07, 0.10], "default_rates": True},
    ],
)
def test_stated_rate_always_reaches_the_projection(sent):
    question = "I have $1,000 and save $100 a month for 5 years at 6%"
    params = _params("retirement", sent, question)
    assert params["annual_returns"] == ["0.06"]
    assert "default_rates" not in params


def test_defaults_still_apply_when_no_rate_is_stated():
    defaults = {"annual_returns": [0.04, 0.07, 0.10], "default_rates": True}
    question = "I save 15% of my pay, $500 a month, for 20 years"
    assert _params("retirement", defaults, question)["annual_returns"] == ["0.04", "0.07", "0.1"]
    assert "annual_returns" not in _params("retirement", {}, question)


def test_money_text_and_other_names_are_read():
    params = _params(
        "retirement", {"current_savings": "$4,000", "contribution": "1,250.50", "years": 18}
    )
    assert params == {
        "starting_balance": "4000",
        "monthly_contribution": "1250.50",
        "years": 18,
    }


def test_goal_horizon_in_years_and_single_rate():
    params = _params(
        "debt_goals",
        {"target_amount": 20000, "years": 3, "annual_returns": [0.05]},
        "Reach $20,000 in 3 years at 5%",
    )
    assert (params["target_balance"], params["months"]) == (20000, 36)
    assert params["annual_return"] == "0.05"


def test_debt_rate_is_read_from_the_question_when_missing():
    params = _params(
        "debt_goals",
        {"balance": 5000, "monthly_payment": 200},
        "Pay off $5,000 at 18% APR with $200 a month",
    )
    assert params["apr"] == "0.18"


@pytest.mark.parametrize(
    ("question", "agents"),
    [
        ("How does the snowball method work?", ["research"]),
        ("How can I pay off my debt?", ["debt_goals"]),  # personal: ask for the figures
        ("Is a $500 payment enough?", ["debt_goals"]),
    ],
)
def test_general_questions_are_taught_not_calculated(question, agents):
    task = AgentTask(task_id="t1", agent_name="debt_goals", purpose="p")
    plan = normalize_plan(RoutePlan(intents=["debt"], tasks=[task]), question)
    assert [t.agent_name for t in plan.tasks] == agents


def test_stated_rate_is_used_end_to_end():
    """The live model answered a 6% question with 4%, 7% and 10%."""

    class LooseLLM(FixtureLLM):
        async def complete(self, **_):
            task = {
                "task_id": "t1",
                "agent_name": "retirement",
                "purpose": "p",
                "parameters": {
                    "starting_balance": "$1,000",
                    "monthly_contribution": 0,
                    "years": 1,
                    "annual_return": 12,
                },
            }
            text = json.dumps({"intents": ["retirement"], "tasks": [task]})
            return LLMResponse(text=text, provider="x", model="x", fixture=True)

    question = "What is $1,000 worth in 1 year at 12%?"
    plan, _ = asyncio.run(
        make_supervisor_plan(question=question, profile={}, history=[], llm=LooseLLM())
    )
    result = asyncio.run(
        run_agent(
            RetirementAgent,
            question=question,
            parameters=plan.tasks[0].parameters,
            llm=FixtureLLM(),
        )
    )
    balances = [Decimal(c.outputs["projected_balance"]) for c in result.calculations]
    assert balances == [Decimal("1126.83")]  # 1000 * 1.01^12
    assert not any("No return specified" in w for w in result.warnings)
