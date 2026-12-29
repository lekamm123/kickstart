"""Composition root (dependency injection).

All cross-cutting services are constructed from validated Settings here.
Mode rules (enforced by Settings too):
- demo mode: fixture LLM + fixture embeddings + fixture FRED/AV adapters.
- live mode: real adapters for every provider that has credentials; a
  provider without credentials stays on its fixture ONLY when explicitly
  allowed (APP_MODE=demo). Live mode never silently falls back (Settings
  validates LLM/embeddings; market data raises typed errors if unconfigured).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import Settings, get_settings
from app.integrations.alpha_vantage import AlphaVantageAdapter
from app.integrations.base import EconomicDataProvider, StockQuoteProvider
from app.integrations.fallback import FallbackNews, FallbackQuotes
from app.integrations.fixtures import (
    AlphaVantageFixtureAdapter,
    FredFixtureAdapter,
    NewsFixtureAdapter,
)
from app.integrations.fred import FredAdapter
from app.integrations.news import (
    NewsArticle,
    NewsProvider,
    NewsWithBackup,
    SerpApiNews,
    TavilyNews,
)
from app.llm.factory import create_llm
from app.llm.provider import LLMProvider
from app.models.evidence import MarketObservation, PriceHistory
from app.rag.embeddings import (
    EmbeddingProvider,
    FixtureEmbeddings,
    MiniLMEmbeddings,
    OpenAIEmbeddings,
)
from app.rag.faiss_store import FaissVectorStore
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import VectorIndex, VectorStore
from app.repositories.interfaces import (
    ChatMessageRepository,
    ProfileRepository,
    SessionRepository,
)
from app.repositories.memory import (
    InMemoryChatMessageRepository,
    InMemoryProfileRepository,
    InMemorySessionRepository,
)


@dataclass
class AppContainer:
    """All runtime services in one injectable bundle."""

    settings: Settings
    llm: LLMProvider
    embeddings: EmbeddingProvider
    vector_store: VectorIndex
    retriever: KnowledgeRetriever
    economic_data: EconomicDataProvider
    stock_quotes: StockQuoteProvider
    news: NewsProvider
    profiles: ProfileRepository
    sessions: SessionRepository
    chat_history: ChatMessageRepository
    extra: dict[str, object] = field(default_factory=dict)

    @property
    def mode(self) -> str:
        return self.settings.app_mode

    def provider_status(self) -> dict[str, object]:
        """Readiness/health view: which providers are live vs fixture."""
        return {
            "llm": {
                "provider": self.llm.name,
                "fixture": getattr(self.llm, "complete", None) is not None
                and self.llm.name == "fixture",
            },
            "embeddings": {
                "model": self.embeddings.model_name,
                "fixture": self.embeddings.is_fixture,
            },
            "economic_data": {
                "provider": self.economic_data.name,
                "fixture": self.economic_data.is_fixture,
            },
            "stock_quotes": {
                "provider": self.stock_quotes.name,
                "fixture": self.stock_quotes.is_fixture,
            },
            "news": {"provider": self.news.name, "fixture": self.news.is_fixture},
            "vector_store": {"provider": self.vector_store.name},
        }


def create_embeddings_provider(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "fixture":
        return FixtureEmbeddings(dim=settings.fixture_embedding_dim)
    if settings.embedding_provider == "sentence-transformers":
        return MiniLMEmbeddings()
    # openai (live mode; Settings validated the key)
    return OpenAIEmbeddings(
        api_key=settings.openai_api_key,
        model=settings.embedding_model,
        base_url=settings.openai_base_url or None,
    )


def create_economic_provider(settings: Settings) -> EconomicDataProvider:
    if settings.app_mode == "demo":
        return FredFixtureAdapter()
    # live mode: require a key (no silent fallback)
    if not settings.fred_api_key:
        # Explicit degradation: live mode without FRED key -> typed errors at
        # call time, surfaced as a clear unavailable warning (spec 8.1).
        return _UnavailableEconomicAdapter("FRED_API_KEY missing in live mode")
    return FredAdapter(
        api_key=settings.fred_api_key,
        timeout_seconds=settings.external_api_timeout_seconds,
        cache_ttl_seconds=settings.external_cache_ttl_seconds,
    )


def create_quote_provider(settings: Settings) -> StockQuoteProvider:
    if settings.app_mode == "demo":
        return AlphaVantageFixtureAdapter()
    live: StockQuoteProvider | None = None
    if settings.alpha_vantage_api_key:
        live = AlphaVantageAdapter(
            api_key=settings.alpha_vantage_api_key,
            timeout_seconds=settings.external_api_timeout_seconds,
            cache_ttl_seconds=settings.external_cache_ttl_seconds,
        )
    if settings.mock_data_fallback:
        return FallbackQuotes(live, AlphaVantageFixtureAdapter())
    return live or _UnavailableQuoteAdapter("ALPHA_VANTAGE_API_KEY missing in live mode")


def create_news_provider(settings: Settings) -> NewsProvider:
    """SerpApi first, with Tavily as the backup; either works alone."""
    if settings.app_mode == "demo":
        return NewsFixtureAdapter()
    timeout = settings.external_api_timeout_seconds
    ttl = settings.external_cache_ttl_seconds
    services: list[NewsProvider] = []
    if key := settings.serpapi_api_key:
        services.append(SerpApiNews(api_key=key, timeout_seconds=timeout, cache_ttl_seconds=ttl))
    if key := settings.tavily_api_key:
        services.append(TavilyNews(api_key=key, timeout_seconds=timeout, cache_ttl_seconds=ttl))
    live: NewsProvider | None = None
    if services:
        live = services[0] if len(services) == 1 else NewsWithBackup(*services)
    if settings.mock_data_fallback:
        return FallbackNews(live, NewsFixtureAdapter())
    return live or _UnavailableNews()


def create_vector_store(settings: Settings) -> VectorIndex:
    if settings.vector_store == "faiss":
        return FaissVectorStore(base_collection=settings.qdrant_collection)
    return VectorStore(
        base_collection=settings.qdrant_collection,
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
    )


class _UnavailableEconomicAdapter:
    """Live-mode placeholder that raises typed errors instead of faking data."""

    def __init__(self, reason: str) -> None:
        self._reason = reason

    @property
    def name(self) -> str:
        return "unavailable"

    @property
    def is_fixture(self) -> bool:
        return False

    async def economic_series(self, series_id: str, *, limit: int = 1) -> list[MarketObservation]:
        from app.integrations.base import ProviderUnavailableError

        raise ProviderUnavailableError(self._reason)


class _UnavailableQuoteAdapter:
    def __init__(self, reason: str) -> None:
        self._reason = reason

    @property
    def name(self) -> str:
        return "unavailable"

    @property
    def is_fixture(self) -> bool:
        return False

    async def stock_quote(self, symbol: str) -> MarketObservation:
        from app.integrations.base import ProviderUnavailableError

        raise ProviderUnavailableError(self._reason)

    async def price_history(self, symbol: str) -> PriceHistory:
        from app.integrations.base import ProviderUnavailableError

        raise ProviderUnavailableError(self._reason)


class _UnavailableNews:
    name = "unavailable"
    is_fixture = False

    async def search_news(self, query: str, *, limit: int = 5) -> list[NewsArticle]:
        from app.integrations.base import ProviderUnavailableError

        raise ProviderUnavailableError("no TAVILY_API_KEY or SERPAPI_API_KEY is set")


def build_container(settings: Settings | None = None) -> AppContainer:
    """Build the full service container from settings (fresh each call)."""
    s = settings or get_settings()
    embeddings = create_embeddings_provider(s)
    store = create_vector_store(s)
    retriever = KnowledgeRetriever(store=store, embeddings=embeddings)
    return AppContainer(
        settings=s,
        llm=create_llm(s),
        embeddings=embeddings,
        vector_store=store,
        retriever=retriever,
        economic_data=create_economic_provider(s),
        stock_quotes=create_quote_provider(s),
        news=create_news_provider(s),
        profiles=InMemoryProfileRepository(),
        sessions=InMemorySessionRepository(),
        chat_history=InMemoryChatMessageRepository(),
    )


_container: AppContainer | None = None


def get_container() -> AppContainer:
    """Process-wide container (demo default). Tests call build_container()."""
    global _container
    if _container is None:
        _container = build_container()
    return _container


def reset_container() -> None:
    """Test helper: drop the cached container."""
    global _container
    _container = None
