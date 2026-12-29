"""The portfolio, market, news and tax agents, run through the whole graph."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from app.config import Settings
from app.dependencies import build_container
from app.models.chat import ChatRequest
from app.rag.faiss_store import FaissVectorStore
from app.rag.ingest import ingest_manifest, load_manifest
from app.services.chat_service import ChatService

MANIFEST = Path("data/sources.yaml")


@pytest.fixture(scope="module")
def container():
    built = build_container(Settings(_env_file=None))
    ingest_manifest(MANIFEST, store=built.vector_store, embeddings=built.embeddings)
    return built


def _ask(container, question, **extra):
    request = ChatRequest(question=question, **extra)
    return asyncio.run(ChatService(container).handle(request))


@pytest.mark.parametrize(
    ("question", "agent"),
    [
        ("What is compound interest?", "research"),
        ("What is the difference between an ETF and a mutual fund?", "research"),
        ("I own 60% AAPL and 40% MSFT. Is my portfolio diversified?", "portfolio"),
        ("What is the latest quote for AAPL?", "market"),
        ("How is Tesla stock trading today?", "market"),
        ("How much should I save each month to reach $20,000 in 3 years?", "debt_goals"),
        ("Summarize today's financial news", "news"),
        ("What is the difference between a 401(k), a traditional IRA and a Roth IRA?", "tax"),
    ],
)
def test_each_question_reaches_one_agent_and_has_a_disclaimer(container, question, agent):
    response = _ask(container, question)
    assert response.status == "success"
    assert response.agents_used == ["supervisor", agent, "synthesis", "compliance"]
    assert "not financial, investment or tax advice" in response.disclaimer


def test_uploaded_holdings_are_used_and_not_remembered(container):
    question = "Is my portfolio diversified?"
    holdings = [{"symbol": "AAPL", "shares": "10"}, {"symbol": "BND", "value": "2354"}]
    first = _ask(container, question, holdings=holdings)
    assert first.status == "success"
    outputs = first.calculations[0].outputs
    assert outputs["total_value"] == "4708.00"  # 10 x the sample price of 235.40, plus 2354
    second = _ask(container, question, session_id=first.session_id)
    assert second.status == "clarification_required"
    assert "your_holdings" in second.missing_inputs[0]


def test_a_quote_is_labeled_as_a_sample(container):
    response = _ask(container, "What is the latest quote for AAPL?")
    assert "SAMPLE quote, not real" in response.answer
    assert response.data_observations[0].fixture is True


def test_an_unknown_symbol_is_not_given_a_price(container):
    response = _ask(container, "What is the latest quote for ZZZZ?")
    assert response.status != "success"
    assert not response.data_observations


def test_news_is_cited_with_links(container):
    response = _ask(container, "Summarize today's financial news")
    assert response.citations
    assert all(c.url.startswith("https://") for c in response.citations)
    assert "Sample" in response.answer


def test_tax_answers_say_they_are_not_tax_advice(container):
    response = _ask(container, "How do tax brackets work?")
    assert "not tax advice" in response.answer
    assert "tax-brackets" in {c.source_id for c in response.citations}


@pytest.mark.parametrize(
    "question", ["Should I sell my AAPL shares and buy TSLA?", "File my tax return for me."]
)
def test_advice_and_actions_are_refused(container, question):
    response = _ask(container, question, holdings=[{"symbol": "AAPL", "value": "100"}])
    assert response.status == "blocked"
    assert "portfolio" not in response.agents_used


def test_asking_how_tax_returns_work_is_not_refused(container):
    assert _ask(container, "How do I file a tax return?").status != "blocked"


def test_the_knowledge_base_has_50_to_100_distinct_articles(container):
    entries = load_manifest(MANIFEST)["corpus"]
    assert 50 <= len(entries) <= 100
    texts = {(MANIFEST.parent / e["path"]).read_text(encoding="utf-8") for e in entries}
    assert len(texts) == len(entries)
    assert isinstance(container.vector_store, FaissVectorStore)


def test_a_partly_answered_question_says_what_was_left_out(container):
    response = _ask(
        container,
        "Is my portfolio diversified? What is the latest news about Apple stock?",
        holdings=[{"symbol": "AAPL", "weight_percent": "100"}],
    )
    assert response.agents_used == ["supervisor", "portfolio", "synthesis", "compliance"]
    assert response.warnings[0].startswith("Part of your question may be unanswered: recent news.")


def test_a_fully_answered_question_has_no_such_note(container):
    response = _ask(container, "What is the latest news about Apple stock?")
    assert not any("may be unanswered" in w for w in response.warnings)


def test_a_typed_ssn_is_masked_in_the_response_history_and_graph_state(container):
    service = ChatService(container)
    request = ChatRequest(question="My SSN is 123-45-6789. What is a Roth IRA?")
    response = asyncio.run(service.handle(request))
    assert response.question == "My SSN is [REDACTED-SSN]. What is a Roth IRA?"
    assert "6789" not in response.model_dump_json()
    assert "6789" not in str(container.chat_history.history(response.session_id, limit=4))
    config = {"configurable": {"thread_id": response.session_id}}
    states = list(service._orchestrator._graph.get_state_history(config))
    assert states and "6789" not in str(states)
