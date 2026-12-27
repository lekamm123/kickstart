"""Market analysis specialist: fetches quotes and explains what the numbers mean."""

from __future__ import annotations

from typing import Any

from app.agents.knowledge import explain, retrieve
from app.integrations.base import ProviderUnavailableError, RateLimitError, StockQuoteProvider
from app.integrations.freshness import stale_warnings
from app.llm.provider import LLMProvider
from app.models.agent import AgentResult
from app.models.evidence import CalculationResult, MarketObservation
from app.observability.logging import log_event
from app.rag.retriever import KnowledgeRetriever
from app.tools.descriptions import describe_quote
from app.tools.market import quote_change
from app.tools.securities import find_tickers

MAX_SYMBOLS = 3  # the free Alpha Vantage plan allows 25 requests a day
_BACKGROUND = "How do I read a stock quote: price, previous close, percentage change and volume?"


def _symbols(question: str, parameters: dict[str, Any]) -> list[str]:
    planned = parameters.get("symbols") or parameters.get("symbol") or []
    planned = [planned] if isinstance(planned, str) else list(planned)
    # The model may answer with a company name: "Apple" becomes "AAPL".
    tickers = [t for raw in planned for t in (find_tickers(str(raw)) or [str(raw).upper()])]
    return list(dict.fromkeys(tickers or find_tickers(question)))


async def run_market(
    *,
    question: str,
    parameters: dict[str, Any],
    llm: LLMProvider,
    retriever: KnowledgeRetriever,
    stock_quotes: StockQuoteProvider,
) -> AgentResult:
    symbols = _symbols(question, parameters)
    if not symbols:
        return AgentResult(
            agent_name="market", status="partial", missing_inputs=["stock_or_fund_symbol"]
        )

    quotes: list[MarketObservation] = []
    changes: list[CalculationResult] = []
    findings: list[str] = []
    warnings: list[str] = []
    if len(symbols) > MAX_SYMBOLS:
        warnings.append(f"Only the first {MAX_SYMBOLS} symbols were looked up.")
    for symbol in symbols[:MAX_SYMBOLS]:
        try:
            quote = await stock_quotes.stock_quote(symbol)
        except (ProviderUnavailableError, RateLimitError) as exc:
            log_event("provider_error", provider="stock_quotes", error_class=type(exc).__name__)
            warnings.append(f"Quote for {symbol} unavailable ({exc}).")
            findings.append(f"No quote is available for {symbol} right now.")
            continue
        change = quote_change(quote)
        described = describe_quote(quote, change)
        # Notes count as evidence, so the model may repeat the figures in them.
        quotes.append(quote.model_copy(update={"notes": [*quote.notes, described]}))
        findings.append(described)
        if change:
            changes.append(change)
        if quote.warning:
            warnings.append(quote.warning)
        else:
            warnings.extend(stale_warnings([quote]))

    if not quotes:
        return AgentResult(
            agent_name="market", status="error", findings=findings, warnings=warnings
        )

    chunks, problems = await retrieve(retriever, _BACKGROUND)
    told = await explain(
        role="market",
        question=question,
        llm=llm,
        chunks=chunks[:1],
        observations=quotes,
        evidence={"quotes": findings},
        facts=findings,
    )
    return AgentResult(
        agent_name="market",
        status="success",
        findings=[*findings, told.text],
        calculations=changes,
        citations=told.citations,
        source_figures=told.figures,
        data_observations=quotes,
        warnings=[*warnings, *problems, *told.warnings],
    )
