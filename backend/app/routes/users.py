"""User profile endpoints scoped to the authenticated user."""

from fastapi import APIRouter, Depends
from pymongo.database import Database

from app.core.database import get_database
from app.core.security import get_current_user
from app.models.user import UserProfileResponse, UserProfileUpdate
from app.services.auth_service import serialize_user, update_user_profile

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Retrieve own user profile",
)
def get_my_profile(current_user: dict = Depends(get_current_user)) -> UserProfileResponse:
    """Return the authenticated user's profile."""
    return serialize_user(current_user)


@router.patch(
    "/me",
    response_model=UserProfileResponse,
    summary="Update own user profile",
)
def patch_my_profile(
    payload: UserProfileUpdate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> UserProfileResponse:
    """Update allowlisted profile fields for the authenticated user only."""
    return update_user_profile(db, current_user["_id"], payload)
