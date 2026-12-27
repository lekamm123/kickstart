"""Observability (spec 13): structured logs and aggregate metrics.

Logging rules:
- Question text, profile values, secrets and raw provider payloads are never
  logged. Log only request_id, agent, intent, status, durations, provider
  names, tool error classes and compliance issue codes.
- Emit single-line JSON records (grep- and parser-friendly).
- LangSmith is optional and off by default; enabling it is a settings change
  plus documentation, not code here.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from collections import Counter, defaultdict
from contextvars import ContextVar
from typing import Any

_LOGGER_NAME = "finassist"
_REDACTED_KEYS = {
    "question",
    "answer",
    "profile",
    "openai_api_key",
    "fred_api_key",
    "alpha_vantage_api_key",
    "qdrant_api_key",
    "tavily_api_key",
    "serpapi_api_key",
    "holdings",
    "authorization",
    "text",
}

logger = logging.getLogger(_LOGGER_NAME)

# Set for the duration of a chat turn so every event can be traced to it.
current_request_id: ContextVar[str | None] = ContextVar("current_request_id", default=None)


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Attach a single-line JSON handler once."""
    if getattr(logger, "_finassist_configured", False):
        return logger
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False
    logger._finassist_configured = True  # type: ignore[attr-defined]
    return logger


def redact(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive keys before logging."""
    clean: dict[str, Any] = {}
    for key, value in payload.items():
        if key.lower() in _REDACTED_KEYS:
            clean[key] = "[REDACTED]"
        else:
            clean[key] = value
    return clean


def log_event(event: str, **fields: Any) -> None:
    """Emit one structured log line (already redacted by the caller's keys)."""
    configure_logging()
    record: dict[str, Any] = {"event": event, "ts": time.time()}
    if request_id := current_request_id.get():
        record["request_id"] = request_id
    record.update(fields)
    logger.info(json.dumps(record, default=str, separators=(",", ":")))


class Metrics:
    """Process-local aggregate counters (exposed on /health/ready)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: Counter = Counter()  # status -> count
        self.agent_routes: Counter = Counter()  # agent -> count
        self.intents: Counter = Counter()
        self.errors: Counter = Counter()  # error class -> count
        self.tool_errors: Counter = Counter()
        self.latencies: defaultdict[str, list[float]] = defaultdict(list)
        self.retrieval_hits: Counter = Counter()  # request_id -> hits
        self.compliance_issues: Counter = Counter()
        self.llm: Counter = Counter()
        self.cache: defaultdict[str, Counter] = defaultdict(Counter)
        self.rejections: Counter = Counter()  # rate | concurrency -> count

    def observe_request(
        self,
        *,
        status: str,
        agents: list[str],
        intents: list[str],
        latency_ms: float,
        retrieval_hits: int = 0,
        compliance_codes: list[str] | None = None,
    ) -> None:
        with self._lock:
            self.requests[status] += 1
            for a in agents:
                self.agent_routes[a] += 1
            for i in intents:
                self.intents[i] += 1
            self.latencies["chat"].append(latency_ms)
            if retrieval_hits:
                self.retrieval_hits[str(len(self.retrieval_hits))] = retrieval_hits
            for code in compliance_codes or []:
                self.compliance_issues[code] += 1

    def observe_tool_error(self, tool_name: str) -> None:
        with self._lock:
            self.tool_errors[tool_name] += 1

    def observe_llm_call(
        self,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        failed: bool = False,
    ) -> None:
        with self._lock:
            self.llm["calls"] += 1
            self.llm["failed_calls"] += failed
            self.llm["input_tokens"] += input_tokens or 0
            self.llm["output_tokens"] += output_tokens or 0

    def observe_cache(self, cache_name: str, *, hit: bool) -> None:
        with self._lock:
            self.cache[cache_name]["hits" if hit else "misses"] += 1

    def observe_rejection(self, reason: str) -> None:
        with self._lock:
            self.rejections[reason] += 1

    def snapshot(self) -> dict[str, Any]:
        """JSON-safe aggregate view."""
        with self._lock:
            lat = sorted(self.latencies.get("chat", []))
            p95 = lat[int(len(lat) * 0.95)] if lat else None
            return {
                "requests_by_status": dict(self.requests),
                "agent_routes": dict(self.agent_routes),
                "intents": dict(self.intents),
                "tool_errors": dict(self.tool_errors),
                "compliance_issues": dict(self.compliance_issues),
                "llm": dict(self.llm),
                "provider_cache": {k: dict(v) for k, v in self.cache.items()},
                "rejected_requests": dict(self.rejections),
                "chat_latency_ms_p95": p95,
                "total_chat_requests": len(lat),
            }


metrics = Metrics()
