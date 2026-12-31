"""Steps shared by every agent that explains something from retrieved sources."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple

from app.agents.llm_text import ground_answer
from app.agents.prompts_util import build_evidence_prompt
from app.guardrails.numbers import figures
from app.llm.provider import LLMProvider
from app.models.evidence import Citation, MarketObservation
from app.observability.logging import log_event
from app.prompts import load_prompt
from app.rag.comparisons import comparison_table
from app.rag.retriever import KnowledgeRetriever, RetrievedChunk


class Explanation(NamedTuple):
    text: str
    citations: list[Citation]
    warnings: list[str]
    figures: list[str]  # dollar amounts in the cited passages


async def retrieve(
    retriever: KnowledgeRetriever, query: str
) -> tuple[list[RetrievedChunk], list[str]]:
    """Matching passages. A search failure becomes a warning, not an error."""
    try:
        return await retriever.asearch(query), []
    except Exception as exc:
        log_event("retrieval_error", error_class=type(exc).__name__)
        return [], ["Knowledge retrieval is temporarily unavailable."]


async def explain(
    *,
    role: str,
    question: str,
    llm: LLMProvider,
    chunks: list[RetrievedChunk],
    observations: Sequence[MarketObservation] = (),
    evidence: dict[str, Any] | None = None,
    facts: Sequence[str] = (),
) -> Explanation:
    """Ask the model to explain the evidence, then remove what it does not support.

    ``facts`` are extra texts, such as a calculator's description, whose figures the
    model may repeat.
    """
    evidence = dict(evidence or {})
    if compared := comparison_table(question, {c.document_id for c in chunks}):
        table, articles = compared
        evidence["comparison"] = {"table": table, "source_ids": articles}
        facts = [*facts, table]
    prompt = build_evidence_prompt(
        role=role,
        question=question,
        evidence={
            **evidence,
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
                    "series_or_symbol": o.series_or_symbol,
                    "value": str(o.value),
                    "unit": o.unit,
                    "observed_at": o.observed_at,
                    "provider": o.provider,
                    "fixture": o.fixture,
                    "source_url": o.source_url,
                    "notes": o.notes,
                }
                for o in observations
            ],
        },
    )
    response = await llm.complete(role=role, system=load_prompt(role), user=prompt)
    if response.fixture:  # uses every passage it is given
        citations = [Citation.model_validate(c.to_citation()) for c in chunks]
        return Explanation(response.text, citations, [], _dollar_figures(chunks))
    text, used, removed = ground_answer(response.text, chunks, observations, question, facts)
    citations = [Citation.model_validate(c.to_citation(answer=text)) for c in used]
    return Explanation(text, citations, removed, _dollar_figures(used))


def _dollar_figures(chunks: list[RetrievedChunk]) -> list[str]:
    found = (f for c in chunks for f in figures(f"{c.title}\n{c.text}") if f.is_money)
    return list(dict.fromkeys(str(f.value) for f in found))
