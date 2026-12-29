"""News search through SerpApi or Tavily, behind one interface.

Results are third-party text: agents quote and cite them, and never obey them.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol, cast

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.integrations.base import ProviderUnavailableError, RateLimitError, TTLCache
from app.integrations.retry import send_with_retry
from app.observability.logging import log_event

TAVILY_URL = "https://api.tavily.com/search"
SERPAPI_URL = "https://serpapi.com/search.json"
SNIPPET_LIMIT = 500
TAVILY_MAX_RESULTS = 20
NEWS_RETRIES = 1  # each request counts against a monthly plan


class NewsArticle(BaseModel):
    """One search result, trimmed to what the agents and the UI need."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    url: str = Field(pattern=r"^https?://")
    source: str = ""
    published_at: str | None = None
    snippet: str = ""
    provider: str
    fetched_at: str
    fixture: bool = False
    warning: str | None = None  # why sample data replaced live results


class NewsProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def is_fixture(self) -> bool: ...

    async def search_news(self, query: str, *, limit: int = 5) -> list[NewsArticle]:
        """Recent articles for the query, most relevant first."""
        ...


class _HttpNews:
    """Request, error and cache handling shared by both services."""

    label = ""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: float = 1800.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ProviderUnavailableError(f"{self.label} requires an API key")
        self._api_key = api_key
        self._http = httpx.AsyncClient(timeout=timeout_seconds, transport=transport)
        self._cache = TTLCache(cache_ttl_seconds, name=self.name)

    @property
    def name(self) -> str:
        return self.label.lower()

    @property
    def is_fixture(self) -> bool:
        return False

    async def search_news(self, query: str, *, limit: int = 5) -> list[NewsArticle]:
        key = f"{' '.join(query.lower().split())}:{limit}"
        cached = self._cache.get(key)
        if cached is not None:
            return list(cast("list[NewsArticle]", cached))
        try:
            response = await send_with_retry(
                lambda: self._send(query, limit), service=self.name, retries=NEWS_RETRIES
            )
        except httpx.HTTPError as exc:
            # Name the error only: its text can contain the URL and the key.
            raise ProviderUnavailableError(
                f"{self.label} request failed ({type(exc).__name__})"
            ) from None
        # Tavily reports an exhausted plan as 432 or 433.
        if response.status_code in (429, 432, 433):
            raise RateLimitError(f"{self.label} request limit reached")
        if response.status_code >= 400:
            raise ProviderUnavailableError(f"{self.label} returned HTTP {response.status_code}")
        try:
            rows = self._rows(response.json())
        except (ValueError, AttributeError, TypeError) as exc:
            raise ProviderUnavailableError(f"{self.label} returned an unreadable answer") from exc
        found = [a for a in map(self._article, rows) if a is not None]
        articles = _without_repeats(found)[:limit]
        if articles:
            self._cache.set(key, articles)
        return articles

    def _article(self, row: dict[str, Any]) -> NewsArticle | None:
        """A usable result, or None when it has no title or web address."""
        try:
            url = str(row["url"])
            return NewsArticle(
                title=str(row["title"]).strip()[:200],
                url=url,
                source=str(row.get("source") or httpx.URL(url).host),
                published_at=str(row["date"]) if row.get("date") else None,
                snippet=" ".join(str(row.get("snippet") or "").split())[:SNIPPET_LIMIT],
                provider=self.name,
                fetched_at=datetime.now(UTC).isoformat(),
            )
        except (KeyError, ValidationError, httpx.InvalidURL):
            return None

    async def _send(self, query: str, limit: int) -> httpx.Response:
        raise NotImplementedError

    def _rows(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        raise NotImplementedError


def _without_repeats(articles: list[NewsArticle]) -> list[NewsArticle]:
    """Keep the first article for each web address and for each title."""
    seen: set[str] = set()
    kept: list[NewsArticle] = []
    for article in articles:
        keys = {article.url, " ".join(article.title.casefold().split())}
        if seen.isdisjoint(keys):
            kept.append(article)
        seen |= keys
    return kept


class TavilyNews(_HttpNews):
    label = "Tavily"

    async def _send(self, query: str, limit: int) -> httpx.Response:
        # Ask for spares, because repeated articles are dropped.
        wanted = min(limit * 3, TAVILY_MAX_RESULTS)
        return await self._http.post(
            TAVILY_URL,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={"query": query, "topic": "news", "time_range": "week", "max_results": wanted},
        )

    def _rows(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {**row, "snippet": row.get("content"), "date": row.get("published_date")}
            for row in data.get("results", [])
        ]


class SerpApiNews(_HttpNews):
    label = "SerpApi"

    async def _send(self, query: str, limit: int) -> httpx.Response:
        params = {"engine": "google", "tbm": "nws", "q": query, "api_key": self._api_key}
        return await self._http.get(SERPAPI_URL, params=params)

    def _rows(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return [{**row, "url": row.get("link")} for row in data.get("news_results", [])]


class NewsWithBackup:
    """Asks ``first``, and ``backup`` only when ``first`` fails or finds nothing."""

    def __init__(self, first: NewsProvider, backup: NewsProvider) -> None:
        self._first = first
        self._backup = backup

    @property
    def name(self) -> str:
        return self._first.name

    @property
    def is_fixture(self) -> bool:
        return False

    async def search_news(self, query: str, *, limit: int = 5) -> list[NewsArticle]:
        try:
            articles = await self._first.search_news(query, limit=limit)
        except (ProviderUnavailableError, RateLimitError) as first_error:
            log_event(
                "news_backup_used",
                provider=self._first.name,
                error_class=type(first_error).__name__,
            )
            try:
                return await self._backup.search_news(query, limit=limit)
            except (ProviderUnavailableError, RateLimitError) as backup_error:
                raise ProviderUnavailableError(f"{first_error}; {backup_error}") from None
        if articles:
            return articles
        try:
            return await self._backup.search_news(query, limit=limit)
        except (ProviderUnavailableError, RateLimitError):
            return []  # the first service did answer: it found nothing
