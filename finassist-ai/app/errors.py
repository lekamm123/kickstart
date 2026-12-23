"""Typed application errors.

Each error maps to a documented HTTP status (see docs/api.md). The API layer
translates these into stable ``ApiError`` envelopes; nothing below the API
layer ever raises bare HTTP exceptions.
"""

from __future__ import annotations


class FinAssistError(Exception):
    """Base class for all typed application errors."""

    code: str = "internal_error"
    http_status: int = 500
    retryable: bool = False

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, object] = details or {}


class AppValidationError(FinAssistError):
    """Input failed schema or business validation."""

    code = "validation_error"
    http_status = 422


class MissingInputError(FinAssistError):
    """A calculation needs facts the user has not supplied (never guesses)."""

    code = "missing_input"
    http_status = 200  # surfaces as clarification_required in chat; 422 standalone


class ProviderUnavailable(FinAssistError):
    """An external provider is unconfigured, unreachable, or returned junk."""

    code = "provider_unavailable"
    http_status = 503
    retryable = True


class RateLimited(FinAssistError):
    """The external provider rate limited the request."""

    code = "rate_limited"
    http_status = 429
    retryable = True

    def __init__(self, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message, details={"retry_after_seconds": retry_after_seconds})
        self.retry_after_seconds = retry_after_seconds


class RetrievalUnavailable(FinAssistError):
    """The knowledge base could not be queried (missing/empty/unhealthy)."""

    code = "retrieval_unavailable"
    http_status = 503
    retryable = True


class CalculationError(FinAssistError):
    """A financial tool received inputs it cannot compute with."""

    code = "calculation_error"
    http_status = 422


class ComplianceBlocked(FinAssistError):
    """The request or draft response was blocked by guardrails."""

    code = "compliance_blocked"
    http_status = 200  # blocked is a valid chat outcome, not a server fault


class NotFoundError(FinAssistError):
    """Unknown or not-owned resource."""

    code = "not_found"
    http_status = 404


class SessionLimitExceeded(FinAssistError):
    """Graph safety bounds were hit; partial results returned."""

    code = "session_limit_exceeded"
    http_status = 200
