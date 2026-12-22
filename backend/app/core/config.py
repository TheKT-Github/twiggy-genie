"""Load backend settings from environment variables.

Values come from the process environment. If backend/.env exists,
python-dotenv loads it first. Nothing in this file contains a real
password or API key.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# backend/app/core/config.py -> parents[2] is the backend directory.
BACKEND_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BACKEND_DIR / ".env")


def require_env(name: str) -> str:
    """Return one required setting, or raise a clear error if it is missing."""
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise RuntimeError(
            f"{name} is not set. Copy backend/.env.example to backend/.env "
            "and fill in the local values."
        )
    return value.strip()


def get_mongodb_uri() -> str:
    """MongoDB connection string, for example mongodb://127.0.0.1:27017."""
    return require_env("MONGODB_URI")


def get_database_name() -> str:
    """Database name inside the MongoDB server, for example twiggy_genie."""
    return require_env("DATABASE_NAME")


def get_jwt_secret() -> str:
    """Secret key used to sign and verify JWT access tokens."""
    return require_env("JWT_SECRET")


def get_jwt_algorithm() -> str:
    """JWT signing algorithm. Fixed to HS256."""
    return "HS256"


def get_jwt_expire_minutes() -> int:
    """Access token lifetime in minutes (defaults to 60)."""
    raw = os.getenv("JWT_EXPIRE_MINUTES", "60").strip()
    try:
        minutes = int(raw)
    except ValueError as error:
        raise RuntimeError("JWT_EXPIRE_MINUTES must be a positive integer.") from error
    if minutes <= 0:
        raise RuntimeError("JWT_EXPIRE_MINUTES must be a positive integer.")
    return minutes


def get_order_confirmation_ttl_seconds() -> int:
    """Lifetime in seconds for a pending order confirmation (default 600)."""
    raw = os.getenv("ORDER_CONFIRMATION_TTL_SECONDS", "600").strip()
    try:
        seconds = int(raw)
    except ValueError as error:
        raise RuntimeError("ORDER_CONFIRMATION_TTL_SECONDS must be a positive integer.") from error
    if seconds <= 0:
        raise RuntimeError("ORDER_CONFIRMATION_TTL_SECONDS must be a positive integer.")
    return seconds


def get_high_value_threshold() -> int:
    """Order total in rupees above which explicit high-value confirmation is required."""
    raw = os.getenv("ORDER_HIGH_VALUE_THRESHOLD", "2000").strip()
    try:
        threshold = int(raw)
    except ValueError as error:
        raise RuntimeError("ORDER_HIGH_VALUE_THRESHOLD must be a positive integer.") from error
    if threshold <= 0:
        raise RuntimeError("ORDER_HIGH_VALUE_THRESHOLD must be a positive integer.")
    return threshold


def get_order_simulator_enabled() -> bool:
    """Whether the managed background order status simulator is enabled."""
    return os.getenv("ORDER_SIMULATOR_ENABLED", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def get_order_simulator_step_seconds() -> float:
    """Seconds between simulated order status transitions (default 5.0)."""
    raw = os.getenv("ORDER_SIMULATOR_STEP_SECONDS", "5.0").strip()
    try:
        seconds = float(raw)
    except ValueError as error:
        raise RuntimeError("ORDER_SIMULATOR_STEP_SECONDS must be a positive number.") from error
    if seconds <= 0:
        raise RuntimeError("ORDER_SIMULATOR_STEP_SECONDS must be a positive number.")
    return seconds
