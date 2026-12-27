"""Health/readiness endpoints (spec 10).

`/api/v1/health/ready` reports the truth: which providers are live vs
fixture, whether the knowledge base has content, and aggregate metrics. It
reports degraded states accurately rather than claiming full readiness.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from fastapi import APIRouter, Response, status

from app.dependencies import AppContainer
from app.observability.logging import metrics


def build_health_router(get_container: Callable[[], AppContainer]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/health", tags=["health"])

    @router.get("/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/ready")
    async def ready(response: Response) -> dict[str, object]:
        c = get_container()
        kb_count = await asyncio.to_thread(
            c.vector_store.count,
            embedding_model=c.embeddings.model_name,
            dim=c.embeddings.dimension,
        )
        providers = c.provider_status()
        knowledge_ready = kb_count > 0
        # Degraded (still 200, accurately labeled): knowledge base empty OR
        # fixture providers while the app claims live mode.
        degraded = (not knowledge_ready) or (
            c.settings.app_mode == "live"
            and any(entry.get("fixture") for entry in providers.values() if isinstance(entry, dict))
        )
        if degraded:
            response.status_code = status.HTTP_200_OK  # available, degraded
        return {
            "status": "degraded" if degraded else "ready",
            "mode": c.settings.app_mode,
            "knowledge_base_chunks": kb_count,
            "providers": providers,
            "metrics": metrics.snapshot(),
        }

    return router
