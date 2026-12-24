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


def get_mcp_host() -> str:
    """Host interface for standalone MCP server (default 127.0.0.1)."""
    return os.getenv("MCP_HOST", "127.0.0.1").strip() or "127.0.0.1"


def get_mcp_port() -> int:
    """Port for standalone MCP server (default 8001)."""
    raw = os.getenv("MCP_PORT", "8001").strip()
    try:
        port = int(raw)
    except ValueError as error:
        raise RuntimeError("MCP_PORT must be a valid integer port.") from error
    if not (1 <= port <= 65535):
        raise RuntimeError("MCP_PORT must be between 1 and 65535.")
    return port


def get_mcp_path() -> str:
    """HTTP path for the Streamable HTTP MCP endpoint (default /mcp)."""
    path = os.getenv("MCP_PATH", "/mcp").strip() or "/mcp"
    return path if path.startswith("/") else f"/{path}"


def get_mcp_allowed_hosts() -> list[str]:
    """Allowed Host headers for MCP DNS rebinding protection."""
    raw = os.getenv("MCP_ALLOWED_HOSTS", "").strip()
    if raw:
        return [item.strip() for item in raw.split(",") if item.strip()]
    return ["127.0.0.1:*", "localhost:*", "testserver", "testserver:*"]


def get_gemini_api_key() -> str:
    """Google Gemini API key from environment configuration."""
    return require_env("GEMINI_API_KEY")


def get_gemini_model() -> str:
    """Gemini model name (default gemini-3.5-flash-lite)."""
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"


def get_gemini_timeout_seconds() -> float:
    """Timeout in seconds for Gemini API requests (default 30.0)."""
    raw = os.getenv("GEMINI_TIMEOUT_SECONDS", "30.0").strip()
    try:
        seconds = float(raw)
    except ValueError as error:
        raise RuntimeError("GEMINI_TIMEOUT_SECONDS must be a positive number.") from error
    if seconds <= 0:
        raise RuntimeError("GEMINI_TIMEOUT_SECONDS must be a positive number.")
    return seconds


def get_mcp_server_url() -> str:
    """Streamable HTTP URL for the Twiggy MCP server (defaults to unified FastAPI /mcp)."""
    default_url = f"http://127.0.0.1:8000{get_mcp_path()}"
    return os.getenv("MCP_SERVER_URL", default_url).strip() or default_url


def get_cors_allowed_origins() -> list[str]:
    """Explicitly allowed CORS origins for browser clients (no wildcard)."""
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
    if raw:
        origins = [item.strip() for item in raw.split(",") if item.strip() and item.strip() != "*"]
        if origins:
            return origins
    return ["http://127.0.0.1:5173", "http://localhost:5173"]
