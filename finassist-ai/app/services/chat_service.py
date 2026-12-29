"""Chat service: API request -> graph execution -> ChatResponse.

Owns the session lifecycle: history for follow-ups, session isolation,
request ids, and honest status mapping. Exceptions from the graph are caught
here and mapped to typed errors/partial responses — the API layer never
receives raw exceptions from orchestration.
"""

from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

from langgraph.errors import GraphRecursionError

from app.dependencies import AppContainer
from app.errors import FinAssistError, NotFoundError, ProviderUnavailable
from app.guardrails.input import screen_question
from app.guardrails.pii import mask_numbers, mask_pii
from app.llm.provider import LLMError
from app.models.chat import ChatRequest, ChatResponse, ChatStatus
from app.observability.logging import current_request_id, log_event, metrics
from app.repositories.interfaces import StoredMessage
from app.workflows.graph import FinanceOrchestrator, forget_session
from app.workflows.routing import initial_state


class ChatService:
    def __init__(self, container: AppContainer) -> None:
        self._container = container
        self._orchestrator = FinanceOrchestrator(container)

    async def handle(self, request: ChatRequest) -> ChatResponse:
        """Process one chat turn."""
        request_id = str(uuid4())
        token = current_request_id.set(request_id)
        try:
            return await self._handle(request, request_id)
        finally:
            current_request_id.reset(token)

    async def _handle(self, request: ChatRequest, request_id: str) -> ChatResponse:
        started = time.monotonic()
        # Everything below, including the saved graph state, sees only the masked question.
        question = mask_pii(request.question)
        session_id = request.session_id or str(uuid4())
        sessions = self._container.sessions

        # Session lifecycle: first turn creates the session; later turns
        # require it to exist (no cross-session state sharing, spec 6.3).
        if request.session_id:
            if not sessions.exists(session_id):
                raise NotFoundError(f"session {session_id} not found")
        else:
            sessions.create(session_id)

        profile: dict[str, Any] = {}
        if request.profile_id:
            record = self._container.profiles.get(request.profile_id)
            if record is None:
                raise NotFoundError(f"profile {request.profile_id} not found")
            profile = record.model_dump()

        history = [
            {"question": m.question, "answer": m.answer, "status": m.status}
            for m in self._container.chat_history.history(session_id, limit=4)
        ]

        state = initial_state(
            request_id=request_id,
            session_id=session_id,
            question=question,
            profile=profile,
            scenario_overrides=(
                request.scenario_overrides.model_dump(exclude_none=True)
                if request.scenario_overrides
                else {}
            ),
            mode=self._container.settings.app_mode,
            history=history,
            holdings=[h.model_dump(mode="json", exclude_none=True) for h in request.holdings],
        )

        status: ChatStatus = "error"
        try:
            final = await self._orchestrator.run(state)
            status = _as_chat_status(final.get("status", "success"))
        except GraphRecursionError:
            log_event("graph_limit", request_id=request_id)
            final = {
                "status": "partial",
                "answer": (
                    "The request required more processing steps than allowed. "
                    "Here is the verified information gathered so far; please "
                    "rephrase or split your question."
                ),
                "calculations": [],
                "citations": [],
                "data_observations": [],
                "agents_used": ["supervisor"],
                "warnings": ["Step limit reached; response may be incomplete."],
                "assumptions": [],
                "missing_inputs": [],
            }
            status = "partial"
        except FinAssistError:
            raise
        except LLMError as exc:
            log_event("llm_error", error_class=type(exc).__name__)
            raise ProviderUnavailable("The language model is unavailable right now.") from exc
        except Exception as exc:
            log_event("unhandled_error", error_class=type(exc).__name__)
            raise FinAssistError("Unexpected internal error") from exc

        response = ChatResponse(
            request_id=request_id,
            session_id=session_id,
            question=question,
            status=status,
            answer=mask_numbers(str(final.get("answer", ""))),
            calculations=final.get("calculations", []),
            citations=final.get("citations", []),
            data_observations=final.get("data_observations", []),
            agents_used=final.get("agents_used", []),
            warnings=[mask_numbers(w) for w in final.get("warnings", [])],
            assumptions=final.get("assumptions", []),
            missing_inputs=final.get("missing_inputs", []),
            mode=self._container.settings.app_mode,
        )

        latency_ms = (time.monotonic() - started) * 1000
        metrics.observe_request(
            status=response.status,
            agents=list(response.agents_used),
            intents=list(final.get("intents", [])),
            latency_ms=latency_ms,
            retrieval_hits=len(response.citations),
            compliance_codes=list(final.get("compliance_issue_codes", [])),
        )
        log_event(
            "chat_completed",
            request_id=request_id,
            status=response.status,
            agents=list(response.agents_used),
            latency_ms=round(latency_ms, 1),
            mode=response.mode,
        )

        # Persist a minimal, redacted turn record (no raw internals, spec 12).
        self._container.chat_history.add(
            StoredMessage(
                session_id=session_id,
                request_id=request_id,
                question=_storable_question(question),
                status=response.status,
                answer=response.answer,
                created_at=_now_iso(),
            )
        )
        return response


def _storable_question(question: str) -> str:
    """History is reused in later prompts, so keep PII and refused text out."""
    screen = screen_question(question)
    return screen.sanitized_question if screen.allowed else "[declined request]"


def _as_chat_status(value: str) -> ChatStatus:
    mapping: dict[str, ChatStatus] = {
        "success": "success",
        "clarification_required": "clarification_required",
        "partial": "partial",
        "blocked": "blocked",
        "error": "error",
    }
    return mapping.get(value, "error")


def _now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


def delete_session(container: AppContainer, session_id: str) -> bool:
    """Remove a session and its stored history (DELETE /api/v1/sessions/{id})."""
    existed = container.sessions.delete(session_id)
    if not existed:
        raise NotFoundError(f"session {session_id} not found")
    container.chat_history.delete_for_session(session_id)
    forget_session(session_id)
    return True
