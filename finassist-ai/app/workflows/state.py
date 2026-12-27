"""LangGraph state (spec 6.3).

JSON-compatible snapshots only: no secrets, no live client objects. Lists are
managed explicitly by nodes (append-once semantics; no duplicate results).
The same shape works with the in-memory checkpointer for cross-turn session
state.
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class FinanceState(TypedDict, total=False):
    """State flowing through the finance graph."""

    # Identity / request
    request_id: str
    session_id: str
    question: str
    mode: str  # demo | live

    # Conversation memory (checkpointer-backed across turns)
    messages: Annotated[list[BaseMessage], add_messages]

    # Context
    user_profile: dict[str, Any]
    scenario_overrides: dict[str, Any]
    history: list[dict[str, Any]]  # redacted prior turns for follow-ups
    holdings: list[dict[str, Any]]  # attached to this question only
    blocked_reason: str

    # Routing
    plan: dict[str, Any]  # RoutePlan snapshot
    pending_tasks: list[dict[str, Any]]  # remaining AgentTask dicts
    completed_tasks: list[str]  # task_ids done
    task_history: list[dict[str, Any]]  # agent_name per completed task (loop guard)

    # Evidence
    agent_results: list[dict[str, Any]]  # AgentResult snapshots
    retrieved_chunk_ids: list[str]  # chunk_ids actually retrieved this turn
    allowed_numbers: list[str]  # numeric strings permitted in answers

    # Answers
    repair_count: int
    draft_response: dict[str, Any]  # DraftResponse snapshot
    compliance_result: dict[str, Any]  # ComplianceResult snapshot
    final_response: dict[str, Any]  # ChatResponse snapshot (without ids)

    # Errors and safety
    errors: list[dict[str, Any]]
    status: str  # success | clarification_required | partial | blocked | error
