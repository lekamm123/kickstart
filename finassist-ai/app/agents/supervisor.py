"""Supervisor agent (spec 5): classify intent -> validated RoutePlan.

The LLM proposes a plan as JSON; this module OWNS validation:
- parse tolerantly, then validate strictly against the ``RoutePlan`` contract
- one repair retry on invalid structured output; then degrade to a
  conservative research-only plan (never trust unvalidated LLM output)
- deterministic profile gap-fill: personal facts missing from the question
  are filled from the user profile, never invented
"""

from __future__ import annotations

import json
import re
from typing import Any, cast
from uuid import uuid4

from app.agents.parameters import normalize_plan
from app.agents.prompts_util import build_supervisor_user_prompt
from app.llm.provider import LLMProvider
from app.models.agent import AgentTask, Intent, RoutePlan
from app.observability.logging import log_event

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(text: str) -> Any:
    """Tolerant JSON extraction: whole text, else first balanced object."""
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    m = _JSON_RE.search(text)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def _task_from_dict(data: dict[str, Any]) -> AgentTask:
    params_in = data.get("parameters", {})
    params: dict[str, Any] = dict(params_in) if isinstance(params_in, dict) else {}
    # boolean flag carried through as a proper bool
    if isinstance(params_in, dict) and "default_rates" in params_in:
        params["default_rates"] = bool(params_in["default_rates"])
    return AgentTask(
        task_id=str(data.get("task_id") or f"t{uuid4().hex[:6]}"),
        agent_name=data["agent_name"],
        purpose=str(data.get("purpose", ""))[:500] or "unspecified",
        parameters=params,
    )


def parse_plan(raw: str) -> RoutePlan:
    """Validate LLM output into a RoutePlan or raise ValueError."""
    data = _extract_json(raw)
    if not isinstance(data, dict):
        raise ValueError("supervisor output was not a JSON object")
    if not isinstance(data.get("intents"), list) or not data["intents"]:
        raise ValueError("intents missing/empty")
    tasks = [_task_from_dict(t) for t in data.get("tasks", []) if isinstance(t, dict)]
    # Intent strings are narrowed by RoutePlan's Literal validation at runtime.
    intents = [cast(Intent, str(i)) for i in data["intents"]]
    return RoutePlan(
        intents=intents,
        tasks=tasks,
        missing_inputs=[str(m) for m in data.get("missing_inputs", [])][:10],
        clarification_question=(
            str(data["clarification_question"]) if data.get("clarification_question") else None
        ),
        reason_code=data.get("reason_code", "routed"),
    )


def _profile_decimal(profile: dict[str, Any], key: str) -> str | None:
    v = profile.get(key)
    if v is None:
        return None
    try:
        return f"{float(v):.2f}"
    except (TypeError, ValueError):
        return None


def fill_from_profile(plan: RoutePlan, profile: dict[str, Any]) -> RoutePlan:
    """Deterministically complete task parameters from the profile.

    Only fills values that are entirely absent from the plan; question-stated
    values always win. Marks filled values in `purpose`-adjacent metadata so
    specialists can disclose the source (user-confirmed vs profile).
    """
    if not profile:
        return plan
    new_tasks: list[AgentTask] = []
    for task in plan.tasks:
        params = dict(task.parameters)
        filled: list[str] = []
        if task.agent_name == "retirement":
            if "starting_balance" not in params:
                v = _profile_decimal(profile, "current_savings")
                if v is not None:
                    params["starting_balance"] = v
                    filled.append("current_savings")
            if "monthly_contribution" not in params:
                v = _profile_decimal(profile, "monthly_savings_contribution")
                if v is not None:
                    params["monthly_contribution"] = v
                    filled.append("monthly_savings_contribution")
            if "years" not in params:
                age = profile.get("age")
                r_age = profile.get("retirement_age")
                if isinstance(age, int) and isinstance(r_age, int) and r_age > age:
                    params["years"] = r_age - age
                    filled.append("retirement_age")
        elif task.agent_name == "budget":
            if "monthly_take_home_income" not in params:
                v = _profile_decimal(profile, "monthly_take_home_income")
                if v is not None:
                    params["monthly_take_home_income"] = v
                    filled.append("monthly_take_home_income")
            if "monthly_expenses" not in params:
                v = _profile_decimal(profile, "monthly_expenses")
                if v is not None:
                    params["monthly_expenses"] = v
                    filled.append("monthly_expenses")
        new_tasks.append(
            task.model_copy(
                update={"parameters": params | ({"profile_filled": filled} if filled else {})}
            )
        )
    return plan.model_copy(update={"tasks": new_tasks})


async def make_supervisor_plan(
    *,
    question: str,
    profile: dict[str, Any],
    history: list[dict[str, str]],
    llm: LLMProvider,
    has_portfolio: bool = False,
) -> tuple[RoutePlan, dict[str, Any]]:
    """Produce the final validated plan + metadata for observability."""
    from app.prompts import load_prompt

    system = load_prompt("supervisor")
    user_prompt = build_supervisor_user_prompt(
        question, profile, history, has_portfolio=has_portfolio
    )

    raw = await llm.complete(role="supervisor", system=system, user=user_prompt)
    meta: dict[str, Any] = {"llm_provider": raw.provider, "fixture": raw.fixture}

    try:
        plan = parse_plan(raw.text)
    except ValueError as first_err:
        # One deterministic repair attempt (spec 4.2: bounded retry).
        retry_prompt = (
            f"{user_prompt}\n\nYour previous output was invalid: {first_err}. "
            "Return ONLY a valid JSON object matching the schema, nothing else."
        )
        raw2 = await llm.complete(role="supervisor", system=system, user=retry_prompt)
        try:
            plan = parse_plan(raw2.text)
            meta["retried"] = True
        except ValueError:
            # Degraded, safe fallback: single research task (never unsafe,
            # never fabricates numbers).
            plan = RoutePlan(
                intents=["research"],
                tasks=[
                    AgentTask(
                        task_id="fallback-research",
                        agent_name="research",
                        purpose="Degraded routing: supervisor output invalid twice; "
                        "answering educationally from the knowledge base",
                        parameters={},
                    )
                ],
                reason_code="degraded",
            )
            meta["degraded"] = True

    plan = fill_from_profile(normalize_plan(plan, question), profile)
    log_event(
        "supervisor_plan",
        plan_reason=plan.reason_code,
        intents=plan.intents,
        task_count=len(plan.tasks),
        **{k: v for k, v in meta.items()},
    )
    return plan, meta
