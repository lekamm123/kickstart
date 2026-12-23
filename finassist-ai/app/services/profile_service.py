"""Profile service: CRUD with full revalidation on update (FR-01)."""

from __future__ import annotations

from app.dependencies import AppContainer
from app.errors import NotFoundError
from app.models.profile import ProfileRecord, ProfileUpdate, UserProfile


class ProfileService:
    def __init__(self, container: AppContainer) -> None:
        self._profiles = container.profiles

    def create(self, profile: UserProfile) -> ProfileRecord:
        return self._profiles.create(profile)

    def get(self, profile_id: str) -> ProfileRecord:
        record = self._profiles.get(profile_id)
        if record is None:
            raise NotFoundError(f"profile {profile_id} not found")
        return record

    def update(self, profile_id: str, patch: ProfileUpdate) -> ProfileRecord:
        """PATCH semantics: merge supplied fields, then revalidate the whole
        record (including cross-field rules like retirement_age > age)."""
        current = self._profiles.get(profile_id)
        if current is None:
            raise NotFoundError(f"profile {profile_id} not found")

        merged_data = current.model_dump(exclude={"profile_id", "created_at", "updated_at"})
        for field, value in patch.model_dump(exclude_unset=True).items():
            if value is not None or field == "financial_goals":
                merged_data[field] = value
        UserProfile.model_validate(merged_data)  # full revalidation; raises 422

        record = self._profiles.update(profile_id, patch)
        if record is None:
            raise NotFoundError(f"profile {profile_id} not found")
        return record

    def delete(self, profile_id: str) -> bool:
        if not self._profiles.delete(profile_id):
            raise NotFoundError(f"profile {profile_id} not found")
        return True
