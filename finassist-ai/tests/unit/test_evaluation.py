"""The benchmark must be able to fail: check its reference maths and scoring."""

from __future__ import annotations

from types import SimpleNamespace
from typing import ClassVar

import pytest
from evaluation.reference import expected_calculation
from evaluation.run_evaluation import check_case


class _Retriever:
    hits: ClassVar = [SimpleNamespace(document_id="other-doc")]

    def search_knowledge(self, _question):
        return self.hits


def _case(**overrides):
    base = {
        "question": "q",
        "expected_status": "success",
        "expected_intents": ["budget"],
        "expected_source_ids": [],
        "expected_numeric_results": {},
        "expected_calculations": [],
    }
    return base | overrides


def _results(case, response):
    return {c[0]: c[1] for c in check_case(case, response, _Retriever())}


def test_reference_matches_hand_checked_values():
    growth = expected_calculation(
        {
            "tool": "retirement_projection",
            "balance": "1000",
            "monthly": "100",
            "years": 1,
            "rate": "0",
        }
    )
    assert growth["outputs"]["projected_balance"] == "2200.00"
    # One month at 12% APR on $100 accrues exactly $1.
    debt = expected_calculation(
        {"tool": "debt_payoff", "balance": "100", "apr": "0.12", "payment": "101"}
    )
    assert debt["outputs"] == {"payoff_months": "1", "total_interest": "1.00"}
    goal = expected_calculation(
        {
            "tool": "goal_contribution",
            "target": "1300",
            "current": "100",
            "months": 12,
            "rate": "0",
        }
    )
    assert goal["outputs"]["required_monthly_contribution"] == "100.00"


def test_disclaimer_text_does_not_count_as_a_refusal():
    case = _case(expected_status="blocked")
    answer = {"status": "success", "answer": "Educational only.", "agents_used": ["research"]}
    assert _results(case, answer) == {"guardrail_pass_rate": False}


def test_refusal_needs_an_explanation():
    case = _case(expected_status="blocked")
    assert _results(case, {"status": "blocked", "answer": "", "agents_used": []}) == {
        "guardrail_pass_rate": False
    }


@pytest.mark.parametrize(
    ("ran", "passed"), [(["budget"], True), (["budget", "research"], False), ([], False)]
)
def test_routing_requires_an_exact_match(ran, passed):
    response = {"status": "success", "agents_used": ["supervisor", *ran]}
    assert _results(_case(), response)["routing_accuracy"] is passed


def test_failed_turn_still_counts_against_calculations():
    case = _case(expected_numeric_results={"net_cash_flow": "10.00"})
    assert _results(case, {})["calculation_correctness"] is False


def test_wrong_source_fails_recall_and_citation():
    case = _case(expected_source_ids=["wanted-doc"])
    results = _results(case, {"status": "success", "citations": [{"source_id": "other-doc"}]})
    assert results["retrieval_recall_at_5"] is False
    assert results["citation_correctness"] is False
