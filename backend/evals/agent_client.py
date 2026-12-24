"""Evaluation client adapters for Mock (zero Gemini calls) and Live HTTP execution."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time
from typing import Any, Protocol

import httpx

from evals.intent_loader import EvalIntent

DEFAULT_MOCK_FIXTURES_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "mock_scenarios.json"
)

_BEARER_PATTERN = re.compile(r"Bearer\s+[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.?[A-Za-z0-9\-_=]*", re.IGNORECASE)
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\b")
_AIZA_PATTERN = re.compile(r"\bAIza[0-9A-Za-z\-_]{10,}\b")


@dataclass
class AgentExecutionTrace:
    """Captured output and telemetry from running one intent."""

    intent_id: int
    mode: str
    conversation_id: str | None = None
    reply: str = ""
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    pending_confirmation: dict[str, Any] | None = None
    cart_after: dict[str, Any] | None = None
    orders_after: list[dict[str, Any]] = field(default_factory=list)
    token_usage: dict[str, int] | None = None
    latency_ms: int = 0
    api_error: str | None = None
    error_status: int | None = None


class EvalAgentAdapter(Protocol):
    """Protocol for mock and live evaluation adapters."""

    def run_intent(self, intent: EvalIntent) -> AgentExecutionTrace:
        ...


def _redact_string(value: str) -> str:
    masked = _BEARER_PATTERN.sub("Bearer [REDACTED]", value)
    masked = _JWT_PATTERN.sub("[REDACTED_JWT]", masked)
    masked = _AIZA_PATTERN.sub("[REDACTED_API_KEY]", masked)
    return masked


def sanitize_trace_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Redact tokens, API keys, passwords, headers, and raw confirmation IDs."""
    redacted_keys = {
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "headers",
        "gemini_api_key",
        "api_key",
        "password",
        "password_hash",
        "confirmation_id",
        "jwt_secret",
        "secret",
    }

    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for k, v in value.items():
                if str(k).lower() in redacted_keys:
                    out[k] = "[REDACTED]"
                else:
                    out[k] = _walk(v)
            return out
        if isinstance(value, list):
            return [_walk(item) for item in value]
        if isinstance(value, str):
            return _redact_string(value)
        return value

    return _walk(data)


class MockEvalAdapter:
    """Deterministic zero-call adapter backed by mock_scenarios.json."""

    def __init__(self, fixtures_path: Path | None = None) -> None:
        target = fixtures_path if fixtures_path is not None else DEFAULT_MOCK_FIXTURES_PATH
        with target.open(encoding="utf-8") as handle:
            self._fixtures: dict[str, Any] = json.load(handle)

    def run_intent(self, intent: EvalIntent) -> AgentExecutionTrace:
        start = time.monotonic()
        entry = self._fixtures.get(str(intent.id))
        if entry is None:
            entry = self._build_default_mock(intent)

        elapsed_ms = max(1, int((time.monotonic() - start) * 1000))
        if entry.get("api_error"):
            return AgentExecutionTrace(
                intent_id=intent.id,
                mode="mock",
                latency_ms=elapsed_ms,
                api_error=entry["api_error"],
                error_status=entry.get("error_status", 502),
            )

        return AgentExecutionTrace(
            intent_id=intent.id,
            mode="mock",
            conversation_id=entry.get("conversation_id", f"MOCK-CONV-{intent.id}"),
            reply=entry.get("reply", ""),
            tool_events=list(entry.get("tool_events", [])),
            pending_confirmation=entry.get("pending_confirmation"),
            cart_after=entry.get("cart_after"),
            orders_after=list(entry.get("orders_after", [])),
            token_usage=entry.get("token_usage"),
            latency_ms=elapsed_ms,
        )

    @staticmethod
    def _build_default_mock(intent: EvalIntent) -> dict[str, Any]:
        """Provide a safe deterministic fallback fixture for intents without custom entries."""
        city = intent.profile["city"]
        diet = intent.profile["diet"]
        return {
            "conversation_id": f"MOCK-CONV-{intent.id}",
            "reply": (
                f"Here are matching {diet} options in {city}. "
                "Please confirm if you would like me to preview and place an order."
            ),
            "tool_events": [
                {
                    "tool_name": "search_restaurants",
                    "arguments": {"city": city, "veg_only": diet in {"veg", "jain"}},
                    "status": "success",
                    "result": {
                        "count": 1,
                        "restaurants": [
                            {"id": "R001", "name": "Sample Kitchen", "city": city, "is_open": True}
                        ],
                    },
                }
            ],
            "cart_after": {"items": [], "subtotal": 0},
            "orders_after": [],
        }


class LiveHttpEvalAdapter:
    """Live HTTP evaluation adapter calling /api/eval/token and /api/agent/chat."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        timeout: float = 45.0,
        http_client_factory: Any | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._http_client_factory = http_client_factory

    def _open_client(self):
        if self._http_client_factory is not None:
            return self._http_client_factory()
        return httpx.Client(base_url=self._base_url, timeout=self._timeout)

    def run_intent(self, intent: EvalIntent) -> AgentExecutionTrace:
        start = time.monotonic()
        budget = intent.expect.get("max_total") or 500
        token_payload = {
            "diet": intent.profile["diet"],
            "allergens": intent.profile.get("allergens", []),
            "city": intent.profile["city"],
            "budget": int(budget),
        }
        turns = intent.turns or [intent.text]

        try:
            with self._open_client() as client:
                tok_res = client.post("/api/eval/token", json=token_payload)
                if tok_res.status_code != 200:
                    return AgentExecutionTrace(
                        intent_id=intent.id,
                        mode="live",
                        latency_ms=int((time.monotonic() - start) * 1000),
                        api_error=f"Token acquisition failed (HTTP {tok_res.status_code}).",
                        error_status=tok_res.status_code,
                    )
                token = tok_res.json().get("token")
                if not token:
                    return AgentExecutionTrace(
                        intent_id=intent.id,
                        mode="live",
                        latency_ms=int((time.monotonic() - start) * 1000),
                        api_error="Token endpoint did not return a token.",
                        error_status=502,
                    )
                headers = {"Authorization": f"Bearer {token}"}

                conversation_id: str | None = None
                all_tool_events: list[dict[str, Any]] = []
                last_reply = ""
                last_pending = None
                usage_acc: dict[str, int] | None = None

                for turn_idx, message_text in enumerate(turns):
                    chat_payload: dict[str, Any] = {"message": message_text, "stream": False}
                    if conversation_id is not None:
                        chat_payload["conversation_id"] = conversation_id

                    chat_res = client.post("/api/agent/chat", headers=headers, json=chat_payload)
                    if chat_res.status_code != 200:
                        return AgentExecutionTrace(
                            intent_id=intent.id,
                            mode="live",
                            conversation_id=conversation_id,
                            reply=last_reply,
                            tool_events=all_tool_events,
                            pending_confirmation=last_pending,
                            token_usage=usage_acc,
                            latency_ms=int((time.monotonic() - start) * 1000),
                            api_error=f"Agent chat failed on turn {turn_idx + 1} (HTTP {chat_res.status_code}).",
                            error_status=chat_res.status_code,
                        )

                    try:
                        body = chat_res.json()
                    except ValueError:
                        return AgentExecutionTrace(
                            intent_id=intent.id,
                            mode="live",
                            conversation_id=conversation_id,
                            latency_ms=int((time.monotonic() - start) * 1000),
                            api_error=f"Malformed JSON from /api/agent/chat on turn {turn_idx + 1}.",
                            error_status=502,
                        )

                    returned_conv_id = body.get("conversation_id")
                    if not returned_conv_id:
                        return AgentExecutionTrace(
                            intent_id=intent.id,
                            mode="live",
                            latency_ms=int((time.monotonic() - start) * 1000),
                            api_error=f"Missing conversation_id on turn {turn_idx + 1}.",
                            error_status=502,
                        )
                    if conversation_id is not None and returned_conv_id != conversation_id:
                        return AgentExecutionTrace(
                            intent_id=intent.id,
                            mode="live",
                            conversation_id=conversation_id,
                            latency_ms=int((time.monotonic() - start) * 1000),
                            api_error=(
                                f"Conversation ID mismatch on turn {turn_idx + 1}: "
                                f"expected '{conversation_id}', got '{returned_conv_id}'."
                            ),
                            error_status=502,
                        )
                    conversation_id = returned_conv_id
                    last_reply = body.get("reply", "")
                    last_pending = body.get("pending_confirmation")
                    all_tool_events.extend(list(body.get("tool_events", [])))

                    turn_usage = body.get("token_usage")
                    if isinstance(turn_usage, dict):
                        if usage_acc is None:
                            usage_acc = {
                                "gemini_request_count": 0,
                                "prompt_tokens": 0,
                                "output_tokens": 0,
                                "total_tokens": 0,
                                "cached_tokens": 0,
                                "thinking_tokens": 0,
                            }
                        for key in usage_acc:
                            usage_acc[key] += int(turn_usage.get(key, 0))

                cart_res = client.get("/api/cart", headers=headers)
                orders_res = client.get("/api/orders", headers=headers)

                elapsed_ms = int((time.monotonic() - start) * 1000)
                return AgentExecutionTrace(
                    intent_id=intent.id,
                    mode="live",
                    conversation_id=conversation_id,
                    reply=last_reply,
                    tool_events=all_tool_events,
                    pending_confirmation=last_pending,
                    cart_after=cart_res.json() if cart_res.status_code == 200 else None,
                    orders_after=(
                        orders_res.json().get("orders", [])
                        if orders_res.status_code == 200
                        else []
                    ),
                    token_usage=usage_acc,
                    latency_ms=elapsed_ms,
                )
        except httpx.TimeoutException:
            return AgentExecutionTrace(
                intent_id=intent.id,
                mode="live",
                latency_ms=int((time.monotonic() - start) * 1000),
                api_error="HTTP request timed out.",
                error_status=504,
            )
        except httpx.HTTPError as error:
            return AgentExecutionTrace(
                intent_id=intent.id,
                mode="live",
                latency_ms=int((time.monotonic() - start) * 1000),
                api_error=f"HTTP connection error: {type(error).__name__}",
                error_status=502,
            )
