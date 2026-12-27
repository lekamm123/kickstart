"""Chat and session routes (spec 10)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.dependencies import AppContainer
from app.models.chat import ChatRequest, ChatResponse
from app.services.chat_service import ChatService, delete_session

router = APIRouter(tags=["chat"])


def _container(request: Request) -> AppContainer:
    getter = request.app.state.get_container
    return getter()


@router.post(
    "/chat",
    response_model=ChatResponse,
    response_model_exclude_none=True,
    responses={
        200: {"description": "Processed turn; status field carries the outcome"},
        422: {"description": "Validation error"},
        404: {"description": "Unknown session or profile"},
        503: {"description": "Required provider unavailable"},
    },
)
async def chat(
    request: ChatRequest,
    container: AppContainer = Depends(_container),
) -> ChatResponse:
    """Run the finance graph for one question (spec Section 10)."""
    return await ChatService(container).handle(request)


@router.delete("/sessions/{session_id}", status_code=204)
async def remove_session(
    session_id: str,
    container: AppContainer = Depends(_container),
) -> Response:
    """Delete a session and its stored history."""
    delete_session(container, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
