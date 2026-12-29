"""Figures in model-written answers must come from the evidence."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from pathlib import Path

import pytest
from app.agents.compliance import compute_allowed_numbers, run_compliance
from app.agents.llm_text import FIGURE_REMOVED, NOT_IN_SOURCES, ground_answer
from app.agents.research import GDP_GROWTH_SERIES, ResearchAgent, resolve_series_ids
from app.guardrails.numbers import drop_unsupported_sentences, unsupported_figures
from app.integrations.fixtures import FredFixtureAdapter
from app.llm.provider import LLMResponse
from app.models.agent import AgentResult, DraftResponse
from app.models.evidence import MarketObservation
from app.rag.retriever import RetrievedChunk

from tests.agents import run_agent


def _obs(value: str, unit: str) -> MarketObservation:
    return MarketObservation(
        provider="fred",
        series_or_symbol="GDPC1",
        value=Decimal(value),
        unit=unit,
        observed_at="2026-07-01",
        fetched_at="2026-12-23T00:00:00+00:00",
        source_url="https://fred.stlouisfed.org/series/GDPC1",
    )


GDP = _obs("24663.36", "Billions of Chained 2017 Dollars")
RETIREMENT = "Full retirement age is 67 for those born in 1960 or later. Keep three to six months."


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("GDP is about $24.66 trillion.", "pass"),
        ("GDP is about $24.7 trillion.", "pass"),
        ("GDP is $24,663.36 billion.", "pass"),
        ("GDP is about 24.66 trillion dollars as of July 1, 2026.", "pass"),
        ("GDP is about $24.6 trillion.", "block"),  # cut off, not rounded
        ("GDP is about $24.66 billion.", "block"),
        ("GDP is $24,663.36 trillion.", "block"),
        ("GDP is about $25.1 trillion.", "block"),
    ],
)
def test_rounded_market_figures(text, verdict):
    result = AgentResult(
        agent_name="research", status="success", findings=[text], data_observations=[GDP]
    )
    _, compliance = run_compliance(
        draft=DraftResponse(answer=text, agents_used=["synthesis"]),
        results=[result],
        retrieved_chunk_ids=set(),
        allowed_numbers=compute_allowed_numbers(results=[result], profile=None),
    )
    assert compliance.status == verdict


@pytest.mark.parametrize(
    "text",
    [
        "At 67 you get the full benefit [ss-1].",
        "Save 3 to 6 months of expenses.",
        "1. Start early.\n2. Keep going.",
        "See https://example.com/2031 for more.",
        "No figures here.",
    ],
)
def test_supported_text_is_unchanged(text):
    assert drop_unsupported_sentences(text, [RETIREMENT]) == (text, False)


@pytest.mark.parametrize("figure", ["59½", "59.5", "59 1/2", "4%", "$7,000", "2025"])
def test_unsupported_figures_are_found(figure):
    assert unsupported_figures(f"The rule is {figure}.", [RETIREMENT])


def test_only_the_unsupported_sentence_goes():
    text = "U.S. rules allow it at 59½ [ira]. The full age is 67 [ira]. Ask the IRS."
    assert drop_unsupported_sentences(text, [RETIREMENT]) == (
        "The full age is 67 [ira]. Ask the IRS.",
        True,
    )


def test_rate_from_the_question_is_allowed_but_money_is_not():
    assert not unsupported_figures("At 6% it grows.", [], question="What about 6%?")
    assert unsupported_figures("You get $600.", [], question="What about $600?")


def _chunk(source: str, text: str) -> RetrievedChunk:
    return RetrievedChunk.model_construct(
        document_id=source,
        chunk_id=f"{source}-1",
        title=source.upper(),
        source_url="https://example.com",
        effective_date=None,
        retrieved_at="2026-01-01",
        text=text,
        excerpt=text,
    )


def test_figure_must_be_in_the_cited_source():
    chunks = [_chunk("ira", "Accounts grow over time."), _chunk("ss", RETIREMENT)]
    text, cited, warnings = ground_answer(
        "The age is 67 [ira]. Accounts grow [ira].", chunks, [], ""
    )
    assert text == "Accounts grow [ira]."
    assert [c.document_id for c in cited] == ["ira"]
    assert warnings == [FIGURE_REMOVED]


def test_nothing_supported_says_so_and_cites_nothing():
    text, cited, warnings = ground_answer(
        "Withdraw at 59½ [ira].", [_chunk("ira", "Accounts grow.")], [], ""
    )
    assert (text, cited, warnings) == (NOT_IN_SOURCES, [], [FIGURE_REMOVED])


def test_number_added_while_writing_the_answer_is_repaired():
    result = AgentResult(agent_name="research", status="success", findings=["Ask the IRS."])
    draft, verdict = run_compliance(
        draft=DraftResponse(answer="Wait until age 59½.", agents_used=["synthesis"]),
        results=[result],
        retrieved_chunk_ids=set(),
        allowed_numbers=set(),
    )
    assert (verdict.status, draft.answer) == ("pass", "Ask the IRS.")


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How fast is the economy growing?", [GDP_GROWTH_SERIES, "GDPC1"]),
        ("What is the GDP growth rate?", [GDP_GROWTH_SERIES, "GDPC1"]),
        ("Did the economy shrink last quarter?", [GDP_GROWTH_SERIES, "GDPC1"]),
        ("Tell me the latest GDP data.", ["GDPC1"]),
        ("What is the unemployment rate?", ["UNRATE"]),
        ("How do savings grow?", []),
    ],
)
def test_series_for_question(question, expected):
    assert resolve_series_ids(question) == expected


def test_growth_question_reports_the_rate_then_the_level():
    class Retriever:
        async def asearch(self, _question: str) -> list[RetrievedChunk]:
            return [_chunk("econ", "GDP measures output.")]

    class LLM:
        async def complete(self, **_: object) -> LLMResponse:
            text = "It grew at 2.8% [econ]. That is $23.4 trillion [econ]. Next year: 9% [econ]."
            return LLMResponse(text=text, provider="t", model="t", fixture=False)

    result = asyncio.run(
        run_agent(
            ResearchAgent,
            question="How fast is the economy growing?",
            parameters={"use_market_data": True},
            llm=LLM(),
            retriever=Retriever(),
            economic_data=FredFixtureAdapter(),
        )
    )
    assert [o.series_or_symbol for o in result.data_observations] == [GDP_GROWTH_SERIES, "GDPC1"]
    assert "annual rate" in " ".join(result.findings)
    assert result.findings[-1] == "It grew at 2.8% [econ]. That is $23.4 trillion [econ]."


@pytest.mark.parametrize(
    ("document", "answer"),
    [
        ("retirement_accounts", "After 59½ there is no extra 10% tax."),
        ("retirement_accounts", "After age 59 1/2 or 59.5 there is no extra tax."),
        ("social_security", "You can start at 62, with about 30% less, or wait until 70."),
    ],
)
def test_documents_support_the_key_retirement_ages(document, answer):
    text = Path(f"data/documents/{document}.md").read_text(encoding="utf-8")
    assert drop_unsupported_sentences(answer, [text]) == (answer, False)
