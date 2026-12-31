"""A correct calculation survives a model writing a figure the tools did not give."""

from __future__ import annotations

import asyncio

import pytest
from app.agents.budget import BudgetAgent
from app.agents.compliance import compute_allowed_numbers, run_compliance
from app.agents.debt_goals import DebtGoalsAgent
from app.agents.retirement import RetirementAgent
from app.llm.provider import LLMResponse
from app.models.agent import AgentResult, DraftResponse

from tests.agents import run_agent


class ScriptedLLM:
    def __init__(self, text: str) -> None:
        self.text = text

    async def complete(self, **_: object) -> LLMResponse:
        return LLMResponse(text=self.text, provider="test", model="test", fixture=False)


def _check(results: list[AgentResult], answer: str):
    return run_compliance(
        draft=DraftResponse(answer=answer, agents_used=["synthesis"]),
        results=results,
        retrieved_chunk_ids=set(),
        allowed_numbers=compute_allowed_numbers(results=results, profile=None),
    )


CASES = [
    (
        DebtGoalsAgent,
        {"target_balance": "24000", "current_balance": "6000", "months": 30},
        "$600.00 per month",
    ),
    (DebtGoalsAgent, {"balance": "1200", "apr": "0", "monthly_payment": "100"}, "12 months"),
    (
        BudgetAgent,
        {"monthly_take_home_income": "5000", "monthly_expenses": "5400"},
        "-$400.00 (deficit)",
    ),
    (
        RetirementAgent,
        {
            "starting_balance": "1000",
            "monthly_contribution": "100",
            "years": 1,
            "annual_returns": ["0"],
        },
        "$2,200.00",
    ),
]


@pytest.mark.parametrize(("agent", "parameters", "expected"), CASES)
@pytest.mark.parametrize("text", ["You still need $98,765.", "This is a guaranteed return."])
def test_rejected_wording_is_rebuilt_from_the_calculation(agent, parameters, expected, text):
    result = asyncio.run(run_agent(agent, parameters=parameters, llm=ScriptedLLM(text)))
    draft, verdict = _check([result], "You still need $98,765.")
    assert verdict.status == "pass"
    assert expected in draft.answer
    assert text not in draft.answer


def test_sound_findings_are_kept_beside_a_rebuilt_one():
    goal = asyncio.run(
        run_agent(
            DebtGoalsAgent,
            question="",
            parameters=CASES[0][1],
            llm=ScriptedLLM("You still need $18,000."),
        )
    )
    research = AgentResult(agent_name="research", status="success", findings=["Save regularly."])
    draft, verdict = _check([goal, research], "You still need $18,000.")
    assert verdict.status == "pass"
    assert draft.answer.endswith("$600.00 per month.\n\nSave regularly.")


def test_invented_figure_without_a_calculation_still_blocks():
    research = AgentResult(
        agent_name="research", status="success", findings=["The limit is $98,765."]
    )
    _, verdict = _check([research], "The limit is $98,765.")
    assert verdict.status == "block"


def test_field_name_is_not_shown_as_a_source():
    draft, verdict = _check([], "Set aside a little each month [findings].")
    assert verdict.status == "pass"
    assert draft.answer == "Set aside a little each month."
