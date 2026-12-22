"""Pydantic schemas for user authentication and profile management."""

import re
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class DietType(str, Enum):
    """Allowed dietary preferences for a user profile."""

    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


def normalize_allergen_list(values: list[str]) -> list[str]:
    """Normalize allergen strings to lowercase, trimmed, deduplicated values."""
    normalized: list[str] = []
    seen: set[str] = set()
    for item in values:
        cleaned = item.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    return normalized


class SignupRequest(BaseModel):
    """Payload for registering a new user account."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    city: str = Field(..., min_length=1, max_length=80)
    diet: DietType = DietType.VEG
    allergens: list[str] = Field(default_factory=list)
    delivery_address: str = Field(default="", max_length=300)
    default_budget: int | None = Field(default=None, gt=0)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not EMAIL_PATTERN.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned

    @field_validator("name", "city", "delivery_address")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergen_list(value)


class LoginRequest(BaseModel):
    """Payload for authenticating an existing user."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not EMAIL_PATTERN.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned


class UserProfileResponse(BaseModel):
    """Public user profile returned by API endpoints (never includes password_hash)."""

    id: str
    name: str
    email: str
    city: str
    diet: DietType
    allergens: list[str]
    delivery_address: str
    default_budget: int | None = None
    created_at: datetime


class UserProfileUpdate(BaseModel):
    """Explicit allowlist of fields a user can update on their own profile."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    city: str | None = Field(default=None, min_length=1, max_length=80)
    diet: DietType | None = None
    allergens: list[str] | None = None
    delivery_address: str | None = Field(default=None, max_length=300)
    default_budget: int | None = Field(default=None, gt=0)

    @field_validator("name", "city", "delivery_address")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("allergens")
    @classmethod
    def clean_optional_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_allergen_list(value)


class TokenResponse(BaseModel):
    """Authentication response containing a JWT bearer token and user profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserProfileResponse


class EvalTokenRequest(BaseModel):
    """Request payload for creating an isolated evaluation user and JWT."""

    model_config = ConfigDict(extra="forbid")

    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=80)
    budget: int | None = Field(default=None, gt=0)

    @field_validator("city")
    @classmethod
    def strip_city(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("City must not be empty.")
        return cleaned

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergen_list(value)


class EvalTokenResponse(BaseModel):
    """Exact response contract for POST /api/eval/token."""

    token: str
