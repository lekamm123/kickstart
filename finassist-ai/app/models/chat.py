"""Chat request/response contracts for the /api/v1/chat endpoint."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.agent import AgentName
from app.models.evidence import CalculationResult, Citation, MarketObservation
from app.tools.portfolio import MAX_HOLDINGS, Holding

DISCLAIMER = (
    "Education only, not financial, investment or tax advice. "
    "Consider asking a licensed professional before you decide."
)

ChatStatus = Literal["success", "clarification_required", "partial", "blocked", "error"]


class ScenarioOverrides(BaseModel):
    """Optional per-question overrides. Applied to the current query only."""

    model_config = ConfigDict(extra="forbid")

    annual_return: Decimal | None = Field(default=None, ge=-1, le=10)
    years: int | None = Field(default=None, ge=1, le=80)
    inflation_rate: Decimal | None = Field(default=None, ge=0, le=1)


class ChatRequest(BaseModel):
    """Public chat input. session_id omitted => a new session is created."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=4000)
    session_id: str | None = Field(default=None, min_length=8, max_length=64)
    profile_id: str | None = Field(default=None, min_length=8, max_length=64)
    scenario_overrides: ScenarioOverrides | None = None
    # Holdings from the Portfolio tab. Used for this question only, and not stored.
    holdings: list[Holding] = Field(default_factory=list, max_length=MAX_HOLDINGS)

    @field_validator("question")
    @classmethod
    def _strip_question(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("question too short after trimming")
        return v


class ChatResponse(BaseModel):
    """Full structured answer with all typed evidence."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    session_id: str
    question: str = ""  # as asked, with personal details masked; safe to display
    status: ChatStatus
    answer: str = ""
    calculations: list[CalculationResult] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    data_observations: list[MarketObservation] = Field(default_factory=list)
    agents_used: list[AgentName] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    mode: Literal["demo", "live"] = "demo"
    disclaimer: str = DISCLAIMER


class ApiError(BaseModel):
    """Stable error envelope for every documented failure mode."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    request_id: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)
