"""Authenticated Streamable HTTP client for connecting Genie to the Twiggy MCP server."""

from contextlib import asynccontextmanager
import json
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.core.config import get_mcp_server_url


class MCPToolExecutionError(RuntimeError):
    """Raised when an MCP tool call fails or returns an error result."""


class TwiggyMCPClient:
    """Connects to the authenticated /mcp Streamable HTTP endpoint with a Bearer JWT."""

    def __init__(
        self,
        bearer_token: str,
        *,
        mcp_url: str | None = None,
        asgi_app: Any | None = None,
    ) -> None:
        self._bearer_token = bearer_token
        self._mcp_url = mcp_url or ("http://testserver/mcp" if asgi_app is not None else get_mcp_server_url())
        self._asgi_app = asgi_app

    @asynccontextmanager
    async def session(self):
        """Open an authenticated Streamable HTTP ClientSession."""
        client_kwargs: dict[str, Any] = {
            "headers": {"Authorization": f"Bearer {self._bearer_token}"},
            "timeout": 30.0,
        }
        if self._asgi_app is not None:
            client_kwargs["transport"] = httpx2.ASGITransport(app=self._asgi_app)
            client_kwargs["base_url"] = "http://testserver"

        async with httpx2.AsyncClient(**client_kwargs) as http_client:
            async with streamable_http_client(
                self._mcp_url,
                http_client=http_client,
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session

    @staticmethod
    async def discover_tools(session: ClientSession) -> list[dict[str, Any]]:
        """Discover registered MCP tools and their input schemas."""
        listed = await session.list_tools()
        return [
            {
                "name": tool.name,
                "description": tool.description or "",
                "input_schema": dict(tool.input_schema or {}),
            }
            for tool in listed.tools
        ]

    @staticmethod
    async def call_tool(
        session: ClientSession,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Invoke an MCP tool and parse its JSON response safely."""
        result = await session.call_tool(tool_name, arguments)
        text_parts = [part.text for part in result.content if hasattr(part, "text")]
        raw_text = "".join(text_parts).strip()

        if result.is_error:
            err_msg = raw_text
            if not err_msg and getattr(result, "structured_content", None):
                err_msg = str(result.structured_content)
            prefix = f"Error executing tool {tool_name}:"
            if err_msg.startswith(prefix):
                err_msg = err_msg[len(prefix) :].strip()
            raise MCPToolExecutionError(err_msg or f"Tool '{tool_name}' failed.")

        if not raw_text:
            structured = getattr(result, "structured_content", None)
            if isinstance(structured, dict):
                return structured
            return {}
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                return parsed
            return {"data": parsed}
        except json.JSONDecodeError:
            return {"text": raw_text}
