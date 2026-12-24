"""Service functions for user registration, login, and profile management."""

import secrets
import uuid
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.allergens import canonicalize_allergen_list
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import (
    DietType,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    SignupRequest,
    TokenResponse,
    UserProfileResponse,
    UserProfileUpdate,
)

ALLOWED_PROFILE_UPDATE_FIELDS = frozenset(
    {
        "name",
        "city",
        "diet",
        "allergens",
        "delivery_address",
        "default_budget",
    }
)


def serialize_user(user_doc: dict) -> UserProfileResponse:
    """Convert a MongoDB user document into a public UserProfileResponse."""
    return UserProfileResponse(
        id=str(user_doc["_id"]),
        name=user_doc["name"],
        email=user_doc["email"],
        city=user_doc["city"],
        diet=DietType(user_doc["diet"]),
        allergens=canonicalize_allergen_list(user_doc.get("allergens", [])),
        delivery_address=user_doc.get("delivery_address", ""),
        default_budget=user_doc.get("default_budget"),
        created_at=user_doc["created_at"],
    )


def signup_user(db: Database, payload: SignupRequest) -> TokenResponse:
    """Register a new user with an Argon2 password hash and return a JWT."""
    now = datetime.now(timezone.utc)
    user_doc = {
        "name": payload.name,
        "email": payload.email,
        "password_hash": hash_password(payload.password),
        "city": payload.city,
        "diet": payload.diet.value,
        "allergens": payload.allergens,
        "delivery_address": payload.delivery_address,
        "default_budget": payload.default_budget,
        "created_at": now,
    }
    try:
        result = db.users.insert_one(user_doc)
    except DuplicateKeyError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from error

    user_doc["_id"] = result.inserted_id
    token = create_access_token(str(result.inserted_id))
    return TokenResponse(access_token=token, user=serialize_user(user_doc))


def authenticate_user(db: Database, payload: LoginRequest) -> TokenResponse:
    """Verify email and Argon2 password, returning a JWT and user profile."""
    user_doc = db.users.find_one({"email": payload.email})
    if user_doc is None or not verify_password(payload.password, user_doc.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(str(user_doc["_id"]))
    return TokenResponse(access_token=token, user=serialize_user(user_doc))


def update_user_profile(
    db: Database,
    user_id: ObjectId,
    payload: UserProfileUpdate,
) -> UserProfileResponse:
    """Update only explicitly allowlisted profile fields for the authenticated user."""
    raw_updates = payload.model_dump(exclude_unset=True)
    updates: dict = {}
    for field, value in raw_updates.items():
        if field not in ALLOWED_PROFILE_UPDATE_FIELDS:
            continue
        if isinstance(value, DietType):
            updates[field] = value.value
        else:
            updates[field] = value

    if updates:
        db.users.update_one({"_id": user_id}, {"$set": updates})

    updated_doc = db.users.find_one({"_id": user_id}, {"password_hash": 0})
    if updated_doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    return serialize_user(updated_doc)


def create_eval_user_token(db: Database, payload: EvalTokenRequest) -> EvalTokenResponse:
    """Create a fresh evaluation user in MongoDB and return a signed JWT."""
    now = datetime.now(timezone.utc)
    unique_suffix = uuid.uuid4().hex
    random_password = secrets.token_urlsafe(32)
    user_doc = {
        "name": f"Eval User {unique_suffix[:8]}",
        "email": f"eval-{unique_suffix}@eval.twiggy.local",
        "password_hash": hash_password(random_password),
        "city": payload.city,
        "diet": payload.diet.value,
        "allergens": payload.allergens,
        "delivery_address": "",
        "default_budget": payload.budget,
        "created_at": now,
    }
    result = db.users.insert_one(user_doc)
    token = create_access_token(str(result.inserted_id))
    return EvalTokenResponse(token=token)
