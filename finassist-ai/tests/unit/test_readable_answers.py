"""Answers a beginner can read: tables, short points, plain words and numbered sources."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from app.agents.debt_goals import DebtGoalsAgent
from app.api.knowledge import glossary
from app.guardrails.numbers import drop_unsupported_sentences
from app.llm.fixture import FixtureLLM
from app.rag.comparisons import Comparison, comparison_table, comparisons
from app.tools.descriptions import describe_goal

from tests.agents import run_agent

ETF_QUESTION = "What is the difference between an ETF and a mutual fund?"


def _load_answer_text():
    spec = importlib.util.spec_from_file_location("answer_text", Path("frontend/answer_text.py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


answer_text = _load_answer_text()


def _cite(source_id: str, excerpt: str = "x") -> dict:
    return {"source_id": source_id, "title": source_id.title(), "excerpt": excerpt}


# ------------------------------------------------------------------ comparison tables


def test_every_comparison_names_real_articles():
    corpus = yaml.safe_load(Path("data/sources.yaml").read_text(encoding="utf-8"))["corpus"]
    known = {entry["document_id"] for entry in corpus}
    assert {a for c in comparisons() for a in c.articles} <= known


def test_a_row_with_a_missing_cell_is_refused():
    items = [{"name": "A", "words": ["a"]}, {"name": "B", "words": ["b"]}]
    with pytest.raises(ValueError, match="needs 2 cells"):
        Comparison.model_validate({"articles": ["x"], "items": items, "rows": {"Cost": ["Low"]}})


def test_comparing_question_gets_a_table_and_its_article():
    found = comparison_table(ETF_QUESTION, ["etf-vs-mutual-fund", "fund-fees"])
    assert found is not None
    table, articles = found
    assert table.splitlines()[0] == "|  | **ETF** | **Mutual fund** |"
    assert articles == ["etf-vs-mutual-fund"]


def test_only_the_accounts_in_the_question_are_shown():
    found = comparison_table("401(k) or Roth IRA?", ["comparing-retirement-accounts"])
    assert found is not None
    assert "Traditional IRA" not in found[0]


@pytest.mark.parametrize(
    ("question", "retrieved"),
    [
        ("What is an ETF?", ["etf-vs-mutual-fund"]),  # one thing only
        ("Tell me about my ETF and my mutual fund", ["etf-vs-mutual-fund"]),  # not comparing
        (ETF_QUESTION, ["fund-fees"]),  # its article was not found, so it could not be cited
    ],
)
def test_no_table_without_a_comparison_and_its_article(question, retrieved):
    assert comparison_table(question, retrieved) is None


def test_a_table_row_with_an_invented_figure_goes_as_a_whole():
    table = (
        "| | ETF | Fund |\n|---|---|---|\n| Cost | Low. About 9%. Or so | High |\n| Trade | A | B |"
    )
    kept, dropped = drop_unsupported_sentences(table, ["ETF and fund"])
    assert dropped
    assert kept == "| | ETF | Fund |\n|---|---|---|\n| Trade | A | B |"


# ------------------------------------------------------------------ short points


def _research(question: str, chunks: list[dict]) -> str:
    prompt = f"## Question\n{question}\n\nEVIDENCE_JSON:\n{json.dumps({'chunks': chunks})}"
    return asyncio.run(FixtureLLM().complete(role="research", system="", user=prompt)).text


def test_passages_become_points_and_unrelated_ones_only_a_mention():
    text = _research(
        "What does expense ratio mean?",
        [
            {
                "source_id": "fund-fees",
                "title": "Fund Fees",
                "excerpt": "An expense ratio is a yearly cost. It is a percentage. The fund...",
            },
            {"source_id": "budget", "title": "Budgets", "excerpt": "A budget is a plan."},
        ],
    )
    assert "- An expense ratio is a yearly cost. It is a percentage. [fund-fees]" in text
    assert "The fund" not in text  # cut off in the middle
    assert "**Related reading:** Budgets [budget]." in text


def test_a_goal_says_which_return_it_assumes():
    text = describe_goal({"required_monthly_contribution": "500", "annual_return": "0"})
    assert text == "To reach your goal with a 0% yearly return, save about $500.00 per month."


def test_the_model_sees_every_figure_behind_a_goal_and_a_debt():
    """Given only some of them, the live model told the user the others were missing."""
    seen: list[str] = []

    class Listening(FixtureLLM):
        async def complete(self, *, role: str, system: str, user: str):
            seen.append(user)
            return await super().complete(role=role, system=system, user=user)

    parameters = {
        "target_balance": "9000",
        "current_balance": "1000",
        "months": 18,
        "annual_return": "0.04",
        "balance": "5000",
        "apr": "0.22",
        "monthly_payment": "250",
    }
    result = asyncio.run(run_agent(DebtGoalsAgent, parameters=parameters, llm=Listening()))
    runs = json.loads(seen[0].partition("EVIDENCE_JSON:")[2])["tool_runs"]
    assert [run["inputs"] for run in runs] == [c.validated_inputs for c in result.calculations]
    assert set(parameters) == {name for run in runs for name in run["inputs"]}


# ------------------------------------------------------------------ numbered sources


def test_sources_are_numbered_in_the_order_the_answer_uses_them():
    cited = [_cite("fees"), _cite("etf", "one"), _cite("unused"), _cite("etf", "two")]
    answer, sources = answer_text.number_sources("A [etf]. B [fees, etf]. C [fees].", cited)
    assert answer == "A [1]. B [2][1]. C [2]."
    assert [found[0]["source_id"] for found in sources] == ["etf", "fees", "unused"]
    assert [c["excerpt"] for c in sources[0]] == ["one", "two"]


@pytest.mark.parametrize("text", ["[REDACTED-SSN]", "[Sample] News", "[etf](https://a.example)"])
def test_other_brackets_are_left_alone(text):
    assert answer_text.number_sources(text, [_cite("etf")])[0] == text


# ------------------------------------------------------------------ words to know


def _words(text: str) -> list[str]:
    entries = [term.model_dump() for term in glossary()]
    return [t["term"] for t in answer_text.words_to_know(text, entries)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Index funds copy a market.", ["Index fund"]),  # not also "Index"
        ("ETFs and a 401(k)", ["Exchange-traded fund (ETF)", "401(k)"]),
        ("Collect the tips.", []),  # not TIPS, the government bond
        ("See more [bonds-basics].", []),  # a source marker, not the word
    ],
)
def test_financial_words_are_explained(text, expected):
    assert _words(text) == expected


def test_only_a_few_words_are_explained():
    text = "Stock bond budget APR APY dividend inflation yield volume"
    assert len(_words(text)) == answer_text.MAX_TERMS
