"""Agent contracts: routing plans, typed agent results, compliance verdicts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.evidence import CalculationResult, Citation, MarketObservation

AgentName = Literal[
    "supervisor",
    "budget",
    "retirement",
    "research",
    "investment",
    "debt_goals",
    "portfolio",
    "market",
    "news",
    "tax",
    "synthesis",
    "compliance",
]
Intent = Literal[
    "budget",
    "retirement",
    "research",
    "investment",
    "debt",
    "goals",
    "market_data",
    "portfolio",
    "quote",
    "news",
    "tax",
]
ReasonCode = Literal[
    "routed",
    "clarification_needed",
    "blocked",
    "degraded",
    "insufficient_data",
]
AgentStatus = Literal["success", "partial", "error"]
ComplianceStatus = Literal["pass", "repair", "block"]


class AgentTask(BaseModel):
    """One unit of specialist work planned by the supervisor."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1)
    agent_name: AgentName
    purpose: str = Field(min_length=1, max_length=500)
    parameters: dict[str, Any] = Field(default_factory=dict)


class RoutePlan(BaseModel):
    """The supervisor's structured routing decision (validated, never free text)."""

    model_config = ConfigDict(extra="forbid")

    intents: list[Intent] = Field(min_length=1)
    tasks: list[AgentTask] = Field(min_length=0, max_length=4)
    missing_inputs: list[str] = Field(default_factory=list, max_length=10)
    clarification_question: str | None = None
    reason_code: ReasonCode = "routed"

    @model_validator(mode="after")
    def _consistency(self) -> RoutePlan:
        if self.reason_code == "clarification_needed":
            if not self.missing_inputs or not self.clarification_question:
                raise ValueError(
                    "clarification plans need missing_inputs and a clarification_question"
                )
        if self.reason_code == "routed":
            if not self.tasks:
                raise ValueError("routed plans need at least one task")
            for t in self.tasks:
                if t.agent_name in ("synthesis", "compliance", "supervisor"):
                    raise ValueError(f"supervisor cannot dispatch to {t.agent_name}")
        # no duplicate agents in one plan (spec 4.2: each specialist at most once)
        names = [t.agent_name for t in self.tasks]
        if len(names) != len(set(names)):
            raise ValueError("duplicate agent in plan")
        return self


class AgentResult(BaseModel):
    """Typed output of one specialist. All lists default to fresh empty lists."""

    model_config = ConfigDict(extra="forbid")

    agent_name: AgentName
    status: AgentStatus
    findings: list[str] = Field(default_factory=list)
    calculations: list[CalculationResult] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    data_observations: list[MarketObservation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    # Dollar amounts in the cited passages, which are longer than the excerpts shown
    source_figures: list[str] = Field(default_factory=list)


class ComplianceResult(BaseModel):
    """Deterministic + optional-LLM compliance verdict over a draft response."""

    model_config = ConfigDict(extra="forbid")

    status: ComplianceStatus
    issue_codes: list[str] = Field(default_factory=list)
    explanation: str = ""


class DraftResponse(BaseModel):
    """Synthesis output before the final compliance gate."""

    model_config = ConfigDict(extra="forbid")

    answer: str = ""
    calculations: list[CalculationResult] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    data_observations: list[MarketObservation] = Field(default_factory=list)
    agents_used: list[AgentName] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
