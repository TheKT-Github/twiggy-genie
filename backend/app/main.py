"""FastAPI entry point for the Twiggy Genie API.

Uvicorn loads the application as app.main:app. The health endpoint
checks this process and asks MongoDB to answer a ping.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from app.core.database import database_status, ensure_app_indexes
from app.routes import auth, cart, eval as eval_routes, restaurants, users


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure application MongoDB indexes exist on startup when DB is reachable."""
    try:
        ensure_app_indexes()
    except (PyMongoError, RuntimeError, OSError):
        pass
    yield


# FastAPI() is the application object. Uvicorn loads this as app.main:app
app = FastAPI(
    title="Twiggy Genie API",
    description="Commerce API for Twiggy Genie (Phase 1: Auth, Profiles, Restaurants, Menus, Cart).",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(restaurants.router)
app.include_router(cart.router)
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
