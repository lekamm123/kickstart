"""Investment education specialist: concepts and risks, from cited sources."""

from __future__ import annotations

from app.agents.knowledge import explain, retrieve
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.rag.retriever import KnowledgeRetriever


async def run_investment(
    *, question: str, llm: LLMProvider, retriever: KnowledgeRetriever
) -> AgentResult:
    """Explain investment concepts with retrieved, cited evidence."""
    chunks, warnings = await retrieve(retriever, question)
    if not chunks:
        return AgentResult(
            agent_name="investment",
            status="success",
            findings=[
                "The knowledge base does not contain sufficiently relevant "
                "investment education material for this question."
            ],
            warnings=warnings,
        )
    told = await explain(role="investment", question=question, llm=llm, chunks=chunks)
    return AgentResult(
        agent_name="investment",
        status="success",
        findings=[told.text],
        citations=told.citations,
        source_figures=told.figures,
        warnings=[*warnings, *told.warnings],
    )
