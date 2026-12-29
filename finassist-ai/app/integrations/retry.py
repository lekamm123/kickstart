"""Exponential backoff for the outside data services.

Only problems that may pass are retried: a failed connection, or an HTTP 5xx answer. The
wait doubles each time, with a little random extra so that several copies of the app do
not all come back at the same moment. A refused request (4xx) is never repeated: a wrong
key stays wrong, and repeating a rate-limited request uses up more of the allowance.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable

import httpx

from app.observability.logging import log_event

FIRST_WAIT = 0.5
LONGEST_WAIT = 8.0
JITTER = 0.25  # up to a quarter longer


def backoff_seconds(retry: int) -> float:
    """The wait before a retry, counted from 1: about 0.5, 1, 2, 4, then 8 seconds."""
    wait = min(FIRST_WAIT * 2 ** (retry - 1), LONGEST_WAIT)
    return wait * (1 + random.uniform(0, JITTER))  # noqa: S311 (not for security)


async def send_with_retry(
    send: Callable[[], Awaitable[httpx.Response]], *, service: str, retries: int
) -> httpx.Response:
    """The first usable answer. After the last retry, whatever the service gave."""
    retry = 0
    while True:
        error: httpx.HTTPError | None = None
        try:
            response = await send()
            if response.status_code < 500:
                return response
            reason = f"HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            error, reason = exc, type(exc).__name__
        if retry >= retries:
            if error is not None:
                raise error
            return response
        retry += 1
        log_event("provider_retry", provider=service, retry=retry, reason=reason)
        await asyncio.sleep(backoff_seconds(retry))
