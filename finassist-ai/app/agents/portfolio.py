"""Portfolio analysis specialist: diversification and risk of the user's holdings."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.agents.knowledge import explain, retrieve
from app.errors import AppValidationError
from app.integrations.base import ProviderUnavailableError, RateLimitError, StockQuoteProvider
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult, MarketObservation
from app.observability.logging import log_event
from app.rag.retriever import KnowledgeRetriever
from app.tools.descriptions import describe_portfolio
from app.tools.portfolio import Holding, PortfolioAnalysis, analyze_portfolio, parse_portfolio_text

_BACKGROUND = "How do diversification and concentration in a single company affect portfolio risk?"


async def price_holdings(
    holdings: list[Holding], stock_quotes: StockQuoteProvider
) -> tuple[list[Holding], list[MarketObservation], list[str]]:
    """Look up a price for each holding given only as a number of shares.

    Returns the holdings, the quotes used and the symbols that have no price.
    """
    quotes: dict[str, MarketObservation] = {}
    missing: list[str] = []
    priced: list[Holding] = []
    for holding in holdings:
        symbol = holding.symbol
        if holding.needs_price and symbol not in quotes and symbol not in missing:
            try:
                quotes[symbol] = await stock_quotes.stock_quote(symbol)
            except (ProviderUnavailableError, RateLimitError) as exc:
                log_event("provider_error", provider="stock_quotes", error_class=type(exc).__name__)
                missing.append(symbol)
        if holding.needs_price and symbol in quotes:
            holding = holding.model_copy(update={"price": quotes[symbol].value})
        priced.append(holding)
    return priced, list(quotes.values()), missing


def portfolio_calculation(
    holdings: list[Holding], analysis: PortfolioAnalysis
) -> CalculationResult:
    """The analysis as typed evidence. Warnings are reported separately."""
    return CalculationResult(
        calculation_id=f"calc-{uuid4().hex[:12]}",
        tool_name="portfolio_analysis",
        validated_inputs={
            "holdings": [h.model_dump(mode="json", exclude_none=True) for h in holdings]
        },
        outputs=analysis.model_dump(mode="json", exclude={"warnings", "assumptions"}),
        units={"total_value": "USD", "weights": "percent"},
        assumptions=analysis.assumptions,
    )


async def run_portfolio(
    *,
    question: str,
    holdings: list[dict[str, Any]],
    llm: LLMProvider,
    retriever: KnowledgeRetriever,
    stock_quotes: StockQuoteProvider,
) -> AgentResult:
    """Analyze holdings from the question, or else the ones sent with it."""
    given = parse_portfolio_text(question) or [Holding.model_validate(h) for h in holdings]
    if not given:
        return AgentResult(
            agent_name="portfolio",
            status="partial",
            missing_inputs=["your_holdings (upload them in the Portfolio tab, or list them)"],
        )

    priced, quotes, unpriced = await price_holdings(given, stock_quotes)
    warnings = list(dict.fromkeys(q.warning for q in quotes if q.warning))
    if unpriced:
        return AgentResult(
            agent_name="portfolio",
            status="partial",
            data_observations=quotes,
            warnings=warnings,
            missing_inputs=[f"current_value_of_{symbol}" for symbol in unpriced],
        )
    try:
        analysis = analyze_portfolio(priced)
    except AppValidationError as exc:
        return AgentResult(agent_name="portfolio", status="error", warnings=[exc.message])

    calculation = portfolio_calculation(priced, analysis)
    summary = describe_portfolio(calculation.outputs)
    chunks, problems = await retrieve(retriever, _BACKGROUND)
    told = await explain(
        role="portfolio",
        question=question,
        llm=llm,
        chunks=chunks[:2],
        evidence={"analysis": calculation.outputs, "summary": summary},
        facts=[summary, *map(str, _numbers(calculation.outputs)), *analysis.assumptions],
    )
    return AgentResult(
        agent_name="portfolio",
        status="success",
        findings=[told.text],
        calculations=[calculation],
        citations=told.citations,
        source_figures=told.figures,
        data_observations=quotes,
        warnings=[*warnings, *analysis.warnings, *problems, *told.warnings],
    )


def _numbers(value: Any) -> list[Any]:
    """Every leaf of the tool's output, so the model may quote any of its figures."""
    if isinstance(value, dict):
        return [leaf for v in value.values() for leaf in _numbers(v)]
    if isinstance(value, list):
        return [leaf for v in value for leaf in _numbers(v)]
    return [value]
