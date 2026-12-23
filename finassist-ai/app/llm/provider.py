"""LLM provider abstraction.

Agents never talk to a vendor SDK directly — they talk to this interface.
Two implementations exist:

- ``FixtureLLM`` — deterministic, rule-based, fully offline. Used in demo
  mode and every test. Its outputs are clearly labeled as fixture-generated.
- ``OpenAILLM`` — real provider adapter, used only in live mode with a key.

Both return ``LLMResponse`` objects; agents then parse/validate structured
outputs against Pydantic schemas. Invalid structured output is never trusted
(supervisor tests cover the "LLM returns junk" path).
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

Role = str  # "supervisor" | "budget" | "retirement" | "research" | "investment"
# | "debt_goals" | "synthesis" | "compliance_critique"


class LLMResponse(BaseModel):
    """Uniform response envelope, provider-agnostic."""

    model_config = ConfigDict(extra="forbid")

    text: str
    provider: str
    model: str
    fixture: bool  # true => deterministic fixture output (labeled everywhere)


class LLMProvider(Protocol):
    """Minimal chat-completion interface used by all agents."""

    def complete(
        self,
        *,
        role: Role,
        system: str,
        user: str,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Return the assistant text for the given role and prompt."""
        ...

    @property
    def name(self) -> str:
        """Provider identifier used in observability and UI badges."""
        ...


class LLMError(Exception):
    """The configured provider failed or returned unusable output."""


class BaseLLM:
    """Shared helpers."""

    def __init__(self, *, name: str) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name


class LLMInvocation(BaseModel):
    """Structured record of one provider call (for tracing without raw text)."""

    model_config = ConfigDict(extra="forbid")

    role: Role
    provider: str
    model: str
    fixture: bool
    latency_ms: float = Field(ge=0)
