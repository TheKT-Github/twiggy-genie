"""Authentication endpoints: signup, login, and current user."""

from fastapi import APIRouter, Depends, status
from pymongo.database import Database

from app.core.database import get_database
from app.core.security import get_current_user
from app.models.user import LoginRequest, SignupRequest, TokenResponse, UserProfileResponse
from app.services.auth_service import authenticate_user, serialize_user, signup_user

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post(
    "/signup",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def signup(payload: SignupRequest, db: Database = Depends(get_database)) -> TokenResponse:
    """Create a new user with an Argon2 password hash and return a JWT."""
    return signup_user(db, payload)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in with email and password",
)
def login(payload: LoginRequest, db: Database = Depends(get_database)) -> TokenResponse:
    """Authenticate an existing user and return a JWT."""
    return authenticate_user(db, payload)


@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Get the authenticated user's profile",
)
def me(current_user: dict = Depends(get_current_user)) -> UserProfileResponse:
    """Return the authenticated user's profile without password_hash."""
    return serialize_user(current_user)
