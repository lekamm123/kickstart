"""Routing helpers for the finance graph (spec 4.2).

Conditional-edge deciders live here so the graph module stays declarative.
All bounds are enforced: at most one task per specialist, at most 4 tasks per
plan, max graph steps, and no uncontrolled supervisor loops.
"""

from __future__ import annotations

from typing import Any

from app.workflows.state import FinanceState

SPECIALIST_NODES = (
    "budget",
    "retirement",
    "research",
    "investment",
    "debt_goals",
    "portfolio",
    "market",
    "news",
    "tax",
)


def after_validate(state: FinanceState) -> str:
    """A blocked request goes straight to the refusal; nothing may re-plan it."""
    return "synthesis" if state.get("status") == "blocked" else "supervisor"


def next_node(state: FinanceState) -> str:
    """Decide the next node from dispatch: a specialist or synthesis.

    Loop guards:
    - a specialist that already completed never runs again (spec 4.2)
    - a plan never holds more than 4 tasks (RoutePlan contract)
    """
    pending = state.get("pending_tasks", [])
    history = state.get("task_history", [])
    plan_reason = state.get("plan", {}).get("reason_code", "routed")

    if plan_reason in ("clarification_needed", "blocked"):
        return "synthesis"

    def agent_done(agent: str) -> bool:
        return any(h["agent_name"] == agent for h in history)

    for task in pending:
        agent = str(task.get("agent_name"))
        if agent in SPECIALIST_NODES and not agent_done(agent):
            return agent

    return "synthesis"


def initial_state(
    *,
    request_id: str,
    session_id: str,
    question: str,
    profile: dict[str, Any],
    scenario_overrides: dict[str, Any],
    mode: str,
    history: list[dict[str, Any]],
    holdings: list[dict[str, Any]] | None = None,
) -> FinanceState:
    """Build the graph entry state from a chat request (JSON-compatible only)."""
    state: FinanceState = {
        "request_id": request_id,
        "session_id": session_id,
        "question": question,
        "mode": mode,
        "user_profile": profile,
        "scenario_overrides": scenario_overrides,
        "history": history,
        "holdings": holdings or [],
        "completed_tasks": [],
        "task_history": [],
        "agent_results": [],
        "retrieved_chunk_ids": [],
        "allowed_numbers": [],
        "errors": [],
        "repair_count": 0,
        "status": "success",
        "blocked_reason": "",
    }
    return state
