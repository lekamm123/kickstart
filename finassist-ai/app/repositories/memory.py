"""In-memory repositories (P0 default; restart clears them — documented).

Thread-safe via locks. Used by demo mode, all tests, and any deployment that
does not opt into durable storage (PostgreSQL backend is a deferred P1 item).
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from uuid import uuid4

from app.errors import NotFoundError
from app.models.profile import ProfileRecord, ProfileUpdate, UserProfile
from app.repositories.interfaces import StoredMessage


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class InMemoryProfileRepository:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._profiles: dict[str, ProfileRecord] = {}

    def create(self, profile: UserProfile) -> ProfileRecord:
        record = ProfileRecord(
            **profile.model_dump(),
            profile_id=str(uuid4()),
            created_at=_now_iso(),
            updated_at=_now_iso(),
        )
        with self._lock:
            self._profiles[record.profile_id] = record
        return record

    def get(self, profile_id: str) -> ProfileRecord | None:
        with self._lock:
            return self._profiles.get(profile_id)

    def update(self, profile_id: str, patch: ProfileUpdate) -> ProfileRecord | None:
        with self._lock:
            record = self._profiles.get(profile_id)
            if record is None:
                return None
            updates = patch.model_dump(exclude_unset=True, exclude_none=True)
            merged = {**record.model_dump(), **updates}
            merged["updated_at"] = _now_iso()
            # Full revalidation of the merged record (cross-field rules apply)
            updated = ProfileRecord.model_validate(merged)
            self._profiles[profile_id] = updated
            return updated

    def delete(self, profile_id: str) -> bool:
        with self._lock:
            existed = profile_id in self._profiles
            self._profiles.pop(profile_id, None)
            return existed


class InMemorySessionRepository:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: set[str] = set()

    def create(self, session_id: str) -> None:
        with self._lock:
            self._sessions.add(session_id)

    def exists(self, session_id: str) -> bool:
        with self._lock:
            return session_id in self._sessions

    def delete(self, session_id: str) -> bool:
        with self._lock:
            existed = session_id in self._sessions
            self._sessions.discard(session_id)
            return existed

    def count(self) -> int:
        with self._lock:
            return len(self._sessions)


class InMemoryChatMessageRepository:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._messages: dict[str, list[StoredMessage]] = {}

    def add(self, message: StoredMessage) -> None:
        with self._lock:
            self._messages.setdefault(message.session_id, []).append(message)

    def history(self, session_id: str, limit: int = 10) -> list[StoredMessage]:
        with self._lock:
            msgs = list(self._messages.get(session_id, []))
        return msgs[-limit:]

    def delete_for_session(self, session_id: str) -> int:
        with self._lock:
            msgs = self._messages.pop(session_id, [])
            return len(msgs)


def require_profile(repo: InMemoryProfileRepository, profile_id: str) -> ProfileRecord:
    """Fetch-or-404 helper shared by API routes."""
    record = repo.get(profile_id)
    if record is None:
        raise NotFoundError(f"profile {profile_id} not found")
    return record
