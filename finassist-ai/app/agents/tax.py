"""Tax education specialist: account types and tax concepts, never tax advice."""

from __future__ import annotations

from app.agents.knowledge import explain, retrieve
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.rag.retriever import KnowledgeRetriever

NOT_ADVICE = (
    "This is general tax education, not tax advice. Rules and limits change and depend on your "
    "situation, so check irs.gov or ask a qualified tax professional."
)


async def run_tax(*, question: str, llm: LLMProvider, retriever: KnowledgeRetriever) -> AgentResult:
    chunks, warnings = await retrieve(retriever, question)
    if not chunks:
        return AgentResult(
            agent_name="tax",
            status="success",
            findings=[
                "The knowledge base does not contain enough information to answer this tax "
                "question.",
                NOT_ADVICE,
            ],
            warnings=warnings,
        )
    told = await explain(role="tax", question=question, llm=llm, chunks=chunks)
    return AgentResult(
        agent_name="tax",
        status="success",
        findings=[told.text, NOT_ADVICE],
        citations=told.citations,
        source_figures=told.figures,
        warnings=[*warnings, *told.warnings],
    )
