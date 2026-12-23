"""Records who called the model, how long it took and how many tokens it used.

Prompt and answer text are never recorded (spec 13).
"""

from __future__ import annotations

import time

from app.llm.provider import LLMProvider, LLMResponse, Role
from app.observability.logging import log_event, metrics


class ObservedLLM:
    """Wraps any provider, so agents and adapters need no logging code."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner

    @property
    def name(self) -> str:
        return self._inner.name

    def complete(
        self, *, role: Role, system: str, user: str, temperature: float = 0.0
    ) -> LLMResponse:
        started = time.monotonic()
        try:
            response = self._inner.complete(
                role=role, system=system, user=user, temperature=temperature
            )
        except Exception as exc:
            metrics.observe_llm_call(failed=True)
            log_event(
                "llm_call_failed",
                role=role,
                provider=self.name,
                error_class=type(exc).__name__,
                duration_ms=_elapsed_ms(started),
            )
            raise
        metrics.observe_llm_call(
            input_tokens=response.input_tokens, output_tokens=response.output_tokens
        )
        log_event(
            "llm_call",
            role=role,
            provider=response.provider,
            model=response.model,
            fixture=response.fixture,
            duration_ms=_elapsed_ms(started),
            # None means the provider did not report usage, which is not zero.
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
        )
        return response


def _elapsed_ms(started: float) -> float:
    return round((time.monotonic() - started) * 1000, 1)
