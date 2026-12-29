"""Sample data in place of an unavailable quote or news service.

This keeps a demonstration going when a free allowance runs out. It is never
silent: sample items stay marked ``fixture`` and carry a warning with the reason.
``MOCK_DATA_FALLBACK=false`` turns it off.
"""

from __future__ import annotations

from app.integrations.base import ProviderUnavailableError, RateLimitError, StockQuoteProvider
from app.integrations.news import NewsArticle, NewsProvider
from app.models.evidence import MarketObservation, PriceHistory
from app.observability.logging import log_event


def _warning(what: str, error: Exception) -> str:
    return f"Live {what} unavailable ({error}). SAMPLE data is shown instead; do not rely on it."


class FallbackQuotes:
    """``primary`` is None when no API key is set."""

    def __init__(self, primary: StockQuoteProvider | None, sample: StockQuoteProvider) -> None:
        self._primary = primary
        self._sample = sample

    @property
    def name(self) -> str:
        return (self._primary or self._sample).name

    @property
    def is_fixture(self) -> bool:
        return self._primary is None

    async def stock_quote(self, symbol: str) -> MarketObservation:
        try:
            if self._primary is None:
                raise ProviderUnavailableError("no API key is set")
            return await self._primary.stock_quote(symbol)
        except (ProviderUnavailableError, RateLimitError) as error:
            try:
                quote = await self._sample.stock_quote(symbol)
            except ProviderUnavailableError:
                raise error from None  # no sample for this symbol: give the real reason
            log_event("sample_data_used", provider="stock_quotes", error_class=type(error).__name__)
            return quote.model_copy(update={"warning": _warning("quotes are", error)})

    async def price_history(self, symbol: str) -> PriceHistory:
        try:
            if self._primary is None:
                raise ProviderUnavailableError("no API key is set")
            return await self._primary.price_history(symbol)
        except (ProviderUnavailableError, RateLimitError) as error:
            try:
                history = await self._sample.price_history(symbol)
            except ProviderUnavailableError:
                raise error from None
            log_event("sample_data_used", provider="stock_quotes", error_class=type(error).__name__)
            return history.model_copy(update={"warning": _warning("prices are", error)})


class FallbackNews:
    """``primary`` is None when no API key is set."""

    def __init__(self, primary: NewsProvider | None, sample: NewsProvider) -> None:
        self._primary = primary
        self._sample = sample

    @property
    def name(self) -> str:
        return (self._primary or self._sample).name

    @property
    def is_fixture(self) -> bool:
        return self._primary is None

    async def search_news(self, query: str, *, limit: int = 5) -> list[NewsArticle]:
        try:
            if self._primary is None:
                raise ProviderUnavailableError("no API key is set")
            return await self._primary.search_news(query, limit=limit)
        except (ProviderUnavailableError, RateLimitError) as error:
            log_event("sample_data_used", provider="news", error_class=type(error).__name__)
            warning = _warning("news is", error)
            articles = await self._sample.search_news(query, limit=limit)
            return [a.model_copy(update={"warning": warning}) for a in articles]
