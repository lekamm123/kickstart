"""Financial research specialist (spec 5): grounded answers + market data.

Answers educational questions from retrieved knowledge-base chunks and, when
the task requires it, attaches economic observations from the configured
provider. Citations are built from the chunks actually retrieved; the
output guardrail later verifies every citation id (FR-08).
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.llm_text import resolve_citations
from app.agents.prompts_util import build_evidence_prompt
from app.integrations.base import EconomicDataProvider, ProviderUnavailableError, RateLimitError
from app.integrations.freshness import stale_warnings
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult, AgentStatus
from app.models.evidence import Citation, MarketObservation
from app.observability.logging import log_event
from app.rag.retriever import KnowledgeRetriever

# FRED series resolution for natural-language economic questions (US focus).
_SERIES_HINTS: list[tuple[str, str]] = [
    (r"unemploy", "UNRATE"),
    (r"cpi|inflation|consumer price", "CPIAUCSL"),
    (r"fed funds|federal funds|interest rate", "FEDFUNDS"),
    (r"treasury|10[- ]year|bond yield", "DGS10"),
    (r"gdp|economic growth", "GDPC1"),
]


def resolve_series_id(question: str) -> str | None:
    q = question.lower()
    for pattern, series in _SERIES_HINTS:
        if re.search(pattern, q):
            return series
    return None


def run_research(
    *,
    question: str,
    parameters: dict[str, Any],
    profile: dict[str, Any],
    llm: LLMProvider,
    retriever: KnowledgeRetriever,
    economic_data: EconomicDataProvider,
) -> AgentResult:
    """Retrieve, optionally fetch data, and answer grounded."""
    warnings: list[str] = []
    observations: list[MarketObservation] = []
    citations: list[Citation] = []
    findings: list[str] = []

    # --- optional market data leg
    use_data = bool(parameters.get("use_market_data"))
    series_id = resolve_series_id(question) if use_data else None
    if use_data and series_id is None:
        warnings.append(
            "The question requests economic data but no supported series could be "
            "identified; answered educationally instead."
        )
    if use_data and series_id is not None:
        try:
            obs = economic_data.economic_series(series_id, limit=1)
            if obs:
                observations.extend(obs)
                warnings.extend(stale_warnings(obs))
            else:
                warnings.append(f"No observations returned for series {series_id}.")
        except (ProviderUnavailableError, RateLimitError) as exc:
            log_event("provider_error", provider="economic_data", error_class=type(exc).__name__)
            warnings.append(
                f"Economic data provider unavailable ({exc}); showing educational "
                "information without a current observation."
            )

    # --- retrieval leg
    try:
        chunks = retriever.search_knowledge(question)
    except Exception as exc:
        log_event("retrieval_error", error_class=type(exc).__name__)
        chunks = []
        warnings.append("Knowledge retrieval is temporarily unavailable.")

    if chunks:
        prompt = build_evidence_prompt(
            role="research",
            question=question,
            evidence={
                "chunks": [
                    {
                        "source_id": c.document_id,
                        "chunk_id": c.chunk_id,
                        "title": c.title,
                        "url": c.source_url,
                        "effective_date": c.effective_date,
                        "excerpt": c.excerpt,
                        "text": c.text,
                    }
                    for c in chunks
                ],
                "observations": [
                    {
                        "series": o.series_or_symbol,
                        "value": str(o.value),
                        "unit": o.unit,
                        "observed_at": o.observed_at,
                        "provider": o.provider,
                        "fixture": o.fixture,
                        "source_url": o.source_url,
                    }
                    for o in observations
                ],
            },
        )
        from app.prompts import load_prompt

        response = llm.complete(role="research", system=load_prompt("research"), user=prompt)
        text, cited = resolve_citations(response.text, chunks)
        findings.append(text)
        # Fixture answers draw on every chunk; live answers name what they used.
        used = chunks if response.fixture else cited
        answer = None if response.fixture else text
        citations.extend(Citation.model_validate(c.to_citation(answer=answer)) for c in used)
    else:
        findings.append(
            "The knowledge base does not contain sufficiently relevant "
            "information to answer this question."
        )

    # --- market data in findings (with provenance + fixture labeling)
    if observations:
        o = observations[0]
        label = (
            "labeled FIXTURE data for offline demonstration" if o.fixture else "live provider data"
        )
        # The figure answers the question, so it goes before the background reading.
        data_findings = [
            f"Most recent observation for series {o.series_or_symbol} "
            f"({o.provider}): {o.value} {o.unit}, as of {o.observed_at} "
            f"({label}). Source: {o.source_url}.",
            *o.notes,
        ]
        findings = data_findings + findings

    status: AgentStatus = "success" if findings else "partial"
    return AgentResult(
        agent_name="research",
        status=status,
        findings=findings,
        citations=citations,
        data_observations=observations,
        warnings=warnings,
    )
