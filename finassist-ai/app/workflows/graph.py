"""The LangGraph finance graph (spec 4.2) — the capstone's orchestration core.

A real ``StateGraph`` with conditional edges:

    START -> validate -> supervisor -> dispatch --(one of nine
    specialists)* -> synthesis -> compliance -> finalize -> END

- a request blocked by validate skips the supervisor and every specialist, so
  no later node can turn it back into an answer
- dispatch pops planned tasks one at a time (sequential execution, spec 4.2)
- each specialist runs at most once per turn (routing guard)
- compliance validates deterministically; one repair attempt max
- the recursion limit bounds total steps; on limit exceeded the chat service
  returns partial verified information

Per spec 6.3, graph state carries only JSON-compatible snapshots. Service
objects (LLM provider, retriever, data adapters) are bound to nodes via
closures over the AppContainer and NEVER enter state, so checkpoints stay
serializable and sessions stay replayable.
"""

from __future__ import annotations

from typing import Any, cast

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agents.budget import run_budget
from app.agents.compliance import compute_allowed_numbers, run_compliance
from app.agents.debt_goals import run_debt_goals
from app.agents.investment import run_investment
from app.agents.market import run_market
from app.agents.news import run_news
from app.agents.portfolio import run_portfolio
from app.agents.research import run_research
from app.agents.retirement import run_retirement
from app.agents.supervisor import make_supervisor_plan
from app.agents.synthesis import build_draft, missing_inputs_question
from app.agents.tax import run_tax
from app.dependencies import AppContainer
from app.guardrails.input import BLOCKED_EXPLANATION, screen_question
from app.models.agent import AgentName, AgentResult, DraftResponse
from app.observability.logging import log_event
from app.workflows.coverage import coverage_note
from app.workflows.routing import SPECIALIST_NODES, after_validate, next_node
from app.workflows.state import FinanceState

# Node names
VALIDATE = "validate"
SUPERVISOR = "supervisor"
DISPATCH = "dispatch"
SYNTHESIS = "synthesis"
COMPLIANCE = "compliance"
FINALIZE = "finalize"

# Module-level checkpointer: in-memory, per-process, thread-safe. Session ids
# are server-generated UUIDs; the chat service checks ownership before any
# reuse (spec 6.3). Restart clears it — documented behavior for the MVP.
_checkpointer = MemorySaver()


def build_graph(container: AppContainer):
    """Compile the finance graph bound to a service container."""

    llm = container.llm
    retriever = container.retriever
    economic_data = container.economic_data
    stock_quotes = container.stock_quotes
    news = container.news

    # ------------------------------------------------------------- nodes

    async def validate_node(state: FinanceState) -> dict[str, Any]:
        """Deterministic input screen before anything else runs."""
        screen = screen_question(state["question"])
        if not screen.allowed:
            return {
                "blocked_reason": screen.explanation,
                "status": "blocked",
                "plan": {"reason_code": "blocked", "intents": ["research"], "tasks": []},
                "pending_tasks": [],
            }
        return {"question": screen.sanitized_question, "status": "success"}

    async def supervisor_node(state: FinanceState) -> dict[str, Any]:
        """Classify intent and plan tasks; never invents numbers."""
        plan, _meta = await make_supervisor_plan(
            question=state["question"],
            profile=state.get("user_profile", {}),
            history=state.get("history", []),
            llm=llm,
            has_portfolio=bool(state.get("holdings")),
        )
        return {
            "plan": plan.model_dump(),
            "pending_tasks": [t.model_dump() for t in plan.tasks],
            "status": (
                "clarification_required"
                if plan.reason_code == "clarification_needed"
                else "blocked"
                if plan.reason_code == "blocked"
                else "success"
            ),
        }

    def _pop_current_task(state: FinanceState) -> dict[str, Any]:
        """Return the first pending task whose agent has not yet run."""
        history = state.get("task_history", [])
        for task in state.get("pending_tasks", []):
            agent = str(task.get("agent_name"))
            if not any(h["agent_name"] == agent for h in history):
                return task
        return {}

    async def _run_specialist(state: FinanceState, agent_name: str) -> dict[str, Any]:
        """Execute one specialist; append its typed AgentResult; mark completed."""
        task = _pop_current_task(state)
        if not task:
            return {}
        parameters = dict(task.get("parameters", {}))
        profile = state.get("user_profile", {})
        question = state["question"]

        result: AgentResult
        if agent_name == "budget":
            result = await run_budget(
                question=question, parameters=parameters, profile=profile, llm=llm
            )
        elif agent_name == "retirement":
            result = await run_retirement(
                question=question,
                parameters=parameters,
                profile=profile,
                llm=llm,
                scenario_overrides=state.get("scenario_overrides"),
            )
        elif agent_name == "research":
            result = await run_research(
                question=question,
                parameters=parameters,
                profile=profile,
                llm=llm,
                retriever=retriever,
                economic_data=economic_data,
            )
        elif agent_name == "investment":
            result = await run_investment(question=question, llm=llm, retriever=retriever)
        elif agent_name == "debt_goals":
            result = await run_debt_goals(
                question=question, parameters=parameters, profile=profile, llm=llm
            )
        elif agent_name == "portfolio":
            result = await run_portfolio(
                question=question,
                holdings=state.get("holdings", []),
                llm=llm,
                retriever=retriever,
                stock_quotes=stock_quotes,
            )
        elif agent_name == "market":
            result = await run_market(
                question=question,
                parameters=parameters,
                llm=llm,
                retriever=retriever,
                stock_quotes=stock_quotes,
            )
        elif agent_name == "news":
            result = await run_news(question=question, parameters=parameters, llm=llm, news=news)
        elif agent_name == "tax":
            result = await run_tax(question=question, llm=llm, retriever=retriever)
        else:  # pragma: no cover — guarded by routing
            return {}

        log_event(
            "specialist_done",
            agent=agent_name,
            status=result.status,
            calculations=len(result.calculations),
            citations=len(result.citations),
        )

        agent_results = list(state.get("agent_results", []))
        agent_results.append(result.model_dump())
        history = list(state.get("task_history", []))
        history.append({"task_id": task.get("task_id"), "agent_name": agent_name})
        completed = list(state.get("completed_tasks", []))
        completed.append(str(task.get("task_id")))
        pending = [t for t in state.get("pending_tasks", []) if t is not task]

        # Track retrieved chunk ids for citation verification
        chunk_ids = list(state.get("retrieved_chunk_ids", []))
        for c in result.citations:
            if c.chunk_id not in chunk_ids:
                chunk_ids.append(c.chunk_id)

        return {
            "agent_results": agent_results,
            "task_history": history,
            "completed_tasks": completed,
            "pending_tasks": pending,
            "retrieved_chunk_ids": chunk_ids,
        }

    def specialist_node(name: str) -> Any:
        async def node(state: FinanceState) -> dict[str, Any]:
            return await _run_specialist(state, name)

        return node

    async def synthesis_node(state: FinanceState) -> dict[str, Any]:
        """Assemble the draft answer from typed results (or clarification/blocked)."""
        plan = state.get("plan", {})
        status = state.get("status", "success")
        results = [AgentResult.model_validate(r) for r in state.get("agent_results", [])]

        agents_used: list[AgentName] = ["supervisor"]
        if plan.get("reason_code") == "blocked" or status == "blocked":
            # The input guardrail refuses before the supervisor ever runs.
            screened = bool(state.get("blocked_reason"))
            agents_used = ["compliance"] if screened else ["supervisor", "compliance"]
        else:
            for h in state.get("task_history", []):
                agent = cast(AgentName, h["agent_name"])
                if agent not in agents_used:
                    agents_used.append(agent)
            agents_used.append("synthesis")

        clarification = plan.get("clarification_question")
        if status == "success" and results and all(r.missing_inputs for r in results):
            # Nothing could run without more facts: ask instead of failing.
            status = "clarification_required"
            clarification = missing_inputs_question(results)

        draft = await build_draft(
            results=results,
            clarification_question=clarification if status == "clarification_required" else None,
            blocked_explanation=(state.get("blocked_reason") or BLOCKED_EXPLANATION)
            if status == "blocked"
            else None,
            llm=llm,
            agents_used=agents_used,
        )
        return {"draft_response": draft.model_dump(), "status": status}

    async def compliance_node(state: FinanceState) -> dict[str, Any]:
        """Deterministic validation; one repair; fail closed."""
        draft = DraftResponse.model_validate(state["draft_response"])
        results = [AgentResult.model_validate(r) for r in state.get("agent_results", [])]
        profile = state.get("user_profile", {})
        status = state.get("status", "success")

        if status in ("blocked", "clarification_required"):
            # No numeric/citation content to verify; framing fixed by design.
            return {
                "compliance_result": {
                    "status": "pass",
                    "issue_codes": [],
                    "explanation": "",
                }
            }

        allowed_numbers = compute_allowed_numbers(results=results, profile=profile)
        retrieved = set(state.get("retrieved_chunk_ids", []))
        final_draft, verdict = run_compliance(
            draft=draft,
            results=results,
            retrieved_chunk_ids=retrieved,
            allowed_numbers=allowed_numbers,
        )
        log_event("compliance", verdict=verdict.status, issues=verdict.issue_codes)
        # The compliance node ran: record it in the trace (spec 10 sample)
        if "compliance" not in final_draft.agents_used:
            final_draft = final_draft.model_copy(
                update={"agents_used": [*final_draft.agents_used, "compliance"]}
            )
        new_status = status
        if verdict.status == "block":
            new_status = "blocked"
        return {
            "draft_response": final_draft.model_dump(),
            "compliance_result": verdict.model_dump(),
            "allowed_numbers": sorted(allowed_numbers),
            "status": new_status,
        }

    async def finalize_node(state: FinanceState) -> dict[str, Any]:
        """Freeze the final ChatResponse payload (ids added by the service)."""
        draft = DraftResponse.model_validate(state["draft_response"])
        compliance = state.get("compliance_result", {})
        status = state.get("status", "success")
        if compliance.get("status") == "block":
            status = "blocked"
            draft = draft.model_copy(
                update={
                    "answer": (
                        "For safety, this response was withheld: it could not be "
                        "verified against the tool results and retrieved sources. "
                        "Try rephrasing your question."
                    )
                }
            )
        # A failed specialist is never reported as success (spec 10)
        results = state.get("agent_results", [])
        if status == "success" and any(r.get("status") == "error" for r in results):
            status = "partial"
        warnings = list(draft.warnings)
        if status in ("success", "partial"):
            ran = {str(h["agent_name"]) for h in state.get("task_history", [])}
            if note := coverage_note(state["question"], ran):
                warnings.insert(0, note)
        missing = sorted(
            {m for r in results for m in r.get("missing_inputs", [])}
            | set(state.get("plan", {}).get("missing_inputs", []))
        )
        return {
            "final_response": {
                "status": status,
                "answer": draft.answer,
                "calculations": [c.model_dump() for c in draft.calculations],
                "citations": [c.model_dump() for c in draft.citations],
                "data_observations": [o.model_dump() for o in draft.data_observations],
                "agents_used": draft.agents_used,
                "warnings": warnings,
                "assumptions": draft.assumptions,
                "missing_inputs": missing,
                "compliance_issue_codes": compliance.get("issue_codes", []),
                "intents": list(state.get("plan", {}).get("intents", [])),
            }
        }

    # ------------------------------------------------------------- wiring

    graph = StateGraph(FinanceState)
    graph.add_node(VALIDATE, validate_node)
    graph.add_node(SUPERVISOR, supervisor_node)
    graph.add_node(DISPATCH, lambda state: {})  # routing happens on edges
    for specialist in SPECIALIST_NODES:
        graph.add_node(specialist, specialist_node(specialist))
    graph.add_node(SYNTHESIS, synthesis_node)
    graph.add_node(COMPLIANCE, compliance_node)
    graph.add_node(FINALIZE, finalize_node)

    graph.add_edge(START, VALIDATE)
    graph.add_conditional_edges(
        VALIDATE, after_validate, {"supervisor": SUPERVISOR, "synthesis": SYNTHESIS}
    )
    graph.add_edge(SUPERVISOR, DISPATCH)
    graph.add_conditional_edges(
        DISPATCH,
        next_node,
        {**{name: name for name in SPECIALIST_NODES}, "synthesis": SYNTHESIS},
    )
    for specialist in SPECIALIST_NODES:
        graph.add_edge(specialist, DISPATCH)
    graph.add_edge(SYNTHESIS, COMPLIANCE)
    graph.add_edge(COMPLIANCE, FINALIZE)
    graph.add_edge(FINALIZE, END)

    return graph.compile(checkpointer=_checkpointer)


def forget_session(session_id: str) -> None:
    """Drop the checkpoints held for a session."""
    _checkpointer.delete_thread(session_id)


class FinanceOrchestrator:
    """Callable wrapper: chat state in, final response dict out."""

    def __init__(self, container: AppContainer) -> None:
        self._container = container
        self._graph = build_graph(container)

    async def run(self, state: FinanceState) -> dict[str, Any]:
        """Execute the graph. State is JSON-compatible (services are bound
        via closures, not state). The recursion limit bounds total steps;
        GraphRecursionError is caught by the chat service and turned into a
        partial response (spec 4.2)."""
        config = {
            "recursion_limit": self._container.settings.max_graph_steps,
            "configurable": {"thread_id": state.get("session_id", "anonymous")},
        }
        result = await self._graph.ainvoke(dict(state), config=config)
        final = dict(result.get("final_response") or {})
        final["status"] = final.get("status", "error")
        return final
