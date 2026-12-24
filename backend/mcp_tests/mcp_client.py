"""Independent MCP Streamable HTTP client using the official Python MCP SDK (2.4.0).

Never imports or directly invokes backend commerce services; all commerce operations
go through /api/eval/token and /mcp over Streamable HTTP.
"""

from contextlib import asynccontextmanager
import json
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


class MCPClientError(RuntimeError):
    """Raised when an MCP tool call or HTTP operation fails."""


class IndependentMCPClient:
    """Official MCP SDK Streamable HTTP client for assessment-style testing."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8000",
        mcp_path: str = "/mcp",
        asgi_app: Any | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.mcp_path = mcp_path if mcp_path.startswith("/") else f"/{mcp_path}"
        self.asgi_app = asgi_app
        self.timeout = timeout

    def _http_kwargs(self, token: str | None = None) -> dict[str, Any]:
        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        kwargs: dict[str, Any] = {"headers": headers, "timeout": self.timeout}
        if self.asgi_app is not None:
            kwargs["transport"] = httpx2.ASGITransport(app=self.asgi_app)
            kwargs["base_url"] = "http://testserver"
        else:
            kwargs["base_url"] = self.base_url
        return kwargs

    async def create_eval_token(
        self,
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = 500,
    ) -> str:
        """Obtain a fresh evaluation Bearer JWT via POST /api/eval/token."""
        payload = {
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        }
        async with httpx2.AsyncClient(**self._http_kwargs()) as client:
            res = await client.post("/api/eval/token", json=payload)
            if res.status_code != 200:
                raise MCPClientError(f"POST /api/eval/token failed with HTTP {res.status_code}.")
            token = res.json().get("token")
            if not token:
                raise MCPClientError("POST /api/eval/token did not return a token.")
            return token

    async def raw_mcp_post(
        self,
        payload: dict[str, Any] | str,
        *,
        token: str | None = None,
    ) -> httpx2.Response:
        """Send a raw HTTP POST to the MCP endpoint (for auth & malformed payload checks)."""
        async with httpx2.AsyncClient(**self._http_kwargs(token=token)) as client:
            if isinstance(payload, str):
                return await client.post(
                    self.mcp_path,
                    content=payload,
                    headers={"Content-Type": "application/json"},
                )
            return await client.post(self.mcp_path, json=payload)

    @asynccontextmanager
    async def connect(self, token: str):
        """Open an authenticated Streamable HTTP MCP ClientSession and initialize it."""
        target_url = (
            f"http://testserver{self.mcp_path}"
            if self.asgi_app is not None
            else f"{self.base_url}{self.mcp_path}"
        )
        async with httpx2.AsyncClient(**self._http_kwargs(token=token)) as http_client:
            async with streamable_http_client(target_url, http_client=http_client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session

    @staticmethod
    async def discover_tools(session: ClientSession) -> list[dict[str, Any]]:
        """Discover tool names, descriptions, and schemas via MCP list_tools."""
        listed = await session.list_tools()
        return [
            {
                "name": t.name,
                "description": t.description or "",
                "input_schema": dict(t.input_schema or {}),
            }
            for t in listed.tools
        ]

    @staticmethod
    async def call_tool_parsed(
        session: ClientSession,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> tuple[bool, dict[str, Any] | str]:
        """Invoke an MCP tool and return `(is_error, parsed_dict_or_error_text)`."""
        result = await session.call_tool(tool_name, arguments or {})
        text_parts = [part.text for part in result.content if hasattr(part, "text")]
        raw_text = "".join(text_parts).strip()
        if result.is_error:
            return True, raw_text or f"Tool '{tool_name}' failed."
        if not raw_text:
            return False, {}
        try:
            return False, json.loads(raw_text)
        except json.JSONDecodeError:
            return False, {"text": raw_text}
