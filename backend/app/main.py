"""FastAPI entry point for the Twiggy Genie API.

Uvicorn loads the application as app.main:app. The health endpoint
checks this process and asks MongoDB to answer a ping.
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from app.core.config import get_cors_allowed_origins
from app.core.database import database_status, ensure_app_indexes
from app.mcp.server import build_mcp_server, create_mcp_asgi_app
from app.routes import agent, auth, cart, eval as eval_routes, orders, restaurants, users
from app.services.order_simulator import order_simulator

logger = logging.getLogger(__name__)
mcp_server = build_mcp_server()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure application MongoDB indexes exist and manage simulator + MCP session manager."""
    try:
        ensure_app_indexes()
    except (PyMongoError, RuntimeError, OSError) as error:
        logger.warning(
            "Startup index initialization skipped: exception_type=%s code=%s",
            type(error).__name__,
            getattr(error, "code", None),
        )
    order_simulator.start()
    try:
        async with mcp_server.session_manager.run():
            yield
    finally:
        await order_simulator.stop()


# FastAPI() is the application object. Uvicorn loads this as app.main:app
app = FastAPI(
    title="Twiggy Genie API",
    description="Commerce API and remote MCP server for Twiggy Genie.",
    version="0.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(restaurants.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(agent.router)
app.include_router(eval_routes.router)


@app.get("/")
def homepage():
    """Return a short welcome payload so callers can confirm the API is up."""
    return {
        "message": "Welcome to Twiggy Genie!",
        "status": "running",
    }


@app.get("/health")
def health():
    """Report whether the API process and MongoDB are healthy.

    A database outage returns HTTP 503 and a JSON body. It does not
    raise an unhandled error.
    """
    database = database_status()
    api_and_database_ok = database == "healthy"
    body = {
        "status": "healthy" if api_and_database_ok else "unhealthy",
        "api": "healthy",
        "database": database,
    }
    status_code = 200 if api_and_database_ok else 503
    return JSONResponse(status_code=status_code, content=body)


# Mount the authenticated Streamable HTTP MCP endpoint (/mcp) after REST routes.
_, _mcp_asgi_app = create_mcp_asgi_app(app, server=mcp_server)
app.mount("/", _mcp_asgi_app)
