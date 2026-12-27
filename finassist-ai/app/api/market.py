"""Quotes, economic indicators and news without a chat turn (Markets tab)."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict

from app.api.chat import _container
from app.dependencies import AppContainer
from app.errors import ProviderUnavailable, RateLimited
from app.integrations.base import ProviderUnavailableError, RateLimitError
from app.integrations.news import NewsArticle
from app.models.evidence import CalculationResult, MarketObservation
from app.tools.descriptions import describe_quote
from app.tools.market import quote_change

router = APIRouter(prefix="/market", tags=["market"])

INDICATORS = ("UNRATE", "CPIAUCSL", "FEDFUNDS", "DGS10", "A191RL1Q225SBEA")


class QuoteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: MarketObservation
    change: CalculationResult | None
    explanation: str


class IndicatorsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    indicators: list[MarketObservation]
    unavailable: list[str]


@router.get("/quotes/{symbol}", response_model=QuoteResponse)
async def get_quote(
    symbol: Annotated[str, Path(pattern=r"^[A-Za-z][A-Za-z0-9.\-]{0,9}$")],
    container: AppContainer = Depends(_container),
) -> QuoteResponse:
    try:
        quote = await container.stock_quotes.stock_quote(symbol.upper())
    except RateLimitError as exc:
        raise RateLimited(str(exc), retry_after_seconds=exc.retry_after_seconds) from exc
    except ProviderUnavailableError as exc:
        raise ProviderUnavailable(f"No quote for {symbol.upper()}: {exc}") from exc
    change = quote_change(quote)
    return QuoteResponse(quote=quote, change=change, explanation=describe_quote(quote, change))


@router.get("/indicators", response_model=IndicatorsResponse)
async def get_indicators(container: AppContainer = Depends(_container)) -> IndicatorsResponse:
    """The latest value of each headline series. One failure does not hide the others."""
    results = await asyncio.gather(
        *(container.economic_data.economic_series(series) for series in INDICATORS),
        return_exceptions=True,
    )
    found: list[MarketObservation] = []
    unavailable: list[str] = []
    for series, result in zip(INDICATORS, results, strict=True):
        if isinstance(result, BaseException):
            if not isinstance(result, (ProviderUnavailableError, RateLimitError)):
                raise result
            unavailable.append(series)
        elif result:
            found.append(result[0])
        else:
            unavailable.append(series)
    return IndicatorsResponse(indicators=found, unavailable=unavailable)


@router.get("/news", response_model=list[NewsArticle])
async def get_news(
    topic: Annotated[str, Query(min_length=2, max_length=100)] = "stock market",
    container: AppContainer = Depends(_container),
) -> list[NewsArticle]:
    try:
        return await container.news.search_news(topic, limit=5)
    except RateLimitError as exc:
        raise RateLimited(str(exc), retry_after_seconds=exc.retry_after_seconds) from exc
    except ProviderUnavailableError as exc:
        raise ProviderUnavailable(f"News search is unavailable: {exc}") from exc
