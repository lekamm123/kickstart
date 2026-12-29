"""News specialist: finds recent articles and summarizes them with their sources."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from app.agents.base import AgentRequest, BaseAgent
from app.integrations.base import ProviderUnavailableError, RateLimitError
from app.integrations.news import NewsArticle
from app.models.agent import AgentResult
from app.observability.logging import log_event
from app.rag.retriever import RetrievedChunk

MAX_ARTICLES = 5
_GENERAL_TOPIC = "stock market and personal finance"
_FILLER = re.compile(
    r"\b(?:please|summari[sz]e|give|show|tell|get|find|me|what(?:'s| is| are| were)?|the|a|an|is|"
    r"are|any|there|can|you|do|does|latest|recent|current|todays?|today's|this|week's|week|"
    r"financial|finance|news|headlines?|stor(?:y|ies)|articles?|happening|going|on|in|about|of|"
    r"for|with|and|i|my)\b",
    re.IGNORECASE,
)


def news_topic(question: str, parameters: dict[str, Any]) -> str:
    """A short search phrase. The user's full question is not sent to the news service."""
    topic = str(parameters.get("topic") or "") or _FILLER.sub(" ", question)
    words = re.findall(r"[\w&'-]+", re.sub(r"\[REDACTED[^\]]*\]", " ", topic))
    return " ".join(words[:8]) or _GENERAL_TOPIC


def _as_chunk(number: int, article: NewsArticle) -> RetrievedChunk:
    """Articles are cited like knowledge-base passages, as [news-1], [news-2]..."""
    text = article.snippet or article.title
    return RetrievedChunk(
        chunk_id=hashlib.sha256(article.url.encode()).hexdigest()[:24],
        document_id=f"news-{number}",
        score=1.0,
        title=article.title,
        source_url=article.url,
        source_type="news",
        topic="news",
        effective_date=article.published_at,
        retrieved_at=article.fetched_at,
        text=f"{text} (Published: {article.published_at or 'date not given'}; "
        f"source: {article.source})",
        excerpt=text,
    )


class NewsAgent(BaseAgent):
    name = "news"

    async def handle(self, request: AgentRequest) -> AgentResult:
        question, parameters = request.question, request.parameters
        topic = news_topic(question, parameters)
        try:
            articles = await self.services.news.search_news(topic, limit=MAX_ARTICLES)
        except (ProviderUnavailableError, RateLimitError) as exc:
            log_event("provider_error", provider="news", error_class=type(exc).__name__)
            return self.result(
                "error",
                findings=["News search is not available right now."],
                warnings=[f"News search unavailable ({exc})."],
            )
        if not articles:
            return self.result(
                "partial",
                findings=[f"No recent news was found for: {topic}."],
            )

        chunks = [_as_chunk(n, a) for n, a in enumerate(articles, start=1)]
        told = await self.explain(question, chunks)
        warnings = list(dict.fromkeys(a.warning for a in articles if a.warning))
        return self.result(
            "success",
            findings=[told.text],
            citations=told.citations,
            source_figures=told.figures,
            warnings=[*warnings, *told.warnings],
        )
