"""Official Google GenAI SDK wrapper and MCP JSON Schema normalizer."""

from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import (
    get_gemini_api_key,
    get_gemini_model,
    get_gemini_timeout_seconds,
)


@dataclass
class GeminiFunctionCall:
    """Normalized function call requested by Gemini."""

    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class GeminiTurnResponse:
    """Normalized response from a single Gemini model generation call."""

    text: str = ""
    function_calls: list[GeminiFunctionCall] = field(default_factory=list)
    raw_parts: list[Any] = field(default_factory=list)
    usage_metadata: dict[str, int] | None = None


class GeminiProviderError(RuntimeError):
    """Safe, secret-free error raised when Gemini fails or returns malformed data."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class GeminiModelProtocol(Protocol):
    """Protocol implemented by GeminiClient and test mocks."""

    async def generate(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tool_schemas: list[dict[str, Any]],
    ) -> GeminiTurnResponse:
        ...


def normalize_json_schema_for_gemini(
    schema: dict[str, Any],
    defs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize Pydantic v2 / MCP JSON Schema into a Gemini-compatible schema.

    Resolves `$ref` references and flattens `anyOf` nullable unions like
    `[{"type": "string"}, {"type": "null"}]` into `{"type": "string", "nullable": true}`.
    """
    if not isinstance(schema, dict):
        return {"type": "string"}

    root_defs = defs if defs is not None else schema.get("$defs", {})

    if "$ref" in schema:
        ref_name = str(schema["$ref"]).split("/")[-1]
        resolved = root_defs.get(ref_name, {"type": "string"})
        merged = dict(resolved)
        if "description" in schema:
            merged["description"] = schema["description"]
        return normalize_json_schema_for_gemini(merged, root_defs)

    if "anyOf" in schema:
        variants = schema["anyOf"]
        non_null = [v for v in variants if v.get("type") != "null"]
        has_null = len(non_null) < len(variants)
        if non_null:
            base = normalize_json_schema_for_gemini(non_null[0], root_defs)
            if has_null:
                base["nullable"] = True
            if "description" in schema and "description" not in base:
                base["description"] = schema["description"]
            return base
        return {"type": "string", "nullable": True}

    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key in {"$defs", "$schema", "title", "default", "additionalProperties"}:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned["properties"] = {
                prop_name: normalize_json_schema_for_gemini(prop_schema, root_defs)
                for prop_name, prop_schema in value.items()
            }
        elif key == "items" and isinstance(value, dict):
            cleaned["items"] = normalize_json_schema_for_gemini(value, root_defs)
        else:
            cleaned[key] = value

    if "type" not in cleaned and "properties" in cleaned:
        cleaned["type"] = "object"
    return cleaned


def _to_genai_contents(contents: list[dict[str, Any]]) -> list[types.Content]:
    """Convert internal turn history dicts into google.genai.types.Content objects."""
    genai_contents: list[types.Content] = []
    for item in contents:
        role = item["role"]
        if item.get("raw_parts"):
            genai_contents.append(types.Content(role=role, parts=list(item["raw_parts"])))
            continue
        parts: list[types.Part] = []
        for part in item["parts"]:
            if part["type"] == "text":
                parts.append(types.Part.from_text(text=part["text"]))
            elif part["type"] == "function_call":
                parts.append(
                    types.Part.from_function_call(
                        name=part["name"],
                        args=part.get("args", {}),
                    )
                )
            elif part["type"] == "function_response":
                parts.append(
                    types.Part.from_function_response(
                        name=part["name"],
                        response=part["response"],
                    )
                )
        genai_contents.append(types.Content(role=role, parts=parts))
    return genai_contents


def _to_genai_tools(tool_schemas: list[dict[str, Any]]) -> list[types.Tool]:
    """Convert discovered MCP tool schemas into Gemini FunctionDeclarations."""
    declarations: list[types.FunctionDeclaration] = []
    for tool in tool_schemas:
        normalized_params = normalize_json_schema_for_gemini(tool.get("input_schema", {}))
        declarations.append(
            types.FunctionDeclaration(
                name=tool["name"],
                description=tool.get("description", ""),
                parameters_json_schema=normalized_params,
            )
        )
    return [types.Tool(function_declarations=declarations)] if declarations else []


class GeminiClient:
    """Async Gemini client backed by the official google-genai SDK."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds

    def _build_client(self) -> genai.Client:
        api_key = self._api_key or get_gemini_api_key()
        if not api_key or api_key == "your-gemini-api-key":
            raise GeminiProviderError(
                "GEMINI_API_KEY is not configured.",
                status_code=503,
            )
        timeout_ms = int((self._timeout_seconds or get_gemini_timeout_seconds()) * 1000)
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    async def generate(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tool_schemas: list[dict[str, Any]],
    ) -> GeminiTurnResponse:
        """Send conversation contents and MCP tools to Gemini and normalize the output."""
        model_name = self._model or get_gemini_model()
        client = self._build_client()
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=_to_genai_tools(tool_schemas),
            temperature=0.2,
        )

        try:
            response = await client.aio.models.generate_content(
                model=model_name,
                contents=_to_genai_contents(contents),
                config=config,
            )
        except genai_errors.APIError as error:
            status_code = 429 if getattr(error, "code", None) == 429 else 502
            raise GeminiProviderError(
                f"Gemini API request failed (status {getattr(error, 'code', 'unknown')}).",
                status_code=status_code,
            ) from error
        except TimeoutError as error:
            raise GeminiProviderError(
                "Gemini API request timed out. Please try again.",
                status_code=504,
            ) from error
        except Exception as error:
            raise GeminiProviderError(
                "AI service is temporarily unavailable.",
                status_code=502,
            ) from error

        return parse_gemini_response(response)


def parse_gemini_response(response: Any) -> GeminiTurnResponse:
    """Safely extract text and function calls from a Gemini response object."""
    candidates = getattr(response, "candidates", None)
    if not candidates:
        raise GeminiProviderError("Gemini returned an empty or malformed response.", status_code=502)

    first = candidates[0]
    content = getattr(first, "content", None)
    parts = getattr(content, "parts", None) if content is not None else None
    if not parts:
        raise GeminiProviderError("Gemini response contained no content parts.", status_code=502)

    texts: list[str] = []
    function_calls: list[GeminiFunctionCall] = []

    for part in parts:
        text = getattr(part, "text", None)
        if isinstance(text, str) and text.strip():
            texts.append(text)
        fc = getattr(part, "function_call", None)
        if fc is not None:
            fc_name = getattr(fc, "name", None)
            if not isinstance(fc_name, str) or not fc_name.strip():
                raise GeminiProviderError("Gemini returned a malformed function call.", status_code=502)
            raw_args = getattr(fc, "args", None)
            if raw_args is None:
                args_dict: dict[str, Any] = {}
            elif isinstance(raw_args, dict):
                args_dict = dict(raw_args)
            else:
                raise GeminiProviderError("Gemini function call arguments were malformed.", status_code=502)
            function_calls.append(GeminiFunctionCall(name=fc_name, args=args_dict))

    if not texts and not function_calls:
        raise GeminiProviderError("Gemini returned neither text nor tool calls.", status_code=502)

    raw_usage = getattr(response, "usage_metadata", None)
    usage_dict: dict[str, int] | None = None
    if raw_usage is not None:
        prompt_tokens = getattr(raw_usage, "prompt_token_count", None)
        output_tokens = getattr(raw_usage, "candidates_token_count", None)
        total_tokens = getattr(raw_usage, "total_token_count", None)
        cached_tokens = getattr(raw_usage, "cached_content_token_count", None)
        thinking_tokens = getattr(raw_usage, "thoughts_token_count", None)
        if any(
            v is not None
            for v in (prompt_tokens, output_tokens, total_tokens, cached_tokens, thinking_tokens)
        ):
            usage_dict = {
                "prompt_tokens": int(prompt_tokens or 0),
                "output_tokens": int(output_tokens or 0),
                "total_tokens": int(total_tokens or 0),
                "cached_tokens": int(cached_tokens or 0),
                "thinking_tokens": int(thinking_tokens or 0),
            }

    return GeminiTurnResponse(
        text="\n".join(texts).strip(),
        function_calls=function_calls,
        raw_parts=list(parts),
        usage_metadata=usage_dict,
    )
