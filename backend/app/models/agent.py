"""Pydantic schemas for the Genie AI Agent chat and conversation endpoints."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ToolEvent(BaseModel):
    """Structured record of an MCP tool invocation during an agent turn."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: str  # "success" | "error" | "blocked"
    result: dict[str, Any] | None = None
    error: str | None = None
    duration_ms: int | None = None


class PendingConfirmationState(BaseModel):
    """Server-tracked order preview awaiting explicit user confirmation."""

    confirmation_id: str
    restaurant_id: str
    restaurant_name: str
    total: int
    subtotal: int
    delivery_fee: int
    eta_minutes: int
    requires_high_value_confirmation: bool = False
    exceeds_default_budget: bool = False
    default_budget: int | None = None
    max_total: int | None = None
    cart_snapshot: dict[str, Any]
    expires_at: datetime


class AgentChatRequest(BaseModel):
    """Payload for sending a natural-language message to Genie."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)
    stream: bool = False


class AgentChatResponse(BaseModel):
    """Non-streaming response from Genie."""

    conversation_id: str
    reply: str
    tool_events: list[ToolEvent] = Field(default_factory=list)
    pending_confirmation: PendingConfirmationState | None = None
    token_usage: dict[str, int] | None = None


class ConversationMessage(BaseModel):
    """Single message persisted in a user's conversation."""

    role: str  # "user" | "assistant"
    content: str
    tool_events: list[ToolEvent] = Field(default_factory=list)
    created_at: datetime


class ConversationSummary(BaseModel):
    """Summary metadata for listing a user's conversations."""

    conversation_id: str
    title: str
    message_count: int
    has_pending_confirmation: bool = False
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    """List of conversations owned by the authenticated user."""

    count: int
    conversations: list[ConversationSummary]


class ConversationDetailResponse(BaseModel):
    """Full conversation history and pending confirmation state for the owning user."""

    conversation_id: str
    user_id: str
    title: str
    messages: list[ConversationMessage] = Field(default_factory=list)
    pending_confirmation: PendingConfirmationState | None = None
    created_at: datetime
    updated_at: datetime
