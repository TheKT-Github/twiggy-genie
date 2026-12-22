"""FastAPI entry point for the Twiggy Genie API.

This file creates the web application and registers the first two
read-only endpoints. Later features (auth, MongoDB, MCP, AI) will
plug into this same app object.
"""

from fastapi import FastAPI

# FastAPI() is the application object. Uvicorn loads this as app.main:app
app = FastAPI(title="Twiggy Genie API")


@app.get("/")
def homepage():
    """Return a short welcome payload so callers can confirm the API is up."""
    return {
        "message": "Welcome to Twiggy Genie!",
        "status": "running",
    }


@app.get("/health")
def health():
    """Lightweight liveness check used by monitors and local testing."""
    return {
        "status": "healthy",
    }
