"""Multi-turn conversation orchestrator connecting Gemini with the Twiggy MCP server."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
import json
import secrets
import time
from typing import Any

from fastapi import HTTPException, status
from pymongo.database import Database

from app.agent.gemini_client import (
    GeminiClient,
    GeminiModelProtocol,
    GeminiProviderError,
)
from app.agent.guardrails import (
    build_system_instruction,
    extract_explicit_budget,
    has_trusted_placement_prompt_context,
    sanitize_tool_arguments,
    sanitize_untrusted_tool_output,
    validate_place_order_gate,
    wrap_untrusted_function_response,
)
from app.agent.mcp_client import MCPToolExecutionError, TwiggyMCPClient
from app.services.preference_memory_service import build_user_preference_memory
from app.models.agent import (
    AgentChatRequest,
    AgentChatResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationMessage,
    ConversationSummary,
    PendingConfirmationState,
    ToolEvent,
)

MAX_TOOL_ROUNDS = 8
MAX_HISTORY_MESSAGES = 20


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _load_or_create_conversation(
    db: Database,
    user_id: str,
    conversation_id: str | None,
    first_message: str,
) -> dict:
    """Fetch an existing user-owned conversation or create a new one."""
    now = datetime.now(timezone.utc)
    if conversation_id:
        doc = db.conversations.find_one(
            {"conversation_id": conversation_id, "user_id": user_id}
        )
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Conversation '{conversation_id}' not found.",
            )
        return doc

    new_id = f"CONV-{secrets.token_hex(6).upper()}"
    title = first_message.strip()[:60] or "New Conversation"
    new_doc = {
        "conversation_id": new_id,
        "user_id": user_id,
        "title": title,
        "messages": [],
        "pending_confirmation": None,
        "explicit_max_total": None,
        "contextual_confirm_open": False,
        "created_at": now,
        "updated_at": now,
    }
    db.conversations.insert_one(new_doc)
    return new_doc


def _parse_pending_confirmation(raw: dict | None) -> PendingConfirmationState | None:
    if not raw:
        return None
    pending = PendingConfirmationState(**raw)
    if _ensure_utc(pending.expires_at) <= datetime.now(timezone.utc):
        return None
    return pending


def _build_gemini_contents(
    history_messages: list[dict],
    current_user_message: str,
) -> list[dict[str, Any]]:
    """Build Gemini turn contents from stored conversation messages."""
    contents: list[dict[str, Any]] = []
    for msg in history_messages[-MAX_HISTORY_MESSAGES:]:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(
            {
                "role": role,
                "parts": [{"type": "text", "text": msg["content"]}],
            }
        )
    contents.append(
        {
            "role": "user",
            "parts": [{"type": "text", "text": current_user_message}],
        }
    )
    return contents


def _build_pending_from_preview(
    preview_result: dict[str, Any],
    user: dict,
) -> PendingConfirmationState:
    """Create PendingConfirmationState from a preview_order MCP result."""
    budget = user.get("default_budget")
    total = int(preview_result["total"])
    exceeds_budget = budget is not None and total > int(budget)
    expires_raw = preview_result["expires_at"]
    expires_at = (
        datetime.fromisoformat(expires_raw)
        if isinstance(expires_raw, str)
        else expires_raw
    )
    return PendingConfirmationState(
        confirmation_id=preview_result["confirmation_id"],
        restaurant_id=preview_result["restaurant_id"],
        restaurant_name=preview_result["restaurant_name"],
        total=total,
        subtotal=int(preview_result["subtotal"]),
        delivery_fee=int(preview_result["delivery_fee"]),
        eta_minutes=int(preview_result["eta_minutes"]),
        requires_high_value_confirmation=bool(
            preview_result.get("requires_high_value_confirmation", False)
        ),
        exceeds_default_budget=exceeds_budget,
        default_budget=int(budget) if budget is not None else None,
        max_total=preview_result.get("max_total"),
        cart_snapshot={
            "restaurant_id": preview_result["restaurant_id"],
            "items": [
                {
                    "dish_id": item["dish_id"],
                    "quantity": int(item["quantity"]),
                    "unit_price": int(item["unit_price"]),
                }
                for item in preview_result.get("items", [])
            ],
        },
        expires_at=expires_at,
    )


def _append_budget_or_high_value_notice(
    reply: str,
    pending: PendingConfirmationState | None,
    preview_called_this_turn: bool,
) -> str:
    """Ensure budget and >₹2,000 confirmation notices are always surfaced clearly."""
    if not preview_called_this_turn or pending is None:
        return reply

    notes: list[str] = []
    if pending.exceeds_default_budget and pending.default_budget is not None:
        notes.append(
            f"Note: Order total (₹{pending.total}) exceeds your default budget of ₹{pending.default_budget}."
        )
    if pending.requires_high_value_confirmation:
        notes.append(
            f"High-value order confirmation required: Total is ₹{pending.total} (above ₹2,000). "
            "Please reply with explicit confirmation (for example: 'Yes, confirm the order') to proceed."
        )
    if not notes:
        return reply
    return f"{reply}\n\n" + "\n".join(notes)


async def _execute_chat_turn(
    *,
    db: Database,
    user: dict,
    bearer_token: str,
    payload: AgentChatRequest,
    gemini_client: GeminiModelProtocol,
    mcp_asgi_app: Any | None = None,
    event_callback: Any | None = None,
) -> AgentChatResponse:
    """Execute one multi-turn conversation step using Gemini and real MCP tools."""
    user_id = str(user["_id"])
    conv_doc = _load_or_create_conversation(
        db, user_id, payload.conversation_id, payload.message
    )
    conversation_id = conv_doc["conversation_id"]
    pending = _parse_pending_confirmation(conv_doc.get("pending_confirmation"))
    explicit_max_total = extract_explicit_budget(
        payload.message,
        conv_doc.get("explicit_max_total"),
    )
    preference_memory = build_user_preference_memory(db, user)
    history_messages = conv_doc.get("messages", [])
    # Only the immediately preceding persisted message may provide short-confirmation context;
    # never scan past trailing user/tool/system/malformed entries to find an older preview prompt.
    last_message = history_messages[-1] if isinstance(history_messages, list) and history_messages else None
    raw_previous_assistant = (
        last_message
        if isinstance(last_message, dict) and last_message.get("role") == "assistant"
        else None
    )

    # Atomically consume any open short-confirmation window BEFORE invoking Gemini or MCP.
    # This guarantees that a failed/cancelled/overlapping intervening turn closes the window
    # without deleting pending_confirmation (so explicit confirmations preserve existing policy).
    previous_conv_state = db.conversations.find_one_and_update(
        {"conversation_id": conversation_id, "user_id": user_id},
        {"$set": {"contextual_confirm_open": False, "updated_at": datetime.now(timezone.utc)}},
    )
    contextual_window_was_open = (
        isinstance(previous_conv_state, dict)
        and previous_conv_state.get("contextual_confirm_open") is True
    )
    previous_assistant_message = (
        raw_previous_assistant if contextual_window_was_open else None
    )

    contents = _build_gemini_contents(history_messages, payload.message)
    tool_events: list[ToolEvent] = []
    failed_tool_calls: dict[tuple[str, str], str] = {}
    failed_preview_budget: tuple[int, str] | None = None
    preview_called_this_turn = False
    final_reply = ""
    gemini_request_count = 0
    accumulated_usage: dict[str, int] | None = None

    mcp_client = TwiggyMCPClient(bearer_token, asgi_app=mcp_asgi_app)
    provider_error: GeminiProviderError | None = None
    async with mcp_client.session() as session:
        tool_schemas = await mcp_client.discover_tools(session)

        for _round in range(MAX_TOOL_ROUNDS):
            system_instruction = build_system_instruction(
                user,
                pending,
                explicit_max_total=explicit_max_total,
                preference_memory=preference_memory,
            )
            gemini_request_count += 1
            try:
                turn = await gemini_client.generate(
                    system_instruction=system_instruction,
                    contents=contents,
                    tool_schemas=tool_schemas,
                )
            except GeminiProviderError as error:
                provider_error = error
                break

            turn_usage = getattr(turn, "usage_metadata", None)
            if isinstance(turn_usage, dict):
                if accumulated_usage is None:
                    accumulated_usage = {
                        "gemini_request_count": 0,
                        "prompt_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 0,
                        "cached_tokens": 0,
                        "thinking_tokens": 0,
                    }
                for key in (
                    "prompt_tokens",
                    "output_tokens",
                    "total_tokens",
                    "cached_tokens",
                    "thinking_tokens",
                ):
                    accumulated_usage[key] += int(turn_usage.get(key, 0))
            if accumulated_usage is not None:
                accumulated_usage["gemini_request_count"] = gemini_request_count

            if not turn.function_calls:
                final_reply = turn.text or "I'm ready to help with your order."
                break

            raw_parts = getattr(turn, "raw_parts", None)
            if raw_parts:
                contents.append({"role": "model", "raw_parts": list(raw_parts)})
            else:
                contents.append(
                    {
                        "role": "model",
                        "parts": [
                            {
                                "type": "function_call",
                                "name": fc.name,
                                "args": fc.args,
                            }
                            for fc in turn.function_calls
                        ],
                    }
                )

            response_parts: list[dict[str, Any]] = []
            for fc in turn.function_calls:
                args = sanitize_tool_arguments(dict(fc.args))
                if event_callback is not None:
                    await event_callback("tool_start", {"tool_name": fc.name, "arguments": args})

                if fc.name == "preview_order" and explicit_max_total is not None:
                    requested_max = args.get("max_total")
                    args["max_total"] = (
                        min(int(requested_max), explicit_max_total)
                        if requested_max is not None
                        else explicit_max_total
                    )

                started = time.perf_counter()
                if fc.name == "place_order":
                    allowed, block_reason, sanitized_args = validate_place_order_gate(
                        user_message=payload.message,
                        pending=pending,
                        preview_called_this_turn=preview_called_this_turn,
                        requested_args=args,
                        user_default_budget=user.get("default_budget"),
                        explicit_max_total=explicit_max_total,
                        previous_assistant_message=previous_assistant_message,
                    )
                    if not allowed:
                        duration_ms = int((time.perf_counter() - started) * 1000)
                        event = ToolEvent(
                            tool_name=fc.name,
                            arguments=args,
                            status="blocked",
                            error=block_reason,
                            duration_ms=duration_ms,
                        )
                        tool_events.append(event)
                        if event_callback is not None:
                            await event_callback("tool_result", event.model_dump(mode="json"))
                        response_parts.append(
                            {
                                "type": "function_response",
                                "name": fc.name,
                                "response": {"error": block_reason},
                            }
                        )
                        continue
                    args = sanitized_args

                call_key = (fc.name, json.dumps(args, sort_keys=True, default=str))
                equivalent_budget_error = None
                if (
                    fc.name == "preview_order"
                    and failed_preview_budget is not None
                    and args.get("max_total") is not None
                    and int(args["max_total"]) <= failed_preview_budget[0]
                ):
                    equivalent_budget_error = failed_preview_budget[1]

                if call_key in failed_tool_calls or equivalent_budget_error is not None:
                    prior_error = equivalent_budget_error or failed_tool_calls[call_key]
                    repeat_reason = (
                        f"Blocked repeated identical call to {fc.name}: {prior_error} "
                        "Do not retry this exact call; explain the reason to the user, "
                        "offer a cheaper compatible alternative, or ask if they want to adjust their cart or budget."
                    )
                    duration_ms = int((time.perf_counter() - started) * 1000)
                    event = ToolEvent(
                        tool_name=fc.name,
                        arguments=args,
                        status="blocked",
                        error=repeat_reason,
                        duration_ms=duration_ms,
                    )
                    tool_events.append(event)
                    if event_callback is not None:
                        await event_callback("tool_result", event.model_dump(mode="json"))
                    response_parts.append(
                        {
                            "type": "function_response",
                            "name": fc.name,
                            "response": {"error": repeat_reason},
                        }
                    )
                    continue

                try:
                    raw_result = await mcp_client.call_tool(session, fc.name, args)
                    safe_result = sanitize_untrusted_tool_output(fc.name, raw_result)
                    duration_ms = int((time.perf_counter() - started) * 1000)

                    if fc.name == "preview_order":
                        preview_called_this_turn = True
                        pending = _build_pending_from_preview(raw_result, user)
                    elif fc.name in {"add_to_cart", "place_order"}:
                        pending = None
                        failed_preview_budget = None
                        # Cart/order state changed; allow fresh preview/place attempts if needed.
                        failed_tool_calls = {
                            k: v
                            for k, v in failed_tool_calls.items()
                            if k[0] not in {"preview_order", "place_order"}
                        }

                    event = ToolEvent(
                        tool_name=fc.name,
                        arguments=args,
                        status="success",
                        result=safe_result,
                        duration_ms=duration_ms,
                    )
                    tool_events.append(event)
                    if event_callback is not None:
                        await event_callback("tool_result", event.model_dump(mode="json"))
                    response_parts.append(
                        {
                            "type": "function_response",
                            "name": fc.name,
                            "response": wrap_untrusted_function_response(fc.name, safe_result),
                        }
                    )
                except MCPToolExecutionError as error:
                    duration_ms = int((time.perf_counter() - started) * 1000)
                    error_text = str(error)
                    failed_tool_calls[call_key] = error_text
                    if (
                        fc.name == "preview_order"
                        and args.get("max_total") is not None
                        and "exceeds your explicit maximum budget" in error_text
                    ):
                        failed_preview_budget = (int(args["max_total"]), error_text)
                    if fc.name == "place_order":
                        pending = None
                    event = ToolEvent(
                        tool_name=fc.name,
                        arguments=args,
                        status="error",
                        error=error_text,
                        duration_ms=duration_ms,
                    )
                    tool_events.append(event)
                    if event_callback is not None:
                        await event_callback("tool_result", event.model_dump(mode="json"))
                    response_parts.append(
                        {
                            "type": "function_response",
                            "name": fc.name,
                            "response": {"error": str(error)},
                        }
                    )

            contents.append({"role": "user", "parts": response_parts})
        else:
            final_reply = (
                "I reached the maximum number of tool steps for this request. "
                "Please let me know how you would like to proceed."
            )

    if provider_error is not None:
        raise HTTPException(
            status_code=provider_error.status_code,
            detail=str(provider_error),
        ) from provider_error

    final_reply = _append_budget_or_high_value_notice(
        final_reply, pending, preview_called_this_turn
    )

    now = datetime.now(timezone.utc)
    user_msg_doc = {
        "role": "user",
        "content": payload.message,
        "tool_events": [],
        "created_at": now,
    }
    assistant_msg_doc = {
        "role": "assistant",
        "content": final_reply,
        "tool_events": [ev.model_dump(mode="json") for ev in tool_events],
        "created_at": now,
    }

    next_contextual_confirm_open = bool(
        preview_called_this_turn
        and pending is not None
        and has_trusted_placement_prompt_context(assistant_msg_doc)
    )

    db.conversations.update_one(
        {"conversation_id": conversation_id, "user_id": user_id},
        {
            "$push": {"messages": {"$each": [user_msg_doc, assistant_msg_doc]}},
            "$set": {
                "pending_confirmation": (
                    pending.model_dump(mode="json") if pending is not None else None
                ),
                "explicit_max_total": explicit_max_total,
                "contextual_confirm_open": next_contextual_confirm_open,
                "updated_at": now,
            },
        },
    )

    return AgentChatResponse(
        conversation_id=conversation_id,
        reply=final_reply,
        tool_events=tool_events,
        pending_confirmation=pending,
        token_usage=accumulated_usage,
    )


async def run_chat_turn(
    *,
    db: Database,
    user: dict,
    bearer_token: str,
    payload: AgentChatRequest,
    gemini_client: GeminiModelProtocol | None = None,
    mcp_asgi_app: Any | None = None,
) -> AgentChatResponse:
    """Run a non-streaming Genie chat turn."""
    client = gemini_client if gemini_client is not None else GeminiClient()
    return await _execute_chat_turn(
        db=db,
        user=user,
        bearer_token=bearer_token,
        payload=payload,
        gemini_client=client,
        mcp_asgi_app=mcp_asgi_app,
    )


async def stream_chat_turn(
    *,
    db: Database,
    user: dict,
    bearer_token: str,
    payload: AgentChatRequest,
    gemini_client: GeminiModelProtocol | None = None,
    mcp_asgi_app: Any | None = None,
) -> AsyncGenerator[str, None]:
    """Stream real-time SSE events (tool_start, tool_result, message, done, error)."""
    client = gemini_client if gemini_client is not None else GeminiClient()
    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def emit_event(event_type: str, data: dict[str, Any]) -> None:
        await queue.put((event_type, data))

    def format_sse(event_type: str, data: dict[str, Any]) -> str:
        return f"event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"

    async def worker() -> None:
        try:
            response = await _execute_chat_turn(
                db=db,
                user=user,
                bearer_token=bearer_token,
                payload=payload,
                gemini_client=client,
                mcp_asgi_app=mcp_asgi_app,
                event_callback=emit_event,
            )
            await queue.put(
                (
                    "message",
                    {
                        "conversation_id": response.conversation_id,
                        "reply": response.reply,
                        "pending_confirmation": (
                            response.pending_confirmation.model_dump(mode="json")
                            if response.pending_confirmation
                            else None
                        ),
                    },
                )
            )
            await queue.put(("done", {"conversation_id": response.conversation_id}))
        except HTTPException as error:
            await queue.put(
                ("error", {"status_code": error.status_code, "detail": error.detail})
            )
        except Exception:
            await queue.put(
                (
                    "error",
                    {"status_code": 500, "detail": "An unexpected agent error occurred."},
                )
            )
        finally:
            await queue.put(None)

    task = asyncio.create_task(worker())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            ev_type, ev_data = item
            yield format_sse(ev_type, ev_data)
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


def list_user_conversations(db: Database, user: dict) -> ConversationListResponse:
    """List conversations belonging strictly to the authenticated user."""
    user_id = str(user["_id"])
    docs = list(db.conversations.find({"user_id": user_id}).sort("updated_at", -1))
    summaries = [
        ConversationSummary(
            conversation_id=doc["conversation_id"],
            title=doc["title"],
            message_count=len(doc.get("messages", [])),
            has_pending_confirmation=bool(
                _parse_pending_confirmation(doc.get("pending_confirmation"))
            ),
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )
        for doc in docs
    ]
    return ConversationListResponse(count=len(summaries), conversations=summaries)


def get_user_conversation(
    db: Database,
    user: dict,
    conversation_id: str,
) -> ConversationDetailResponse:
    """Return full conversation details if owned by the authenticated user."""
    user_id = str(user["_id"])
    doc = db.conversations.find_one(
        {"conversation_id": conversation_id, "user_id": user_id}
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation '{conversation_id}' not found.",
        )

    pending = _parse_pending_confirmation(doc.get("pending_confirmation"))
    messages = [ConversationMessage(**m) for m in doc.get("messages", [])]
    return ConversationDetailResponse(
        conversation_id=doc["conversation_id"],
        user_id=doc["user_id"],
        title=doc["title"],
        messages=messages,
        pending_confirmation=pending,
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
