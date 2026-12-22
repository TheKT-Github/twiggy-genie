"""Per-request Bearer JWT authentication and ContextVar binding for MCP requests."""

from collections.abc import Callable
from contextvars import ContextVar
import json

from bson import ObjectId
from fastapi import FastAPI, HTTPException
from pymongo.database import Database

from app.core.database import get_database
from app.core.security import decode_access_token

_current_mcp_user: ContextVar[dict | None] = ContextVar("current_mcp_user", default=None)
_current_mcp_db: ContextVar[Database | None] = ContextVar("current_mcp_db", default=None)


def get_mcp_user() -> dict:
    """Return the authenticated user bound to the current MCP request."""
    user = _current_mcp_user.get()
    if user is None:
        raise PermissionError("Authenticated user context is not available.")
    return user


def get_mcp_db() -> Database:
    """Return the MongoDB database bound to the current MCP request."""
    db = _current_mcp_db.get()
    if db is None:
        return get_database()
    return db


def _extract_bearer_token(headers: list[tuple[bytes, bytes]]) -> str | None:
    """Extract a Bearer token from raw ASGI headers without logging it."""
    for raw_key, raw_value in headers:
        if raw_key.lower() == b"authorization":
            value = raw_value.decode("latin-1").strip()
            parts = value.split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                return parts[1].strip()
            return ""
    return None


async def _send_unauthorized(send: Callable, detail: str) -> None:
    """Send an HTTP 401 JSON response for unauthenticated MCP requests."""
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"www-authenticate", b"Bearer"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing Bearer JWT auth on every MCP HTTP request."""

    def __init__(
        self,
        app: Callable,
        *,
        mcp_path: str = "/mcp",
        fastapi_app: FastAPI | None = None,
    ) -> None:
        self.app = app
        self.mcp_path = mcp_path.rstrip("/") or "/mcp"
        self.fastapi_app = fastapi_app

    def _resolve_database(self) -> Database:
        if self.fastapi_app is not None:
            override = self.fastapi_app.dependency_overrides.get(get_database)
            if override is not None:
                return override()
        return get_database()

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_path = scope.get("path", "").rstrip("/") or "/"
        if request_path != self.mcp_path and not request_path.startswith(f"{self.mcp_path}/"):
            await self.app(scope, receive, send)
            return

        token = _extract_bearer_token(scope.get("headers", []))
        if not token:
            await _send_unauthorized(send, "Authentication credentials were not provided.")
            return

        try:
            user_id = decode_access_token(token)
        except HTTPException as error:
            await _send_unauthorized(send, str(error.detail))
            return

        db = self._resolve_database()
        user = db.users.find_one({"_id": ObjectId(user_id)}, {"password_hash": 0})
        if user is None:
            await _send_unauthorized(send, "Authenticated user no longer exists.")
            return

        user_token = _current_mcp_user.set(user)
        db_token = _current_mcp_db.set(db)
        try:
            await self.app(scope, receive, send)
        finally:
            _current_mcp_user.reset(user_token)
            _current_mcp_db.reset(db_token)
