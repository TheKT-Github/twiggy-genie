"""Authenticated API routes for the Genie AI Agent."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.database import Database

from app.agent.gemini_client import GeminiClient, GeminiModelProtocol
from app.agent.orchestrator import (
    get_user_conversation,
    list_user_conversations,
    run_chat_turn,
    stream_chat_turn,
)
from app.core.database import get_database
from app.core.security import get_current_user
from app.models.agent import (
    AgentChatRequest,
    AgentChatResponse,
    ConversationDetailResponse,
    ConversationListResponse,
)

router = APIRouter(prefix="/api/agent", tags=["Agent"])
_bearer_scheme = HTTPBearer(auto_error=False)


def get_gemini_client() -> GeminiModelProtocol:
    """FastAPI dependency returning the Gemini client (overrideable in tests)."""
    return GeminiClient()


def get_mcp_asgi_app_override() -> object | None:
    """Optional ASGI app override for in-process MCP testing (None in production)."""
    return None


def _extract_token(credentials: HTTPAuthorizationCredentials | None) -> str:
    return credentials.credentials if credentials is not None else ""


@router.post(
    "/chat",
    response_model=AgentChatResponse,
    summary="Send a natural-language message to Genie (supports JSON and SSE streaming)",
)
async def post_agent_chat(
    payload: AgentChatRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Database = Depends(get_database),
    gemini_client: GeminiModelProtocol = Depends(get_gemini_client),
    mcp_asgi_app: object | None = Depends(get_mcp_asgi_app_override),
):
    """Run a Genie multi-turn chat request using Gemini and the Twiggy MCP server."""
    token = _extract_token(credentials)
    accepts_sse = "text/event-stream" in request.headers.get("accept", "").lower()

    if payload.stream or accepts_sse:
        generator = stream_chat_turn(
            db=db,
            user=current_user,
            bearer_token=token,
            payload=payload,
            gemini_client=gemini_client,
            mcp_asgi_app=mcp_asgi_app,
        )
        return StreamingResponse(generator, media_type="text/event-stream")

    return await run_chat_turn(
        db=db,
        user=current_user,
        bearer_token=token,
        payload=payload,
        gemini_client=gemini_client,
        mcp_asgi_app=mcp_asgi_app,
    )


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    summary="List the authenticated user's Genie conversations",
)
def get_conversations(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> ConversationListResponse:
    """Return conversation summaries owned by the authenticated user."""
    return list_user_conversations(db, current_user)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Get a single Genie conversation by ID",
)
def get_conversation(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> ConversationDetailResponse:
    """Return full message history and pending confirmation for one conversation."""
    return get_user_conversation(db, current_user, conversation_id)
