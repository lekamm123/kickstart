"""Task parameters in the varied forms a live model may send them."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest
from app.agents.debt_goals import DebtGoalsAgent
from app.agents.parameters import normalize_plan, stated_months, stated_rates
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


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("$9,000 for a new roof in 18 months", 18),
        ("Save $5,000 over the next 2 years", 24),
        ("Save $5,000 within a year", 12),
        ("Reach $5,000 in two years", 24),
        ("Reach $5,000 in 1.5 years", 18),
        ("Reach $5,000 in 1 year and 6 months", 18),
        ("My wedding is 10 months from now", 10),
        ("How much should I save each month to reach $5,000?", None),
        ("I have saved for 2 years and want $5,000", None),
        ("I saved $400 in the last 6 months", None),
        ("$9,000 in 18 months or in 2 years?", None),  # unclear which one is meant
    ],
)
def test_stated_months(question, expected):
    assert stated_months(question) == expected


@pytest.mark.parametrize(
    "sent",
    [
        {},
        {"months": None},
        {"months": 18},
        {"months": "18"},
        {"months": "18 months"},
        {"months": "18.0"},
        {"months": "unknown"},
        {"months": "NaN"},
        {"horizon_months": 18},
        {"years": 1.5},
        {"years": "1.5 years"},
    ],
)
def test_the_stated_time_always_reaches_a_savings_goal(sent):
    """The live model once answered this with $250: the 36-month default, not 18."""
    question = "My goal is $9,000 for a new roof in 18 months. What should I set aside?"
    params = _params("debt_goals", {"target_balance": 9000, **sent}, question)
    result = asyncio.run(
        run_agent(DebtGoalsAgent, question=question, parameters=params, llm=FixtureLLM())
    )
    assert result.warnings == []
    assert result.calculations[0].outputs["required_monthly_contribution"] == "500.00"


def test_a_time_the_model_read_is_kept_and_a_debt_gets_none():
    assert _params("debt_goals", {"target_balance": 1, "months": 6}, "In 2 years")["months"] == 6
    assert "months" not in _params("debt_goals", {"balance": 5000}, "Debt free in 2 years?")


def test_a_time_that_may_belong_to_retirement_is_not_used_for_a_goal():
    tasks = [
        AgentTask(task_id="t1", agent_name="debt_goals", purpose="p", parameters={"target": 9000}),
        AgentTask(task_id="t2", agent_name="retirement", purpose="p", parameters={"years": 25}),
    ]
    plan = RoutePlan(intents=["goals", "retirement"], tasks=tasks)
    plan = normalize_plan(plan, "Save $9,000 for a roof, and can I retire in 25 years?")
    assert "months" not in plan.tasks[0].parameters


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
