"""Standalone Streamable HTTP runner for the Twiggy Genie MCP server.

From the backend directory:
    .\\.venv\\Scripts\\python.exe -m app.mcp.run
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from pymongo.errors import PyMongoError
import uvicorn

from app.core.config import get_mcp_host, get_mcp_port
from app.core.database import ensure_app_indexes
from app.mcp.server import build_mcp_server, create_mcp_asgi_app

standalone_mcp_server = build_mcp_server()


@asynccontextmanager
async def standalone_lifespan(_app: FastAPI):
    """Ensure indexes exist and run the MCP session manager."""
    try:
        ensure_app_indexes()
    except (PyMongoError, RuntimeError, OSError):
        pass
    async with standalone_mcp_server.session_manager.run():
        yield


standalone_app = FastAPI(
    title="Twiggy Genie MCP Server",
    lifespan=standalone_lifespan,
)
_, _standalone_mcp_asgi = create_mcp_asgi_app(standalone_app, server=standalone_mcp_server)
standalone_app.mount("/", _standalone_mcp_asgi)


def main() -> None:
    """Start Uvicorn for the standalone MCP server."""
    uvicorn.run(
        standalone_app,
        host=get_mcp_host(),
        port=get_mcp_port(),
    )


if __name__ == "__main__":
    main()
