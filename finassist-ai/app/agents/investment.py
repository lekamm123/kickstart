"""Investment education specialist (P1, spec FR-10)."""

from __future__ import annotations

import re
from typing import Any

from app.agents.llm_text import ground_answer
from app.agents.prompts_util import build_evidence_prompt
from app.integrations.base import ProviderUnavailableError, RateLimitError, StockQuoteProvider
from app.integrations.freshness import stale_warnings
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult, AgentStatus
from app.models.evidence import Citation, MarketObservation
from app.observability.logging import log_event
from app.rag.retriever import KnowledgeRetriever

_SYMBOL_RE = re.compile(r"\b(NYSE|NASDAQ):\s*([A-Z]{1,5})\b|\bfor\s+([A-Z]{2,5})\b")

# Without one of these, capitals such as "for IRA" are not a ticker.
_QUOTE_WORDS = re.compile(r"\b(?:quote|price|trading)\b", re.IGNORECASE)


def run_investment(
    *,
    question: str,
    parameters: dict[str, Any],
    profile: dict[str, Any],
    llm: LLMProvider,
    retriever: KnowledgeRetriever,
    stock_quotes: StockQuoteProvider,
) -> AgentResult:
    """Explain investment concepts with retrieved, cited evidence."""
    warnings: list[str] = []
    observations: list[MarketObservation] = []

    # Optional quote leg: only when a symbol is explicitly present
    symbol = parameters.get("symbol")
    if symbol is None and _QUOTE_WORDS.search(question):
        m = _SYMBOL_RE.search(question)
        if m:
            symbol = (m.group(2) or m.group(3) or "").upper() or None
    if symbol:
        try:
            quote = stock_quotes.stock_quote(str(symbol))
            observations.append(quote)
            warnings.extend(stale_warnings([quote]))
        except (ProviderUnavailableError, RateLimitError) as exc:
            log_event("provider_error", provider="stock_quotes", error_class=type(exc).__name__)
            warnings.append(f"Quote for {symbol} unavailable ({exc}).")

    # A quote lookup is answered by the quote; related reading would be noise.
    quote_only = bool(parameters.get("symbol"))
    try:
        chunks = [] if quote_only else retriever.search_knowledge(question)
    except Exception as exc:
        log_event("retrieval_error", error_class=type(exc).__name__)
        chunks = []
        warnings.append("Knowledge retrieval is temporarily unavailable.")

    findings: list[str] = []
    citations: list[Citation] = []
    if chunks:
        prompt = build_evidence_prompt(
            role="investment",
            question=question,
            evidence={
                "chunks": [
                    {
                        "source_id": c.document_id,
                        "chunk_id": c.chunk_id,
                        "title": c.title,
                        "excerpt": c.excerpt,
                        "text": c.text,
                    }
                    for c in chunks
                ],
                "observations": [
                    {
                        "symbol": o.series_or_symbol,
                        "value": str(o.value),
                        "observed_at": o.observed_at,
                        "fixture": o.fixture,
                    }
                    for o in observations
                ],
            },
        )
        from app.prompts import load_prompt

        response = llm.complete(role="investment", system=load_prompt("investment"), user=prompt)
        if response.fixture:  # quotes every chunk word for word
            text, used, answer = response.text, chunks, None
        else:
            text, used, removed = ground_answer(response.text, chunks, observations, question)
            warnings.extend(removed)
            answer = text
        findings.append(text)
        citations.extend(Citation.model_validate(c.to_citation(answer=answer)) for c in used)
    elif quote_only:
        if not observations:
            findings.append(f"No quote is available for {symbol} right now.")
    else:
        findings.append(
            "The knowledge base does not contain sufficiently relevant "
            "investment education material for this question."
        )

    if observations:
        o = observations[0]
        label = (
            "labeled FIXTURE data for offline demonstration"
            if o.fixture
            else "provider data (may be delayed)"
        )
        findings.append(
            f"Observed quote for {o.series_or_symbol} ({o.provider}): "
            f"{o.value} {o.unit} as of {o.observed_at} ({label})."
        )

    status: AgentStatus = "error" if quote_only and not observations else "success"
    return AgentResult(
        agent_name="investment",
        status=status,
        findings=findings,
        citations=citations,
        data_observations=observations,
        warnings=warnings,
    )
