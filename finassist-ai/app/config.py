"""Application configuration.

All runtime settings come from environment variables (12-factor style).
Provider combinations are validated at startup so that:
- ``demo`` mode never silently calls a paid service, and
- ``live`` mode never silently falls back to fixtures. Quotes and news may show
  sample data when a service fails, always with a warning.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Mode = Literal["demo", "live"]
LlmProviderName = Literal["fixture", "openai"]
EmbeddingProviderName = Literal["fixture", "sentence-transformers", "openai"]
VectorStoreName = Literal["faiss", "qdrant"]
RepositoryBackendName = Literal["memory"]


class Settings(BaseSettings):
    """Validated application settings (see .env.example for documentation)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_env: Literal["development", "test", "production"] = "development"
    app_mode: Mode = "demo"
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_base_url: str = "http://127.0.0.1:8000"

    # LLM
    llm_provider: LlmProviderName = "fixture"
    openai_api_key: str = ""
    openai_model: str = ""
    openai_base_url: str = ""
    # Reasoning models (GPT-5 and later) only; empty = the model's own default
    openai_reasoning_effort: Literal["", "none", "low", "medium", "high", "xhigh"] = ""

    # Embeddings
    embedding_provider: EmbeddingProviderName = "fixture"
    embedding_model: str = ""
    fixture_embedding_dim: int = Field(default=1024, ge=32, le=4096)

    # Vector store (qdrant with an empty URL runs in-process)
    vector_store: VectorStoreName = "faiss"
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_collection: str = "finance_knowledge_v1"

    # External data providers
    fred_api_key: str = ""
    alpha_vantage_api_key: str = ""
    tavily_api_key: str = ""
    serpapi_api_key: str = ""
    # Live quotes and news only: show labeled sample data when a service fails
    mock_data_fallback: bool = True

    # Persistence
    database_url: str = ""
    repository_backend: RepositoryBackendName = "memory"

    # Observability
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Safety limits
    max_graph_steps: int = Field(default=16, ge=4, le=64)
    external_api_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    external_cache_ttl_seconds: float = Field(default=1800.0, ge=0, le=86_400)
    max_csv_rows: int = Field(default=1000, ge=10)
    # 0 turns a limit off
    rate_limit_per_minute: int = Field(default=60, ge=0)
    max_concurrent_chats: int = Field(default=4, ge=0)

    @model_validator(mode="after")
    def validate_provider_combinations(self) -> Settings:
        """Demo mode must be fully offline; live mode must have real credentials."""
        if self.app_mode == "demo":
            if self.llm_provider == "openai":
                raise ValueError("demo mode requires LLM_PROVIDER=fixture")
            if self.embedding_provider == "openai":
                raise ValueError("demo mode requires EMBEDDING_PROVIDER=fixture")
        else:  # live
            if self.llm_provider == "openai" and not self.openai_api_key:
                raise ValueError("live mode with LLM_PROVIDER=openai requires OPENAI_API_KEY")
            if self.llm_provider == "fixture":
                # Allowed for evaluation runs, but flagged clearly in readiness.
                pass
            if self.embedding_provider == "openai" and not self.openai_api_key:
                raise ValueError("live mode with EMBEDDING_PROVIDER=openai requires OPENAI_API_KEY")
        return self

    @property
    def llm_is_live(self) -> bool:
        return self.llm_provider == "openai" and self.app_mode == "live"

    @property
    def embeddings_are_live(self) -> bool:
        return self.embedding_provider == "openai" and self.app_mode == "live"


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (override in tests with a fresh instance)."""
    return Settings()
