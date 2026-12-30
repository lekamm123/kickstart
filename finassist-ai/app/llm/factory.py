"""Provider factory: settings -> LLMProvider instance.

Demo mode pins the fixture provider (validated in Settings); live mode builds
the real OpenAI adapter. There is never a silent fallback between them.
"""

from __future__ import annotations

from functools import lru_cache

from app.config import Settings
from app.llm.fixture import FixtureLLM
from app.llm.observed import ObservedLLM
from app.llm.openai_provider import OpenAILLM
from app.llm.provider import LLMProvider


def create_llm(settings: Settings) -> LLMProvider:
    """Build the configured provider. Raises LLMError on bad configuration."""
    if settings.llm_provider == "fixture":
        return ObservedLLM(FixtureLLM())
    if settings.llm_provider == "openai":
        # Only reachable in live mode (Settings validator enforces the key).
        return ObservedLLM(
            OpenAILLM(
                api_key=settings.openai_api_key,
                model=settings.openai_model,
                base_url=settings.openai_base_url or None,
                reasoning_effort=settings.openai_reasoning_effort or None,
            )
        )
    raise ValueError(f"unknown llm_provider: {settings.llm_provider}")


@lru_cache
def _cached_llm() -> LLMProvider:
    from app.config import get_settings

    return create_llm(get_settings())


def get_llm() -> LLMProvider:
    """Process-wide cached provider (rebuilt automatically in tests that
    construct fresh Settings instances via create_llm)."""
    return _cached_llm()
