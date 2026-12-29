"""FastAPI application factory and error mapping (spec 10).

Error contract:
- 422 validation, 404 unknown/unowned, 503 provider unavailable, 429 rate
  limited, 500 unexpected (no internal details). Every error carries a
  request id and stable ``code``.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.api.limits import install_request_limits
from app.config import Settings, get_settings
from app.dependencies import AppContainer, build_container
from app.errors import (
    AppValidationError,
    FinAssistError,
    MissingInputError,
    NotFoundError,
    ProviderUnavailable,
    RateLimited,
    RetrievalUnavailable,
)
from app.guardrails.pii import mask_all, mask_pii
from app.observability.logging import configure_logging, log_event

MANIFEST_PATH = "data/sources.yaml"


def _error_payload(
    code: str, message: str, request_id: str, retryable: bool, details: dict[str, Any]
) -> dict[str, Any]:
    # Messages can quote what the user sent, such as a cell of an uploaded file.
    return {
        "code": code,
        "message": mask_pii(message),
        "request_id": request_id,
        "retryable": retryable,
        "details": mask_all(details),
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppValidationError)
    async def _validation_handler(_: Request, exc: AppValidationError):
        return JSONResponse(
            status_code=422,
            content=_error_payload(exc.code, exc.message, str(uuid4()), False, exc.details),
        )

    @app.exception_handler(NotFoundError)
    async def _notfound_handler(_: Request, exc: NotFoundError):
        return JSONResponse(
            status_code=404,
            content=_error_payload(exc.code, exc.message, str(uuid4()), False, {}),
        )

    @app.exception_handler(ProviderUnavailable)
    async def _provider_handler(_: Request, exc: ProviderUnavailable):
        return JSONResponse(
            status_code=503,
            content=_error_payload(exc.code, exc.message, str(uuid4()), True, exc.details),
        )

    @app.exception_handler(RateLimited)
    async def _ratelimit_handler(_: Request, exc: RateLimited):
        headers = {}
        if exc.retry_after_seconds is not None:
            headers["Retry-After"] = str(int(exc.retry_after_seconds))
        return JSONResponse(
            status_code=429,
            content=_error_payload(exc.code, exc.message, str(uuid4()), True, {}),
            headers=headers,
        )

    @app.exception_handler(RetrievalUnavailable)
    async def _retrieval_handler(_: Request, exc: RetrievalUnavailable):
        return JSONResponse(
            status_code=503,
            content=_error_payload(exc.code, exc.message, str(uuid4()), True, {}),
        )

    @app.exception_handler(MissingInputError)
    async def _missing_handler(_: Request, exc: MissingInputError):
        return JSONResponse(
            status_code=422,
            content=_error_payload(exc.code, exc.message, str(uuid4()), False, exc.details),
        )

    @app.exception_handler(ValidationError)
    async def _pydantic_handler(_: Request, exc: ValidationError):
        # The context of a custom validator holds the exception itself, which
        # cannot be serialized; its message is already in "msg".
        errors = exc.errors(include_url=False, include_input=False, include_context=False)
        reasons = "; ".join(e["msg"].removeprefix("Value error, ") for e in errors)
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                "validation_error",
                f"Request payload failed validation: {reasons}",
                str(uuid4()),
                False,
                {"errors": errors},
            ),
        )

    @app.exception_handler(FinAssistError)
    async def _finassist_handler(_: Request, exc: FinAssistError):
        return JSONResponse(
            status_code=exc.http_status,
            content=_error_payload(exc.code, exc.message, str(uuid4()), exc.retryable, exc.details),
        )

    @app.exception_handler(Exception)
    async def _unexpected_handler(_: Request, exc: Exception):
        log_event("api_unhandled_error", error_class=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=_error_payload(
                "internal_error",
                "An unexpected error occurred; see server logs.",
                str(uuid4()),
                False,
                {},
            ),
        )


def create_app(
    container: AppContainer | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Build the FastAPI app. Tests pass a container with fixture providers."""
    s: Settings
    if settings is not None:
        s = settings
    elif container is not None:
        s = container.settings
    else:
        s = get_settings()
    configure_logging(s.log_level)

    resolved: dict[str, AppContainer | None] = {"container": container}

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        # Resolve or build the container
        if resolved["container"] is None:
            # Off the event loop: loading an embedding model takes seconds.
            resolved["container"] = await asyncio.to_thread(build_container, s)
        c = resolved["container"]
        assert c is not None
        # Auto-ingest the demo corpus on startup when the collection is empty
        # (idempotent; documented). Live mode does the same via the manifest —
        # explicit `make ingest` remains available for server-mode Qdrant.
        from pathlib import Path

        manifest = Path(MANIFEST_PATH)
        if manifest.is_file():
            from app.rag.ingest import ingest_manifest, load_manifest

            try:
                docs = len(load_manifest(manifest)["corpus"])
            except Exception:
                docs = 0
            try:
                existing = c.vector_store.count(
                    embedding_model=c.embeddings.model_name,
                    dim=c.embeddings.dimension,
                )
                if docs and existing == 0:
                    summary = await asyncio.to_thread(
                        ingest_manifest, manifest, store=c.vector_store, embeddings=c.embeddings
                    )
                    log_event(
                        "startup_ingestion",
                        documents=summary.documents,
                        chunks=summary.chunks_upserted,
                        fixture=summary.fixture_embeddings,
                    )
                else:
                    log_event("startup_ingestion_skipped", existing_chunks=existing)
            except Exception as exc:
                log_event(
                    "startup_ingestion_failed",
                    error_class=type(exc).__name__,
                )
        yield
        log_event("shutdown")

    app = FastAPI(
        title="FinAssist AI",
        description=(
            "Multi-agent personal finance education assistant (educational "
            "demonstration; not a financial advisor)."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    # Added before CORS, so a 429 still carries the CORS headers.
    install_request_limits(app, s)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8501", "http://127.0.0.1:8501"],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["*"],
    )
    install_error_handlers(app)

    def get_container() -> AppContainer:
        c = resolved["container"]
        if c is None:
            # Routers only run inside the lifespan, where the container is
            # resolved; still guard for direct TestClient-style misuse.
            resolved["container"] = build_container(s)
            c = resolved["container"]
        assert c is not None
        return c

    app.state.get_container = get_container

    from app.api.calculations import router as calculations_router
    from app.api.calculations import transactions_router
    from app.api.chat import router as chat_router
    from app.api.health import build_health_router
    from app.api.knowledge import router as knowledge_router
    from app.api.market import router as market_router
    from app.api.portfolio import router as portfolio_router
    from app.api.profiles import router as profiles_router

    app.include_router(build_health_router(get_container))
    app.include_router(chat_router, prefix="/api/v1")
    app.include_router(profiles_router, prefix="/api/v1")
    app.include_router(calculations_router, prefix="/api/v1")
    app.include_router(transactions_router, prefix="/api/v1")
    app.include_router(portfolio_router, prefix="/api/v1")
    app.include_router(market_router, prefix="/api/v1")
    app.include_router(knowledge_router, prefix="/api/v1")

    return app


_default_app: FastAPI | None = None


def get_app() -> FastAPI:
    """Default ASGI entrypoint (app.main:app)."""
    global _default_app
    if _default_app is None:
        _default_app = create_app()
    return _default_app
