"""Repository interfaces (spec 4.3: persistence decoupled from agents).

The MVP ships an in-memory implementation; a PostgreSQL implementation is a
documented deferred item (docs/decisions.md). All ids are server-generated
UUIDs; timestamps are UTC ISO-8601.
"""

from __future__ import annotations

from typing import Protocol

from app.models.chat import ChatStatus
from app.models.profile import ProfileRecord, ProfileUpdate, UserProfile


class ProfileRepository(Protocol):
    """CRUD for synthetic profiles."""

    def create(self, profile: UserProfile) -> ProfileRecord: ...
    def get(self, profile_id: str) -> ProfileRecord | None: ...
    def update(self, profile_id: str, patch: ProfileUpdate) -> ProfileRecord | None: ...
    def delete(self, profile_id: str) -> bool: ...


class StoredMessage:
    """One stored turn (session-scoped). Kept minimal: no raw LLM internals."""

    __slots__ = ("answer", "created_at", "question", "request_id", "session_id", "status")

    def __init__(
        self,
        *,
        session_id: str,
        request_id: str,
        question: str,
        status: ChatStatus,
        answer: str,
        created_at: str,
    ) -> None:
        self.session_id = session_id
        self.request_id = request_id
        self.question = question
        self.status = status
        self.answer = answer
        self.created_at = created_at


class SessionRepository(Protocol):
    """Session lifecycle: existence, listing, deletion."""

    def create(self, session_id: str) -> None: ...
    def exists(self, session_id: str) -> bool: ...
    def delete(self, session_id: str) -> bool: ...
    def count(self) -> int: ...


class ChatMessageRepository(Protocol):
    """Conversation history per session (follow-up context)."""

    def add(self, message: StoredMessage) -> None: ...
    def history(self, session_id: str, limit: int = 10) -> list[StoredMessage]: ...
    def delete_for_session(self, session_id: str) -> int: ...
