"""What every specialist agent has in common.

A specialist subclasses ``BaseAgent``, names itself and implements ``handle``. The base
class gives it its services, helpers for reading parameters, asking the model and
searching the knowledge base, and one place where runs are timed, logged and kept from
taking the whole answer down when something unexpected fails.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from app.agents.knowledge import Explanation, explain, retrieve
from app.agents.prompts_util import build_evidence_prompt
from app.errors import FinAssistError
from app.integrations.base import EconomicDataProvider, StockQuoteProvider
from app.integrations.news import NewsProvider
from app.llm.provider import LLMError, LLMProvider
from app.models.agent import AgentName, AgentResult, AgentStatus
from app.models.evidence import MarketObservation
from app.observability.logging import log_event
from app.prompts import load_prompt
from app.rag.retriever import KnowledgeRetriever, RetrievedChunk


@dataclass(frozen=True)
class AgentServices:
    """The outside services agents may use. They never enter the graph state."""

    llm: LLMProvider
    retriever: KnowledgeRetriever
    economic_data: EconomicDataProvider
    stock_quotes: StockQuoteProvider
    news: NewsProvider


@dataclass(frozen=True)
class AgentRequest:
    """What a specialist is asked to do. Personal details are already masked."""

    question: str
    parameters: dict[str, Any] = field(default_factory=dict)
    scenario_overrides: dict[str, Any] = field(default_factory=dict)
    holdings: list[dict[str, Any]] = field(default_factory=list)


class BaseAgent(ABC):
    """One specialist. Subclasses set ``name`` and implement ``handle``."""

    name: ClassVar[AgentName]

    def __init__(self, services: AgentServices) -> None:
        self.services = services

    @abstractmethod
    async def handle(self, request: AgentRequest) -> AgentResult:
        """The specialist's own work."""

    async def run(self, request: AgentRequest) -> AgentResult:
        """Run ``handle``. An unexpected failure costs only this agent's part of the answer.

        A missing language model and the app's own typed errors are passed on, because the
        chat service has a clear message for each of them.
        """
        started = time.monotonic()
        try:
            result = await self.handle(request)
        except (LLMError, FinAssistError):
            raise
        except Exception as exc:
            log_event("specialist_failed", agent=self.name, error_class=type(exc).__name__)
            failure = f"The {self.name.replace('_', ' and ')} part could not be completed."
            result = self.result("error", findings=[failure], warnings=[failure])
        log_event(
            "specialist_done",
            agent=self.name,
            status=result.status,
            calculations=len(result.calculations),
            citations=len(result.citations),
            latency_ms=round((time.monotonic() - started) * 1000, 1),
        )
        return result

    # ------------------------------------------------------- helpers for subclasses

    def result(self, status: AgentStatus, **fields: Any) -> AgentResult:
        return AgentResult(agent_name=self.name, status=status, **fields)

    async def phrase(self, question: str, evidence: dict[str, Any]) -> str:
        """The model's wording of a calculator's result."""
        prompt = build_evidence_prompt(role=self.name, question=question, evidence=evidence)
        response = await self.services.llm.complete(
            role=self.name, system=load_prompt(self.name), user=prompt
        )
        return response.text

    async def retrieve(self, query: str) -> tuple[list[RetrievedChunk], list[str]]:
        """Matching knowledge-base passages, and a warning when the search fails."""
        return await retrieve(self.services.retriever, query)

    async def explain(
        self,
        question: str,
        chunks: list[RetrievedChunk],
        *,
        observations: Sequence[MarketObservation] = (),
        evidence: dict[str, Any] | None = None,
        facts: Sequence[str] = (),
    ) -> Explanation:
        """An answer from the passages, with unsupported sentences removed."""
        return await explain(
            role=self.name,
            question=question,
            llm=self.services.llm,
            chunks=chunks,
            observations=observations,
            evidence=evidence,
            facts=facts,
        )

    async def answer_from_sources(
        self, question: str, *, nothing_found: str, closing: Sequence[str] = ()
    ) -> AgentResult:
        """The whole job of an agent that only explains what the articles say."""
        chunks, warnings = await self.retrieve(question)
        if not chunks:
            return self.result("success", findings=[nothing_found, *closing], warnings=warnings)
        told = await self.explain(question, chunks)
        return self.result(
            "success",
            findings=[told.text, *closing],
            citations=told.citations,
            source_figures=told.figures,
            warnings=[*warnings, *told.warnings],
        )


def amount(value: Any) -> Decimal | None:
    """A planned parameter as a number of zero or more, or None when it is unusable."""
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


def whole(value: Any) -> int | None:
    """A planned parameter as a whole number, or None when it is unusable."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
