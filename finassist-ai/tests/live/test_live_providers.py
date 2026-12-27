"""Opt-in checks against the real providers: ``make test-live``.

Each test skips when its key is missing. The OpenAI test makes about three
billed calls; the other two use free keys.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

import pytest
from app.config import Settings
from app.dependencies import build_container, create_economic_provider, create_quote_provider
from app.models.chat import ChatRequest
from app.observability.logging import metrics
from app.rag.ingest import ingest_manifest
from app.services.chat_service import ChatService

pytestmark = pytest.mark.live


def _settings(live_env: dict[str, str], *required: str) -> Settings:
    missing = [name for name in required if not live_env.get(name)]
    if missing:
        pytest.skip(f"not configured: {', '.join(missing)}")
    values = {name.lower(): live_env[name] for name in required}
    if base_url := live_env.get("OPENAI_BASE_URL"):
        values["openai_base_url"] = base_url
    return Settings(app_mode="live", **values)


def _check_observation(observation) -> None:
    assert observation.fixture is False
    assert observation.value > 0
    assert date.fromisoformat(observation.observed_at) <= date.today()


def test_fred_returns_a_current_dated_figure(live_env):
    provider = create_economic_provider(_settings(live_env, "FRED_API_KEY"))
    observation = asyncio.run(provider.economic_series("UNRATE"))[0]
    _check_observation(observation)
    assert observation.stale is False
    assert observation.unit == "Percent"


def test_alpha_vantage_returns_a_dated_quote(live_env):
    provider = create_quote_provider(_settings(live_env, "ALPHA_VANTAGE_API_KEY"))
    _check_observation(asyncio.run(provider.stock_quote("SPY")))


def test_openai_answers_with_sources_and_reports_tokens(live_env):
    settings = _settings(live_env, "OPENAI_API_KEY", "OPENAI_MODEL")
    container = build_container(settings.model_copy(update={"llm_provider": "openai"}))
    ingest_manifest(
        Path("data/sources.yaml"), store=container.vector_store, embeddings=container.embeddings
    )
    before = metrics.snapshot()["llm"].get("input_tokens", 0)
    response = asyncio.run(
        ChatService(container).handle(
            ChatRequest(question="What is the difference between an ETF and a mutual fund?")
        )
    )
    assert response.status == "success"
    assert "etf-vs-mutual-fund" in {c.source_id for c in response.citations}
    assert "EVIDENCE_JSON" not in response.answer
    assert metrics.snapshot()["llm"]["input_tokens"] > before
