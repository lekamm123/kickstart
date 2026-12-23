"""Request rate and concurrency limits (spec 13).

Limits are held in memory, so they apply to one API process. The client address
comes from the connection; forwarding headers are ignored because a caller can
set them freely.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from app.config import Settings
from app.observability.logging import log_event, metrics

WINDOW_SECONDS = 60.0
CHAT_PATH = "/api/v1/chat"
_EXEMPT_PREFIX = "/api/v1/health"  # Docker and the UI poll these


class SlidingWindow:
    """Counts each client's requests over the last minute."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._hits: dict[str, deque[float]] = {}

    def retry_after(self, client: str) -> float | None:
        """Record a request, or return the seconds to wait if over the limit."""
        now = time.monotonic()
        cutoff = now - WINDOW_SECONDS
        # Forget idle clients so the table cannot grow without bound.
        self._hits = {c: h for c, h in self._hits.items() if h[-1] > cutoff}
        hits = self._hits.get(client, deque())
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= self._limit:
            return hits[0] + WINDOW_SECONDS - now
        hits.append(now)
        self._hits[client] = hits
        return None


def install_request_limits(app: FastAPI, settings: Settings) -> None:
    """Reject excess requests with 429 before any agent or provider runs."""
    window = SlidingWindow(settings.rate_limit_per_minute)
    active_chats = 0

    # The checks below never await between reading and updating their counters,
    # so the event loop runs them one request at a time and no lock is needed.
    @app.middleware("http")
    async def _limit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        nonlocal active_chats
        path = request.url.path
        if not path.startswith("/api/v1/") or path.startswith(_EXEMPT_PREFIX):
            return await call_next(request)

        if settings.rate_limit_per_minute:
            wait = window.retry_after(request.client.host if request.client else "unknown")
            if wait is not None:
                return _rejected("rate", "Too many requests. Please wait and try again.", wait)

        if path != CHAT_PATH or not settings.max_concurrent_chats:
            return await call_next(request)
        if active_chats >= settings.max_concurrent_chats:
            return _rejected("concurrency", "The assistant is busy. Please try again shortly.", 2)
        active_chats += 1
        try:
            return await call_next(request)
        finally:
            active_chats -= 1


def _rejected(reason: str, message: str, wait_seconds: float) -> JSONResponse:
    request_id = str(uuid4())
    seconds = max(1, math.ceil(wait_seconds))
    metrics.observe_rejection(reason)
    log_event("request_rejected", request_id=request_id, reason=reason)
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(seconds)},
        content={
            "code": "rate_limited",
            "message": message,
            "request_id": request_id,
            "retryable": True,
            "details": {"retry_after_seconds": seconds},
        },
    )
