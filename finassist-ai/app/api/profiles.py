"""Profile CRUD routes (spec 10, FR-01)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.dependencies import AppContainer
from app.models.profile import ProfileRecord, ProfileUpdate, UserProfile
from app.services.profile_service import ProfileService

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _container(request: Request) -> AppContainer:
    return request.app.state.get_container()


def _service(container: AppContainer) -> ProfileService:
    return ProfileService(container)


@router.post(
    "",
    response_model=ProfileRecord,
    status_code=201,
    responses={422: {"description": "Validation error"}},
)
async def create_profile(
    profile: UserProfile, container: AppContainer = Depends(_container)
) -> ProfileRecord:
    """Create a validated synthetic profile."""
    return _service(container).create(profile)


@router.get(
    "/{profile_id}",
    response_model=ProfileRecord,
    responses={404: {"description": "Unknown profile"}},
)
async def get_profile(
    profile_id: str, container: AppContainer = Depends(_container)
) -> ProfileRecord:
    return _service(container).get(profile_id)


@router.patch(
    "/{profile_id}",
    response_model=ProfileRecord,
    responses={404: {"description": "Unknown profile"}, 422: {"description": "Invalid merge"}},
)
async def update_profile(
    profile_id: str,
    patch: ProfileUpdate,
    container: AppContainer = Depends(_container),
) -> ProfileRecord:
    return _service(container).update(profile_id, patch)


@router.delete(
    "/{profile_id}", status_code=204, responses={404: {"description": "Unknown profile"}}
)
async def delete_profile(
    profile_id: str, container: AppContainer = Depends(_container)
) -> Response:
    _service(container).delete(profile_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
