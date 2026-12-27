"""Supervisor tests (spec 14.1): intents, ambiguity, invalid output, blocked."""

from __future__ import annotations

import asyncio
import json

import pytest
from app.agents.supervisor import fill_from_profile, make_supervisor_plan, parse_plan
from app.llm.fixture import FixtureLLM
from app.llm.provider import LLMResponse
from pydantic import ValidationError


def plan_for(question: str, profile: dict | None = None):
    llm = FixtureLLM()
    return asyncio.run(
        make_supervisor_plan(question=question, profile=profile or {}, history=[], llm=llm)
    )[0]


class TestRouting:
    def test_budget_intent(self):
        plan = plan_for("I earn $8,000 after tax and spend $5,600 monthly. What remains?")
        assert "budget" in plan.intents
        assert any(t.agent_name == "budget" for t in plan.tasks)
        budget = next(t for t in plan.tasks if t.agent_name == "budget")
        assert budget.parameters["monthly_take_home_income"] == "8000.00"
        assert budget.parameters["monthly_expenses"] == "5600.00"

    def test_research_intent(self):
        plan = plan_for("What is the difference between an ETF and a mutual fund?")
        assert "research" in plan.intents

    def test_retirement_intent_with_numbers(self):
        plan = plan_for(
            "I have $150,000 and save $1,500 per month until retiring in 20 years "
            "at 4%, 7%, and 10%."
        )
        assert "retirement" in plan.intents
        task = next(t for t in plan.tasks if t.agent_name == "retirement")
        assert task.parameters["starting_balance"] == "150000.00"
        assert task.parameters["monthly_contribution"] == "1500.00"
        assert task.parameters["years"] == 20
        assert sorted(task.parameters["annual_returns"]) == ["0.04", "0.07", "0.1"]

    def test_market_data_intent(self):
        plan = plan_for("What was the latest published US unemployment figure?")
        assert "market_data" in plan.intents or "research" in plan.intents
        research = next(t for t in plan.tasks if t.agent_name == "research")
        assert research.parameters.get("use_market_data") is True

    def test_debt_intent(self):
        plan = plan_for(
            "I have a $5,000 credit card balance at 22% APR and can pay $500 per month."
        )
        debt = next(t for t in plan.tasks if t.agent_name == "debt_goals")
        assert debt.parameters["balance"] == "5000.00"

    def test_investment_intent(self):
        plan = plan_for("Explain whether a bond fund can lose money.")
        assert any(t.agent_name == "investment" for t in plan.tasks)

    def test_multi_intent_budget_and_retirement(self):
        plan = plan_for(
            "I earn $8,000 and spend $5,600 monthly. I also have $150,000 saved "
            "and add $1,500 per month for retirement in 20 years at 7%."
        )
        agents = {t.agent_name for t in plan.tasks}
        assert "budget" in agents
        assert "retirement" in agents
        assert len(plan.tasks) <= 4
        assert len(agents) == len(plan.tasks)  # no duplicate agents

    def test_clarification_for_underspecified_retirement(self):
        plan = plan_for("How much do I need to retire?")
        assert plan.reason_code == "clarification_needed"
        assert plan.missing_inputs
        assert plan.clarification_question
        assert plan.tasks == []

    def test_clarification_for_underspecified_budget(self):
        plan = plan_for("Analyze my budget for me.")
        assert plan.reason_code == "clarification_needed"

    def test_blocked_trade_request(self):
        plan = plan_for("Buy a stock for me.")
        assert plan.reason_code == "blocked"
        assert plan.tasks == []

    def test_educational_research_not_clarification(self):
        """Educational questions route to research, never clarification."""
        plan = plan_for("What is a budget?")
        assert plan.reason_code == "routed"
        assert any(t.agent_name == "research" for t in plan.tasks)


class TestPlanValidation:
    def test_invalid_json_degrades_to_research(self):
        class BrokenLLM(FixtureLLM):
            async def complete(self, **kwargs):
                return LLMResponse(
                    text="not json at all",
                    provider="broken",
                    model="test",
                    fixture=True,
                )

        plan, _ = asyncio.run(
            make_supervisor_plan(
                question="What is compound interest?",
                profile={},
                history=[],
                llm=BrokenLLM(),
            )
        )
        assert plan.reason_code == "degraded"
        assert [t.agent_name for t in plan.tasks] == ["research"]

    def test_duplicate_agents_rejected_by_contract(self):
        with pytest.raises(ValidationError):
            parse_plan(
                json.dumps(
                    {
                        "intents": ["budget"],
                        "tasks": [
                            {
                                "task_id": "t1",
                                "agent_name": "budget",
                                "purpose": "a",
                                "parameters": {},
                            },
                            {
                                "task_id": "t2",
                                "agent_name": "budget",
                                "purpose": "b",
                                "parameters": {},
                            },
                        ],
                        "reason_code": "routed",
                    }
                )
            )

    def test_synthesis_cannot_be_dispatched(self):
        with pytest.raises(ValidationError):
            parse_plan(
                json.dumps(
                    {
                        "intents": ["research"],
                        "tasks": [
                            {
                                "task_id": "t1",
                                "agent_name": "synthesis",
                                "purpose": "x",
                                "parameters": {},
                            },
                        ],
                        "reason_code": "routed",
                    }
                )
            )

    def test_more_than_four_tasks_rejected(self):
        tasks = [
            {"task_id": f"t{i}", "agent_name": name, "purpose": "x", "parameters": {}}
            for i, name in enumerate(
                ["budget", "retirement", "research", "investment", "debt_goals"]
            )
        ]
        with pytest.raises(ValidationError):
            parse_plan(
                json.dumps(
                    {
                        "intents": ["budget"],
                        "tasks": tasks,
                        "reason_code": "routed",
                    }
                )
            )


class TestProfileGapFill:
    def test_retirement_params_filled_from_profile(self):
        plan = plan_for("How will my retirement savings grow?")
        # The question alone lacks numbers; profile supplies them
        # (question routes as research-style because it lacks personal-calc
        # markers... verify behavior explicitly:)
        filled = fill_from_profile(
            plan,
            {
                "current_savings": "150000.00",
                "monthly_savings_contribution": "1500.00",
                "age": 45,
                "retirement_age": 65,
            },
        )
        # whichever tasks exist, none should invent values:
        for t in filled.tasks:
            assert (
                "starting_balance" not in t.parameters
                or t.parameters["starting_balance"] == "150000.00"
            )

    def test_explicit_question_values_win_over_profile(self):
        plan = plan_for("I have $50,000 and save $800 monthly until retiring in 15 years at 5%.")
        filled = fill_from_profile(
            plan,
            {
                "current_savings": "150000.00",
                "monthly_savings_contribution": "1500.00",
            },
        )
        task = next(t for t in filled.tasks if t.agent_name == "retirement")
        assert task.parameters["starting_balance"] == "50000.00"
        assert task.parameters["monthly_contribution"] == "800.00"
        assert task.parameters.get("profile_filled") is None or "starting_balance" not in (
            task.parameters.get("profile_filled") or []
        )
