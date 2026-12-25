"""PyMongo connection helpers for the Twiggy Genie API.

The module opens one client and reuses it. Calling code asks for the
database by name and can ping MongoDB without knowing connection details.
"""

import logging

import certifi
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.core.config import get_database_name, get_mongodb_uri

# Wait up to 10 seconds for DNS SRV/TLS handshake on cloud hosts such as Render -> Atlas.
SERVER_SELECTION_TIMEOUT_MS = 10000
CONNECT_TIMEOUT_MS = 10000

logger = logging.getLogger(__name__)
_client: MongoClient | None = None


def get_client() -> MongoClient:
    """Return the shared MongoDB client, creating it on first use."""
    global _client
    if _client is None:
        uri = get_mongodb_uri()
        client_kwargs: dict[str, object] = {
            "serverSelectionTimeoutMS": SERVER_SELECTION_TIMEOUT_MS,
            "connectTimeoutMS": CONNECT_TIMEOUT_MS,
        }
        if uri.startswith("mongodb+srv://"):
            client_kwargs["tlsCAFile"] = certifi.where()
        _client = MongoClient(uri, **client_kwargs)
    return _client


def get_database() -> Database:
    """Return the configured Twiggy Genie database."""
    return get_client()[get_database_name()]


def ping_database() -> dict:
    """Run MongoDB's ping command. Raises if the server cannot be reached."""
    return get_client().admin.command("ping")


def database_status() -> str:
    """Return 'healthy' when ping works, otherwise 'unhealthy'.

    Connection failures, timeouts, and missing settings are reported as
    a status string without exposing credentials.
    """
    try:
        ping_database()
    except (PyMongoError, RuntimeError, OSError) as error:
        logger.warning(
            "MongoDB health check failed: exception_type=%s code=%s",
            type(error).__name__,
            getattr(error, "code", None),
        )
        return "unhealthy"
    return "healthy"


def ensure_app_indexes(database: Database | None = None) -> None:
    """Create required application indexes for users, carts, confirmations, and orders."""
    db = database if database is not None else get_database()
    db.users.create_index("email", unique=True)
    db.carts.create_index("user_id", unique=True)
    db.order_confirmations.create_index("confirmation_hash", unique=True)
    db.order_confirmations.create_index("user_id")
    db.orders.create_index("order_id", unique=True)
    db.orders.create_index("confirmation_hash", unique=True)
    db.orders.create_index("user_id")
    db.orders.create_index([("status", 1), ("next_transition_at", 1)])
    db.conversations.create_index("conversation_id", unique=True)
    db.conversations.create_index([("user_id", 1), ("updated_at", -1)])
