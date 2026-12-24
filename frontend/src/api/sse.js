import {
  ApiError,
  getApiBaseUrl,
  getStoredToken,
  parseApiErrorMessage,
  triggerUnauthorized,
} from "./client.js";

/**
 * Supported backend SSE event names for POST /api/agent/chat.
 */
export const SSE_EVENT_TYPES = Object.freeze([
  "tool_start",
  "tool_result",
  "message",
  "done",
  "error",
]);

/**
 * Parse a single SSE frame block into `{ event, data }`.
 */
export function parseSseFrame(rawFrame) {
  const lines = rawFrame.split(/\r?\n/);
  let eventName = "message";
  const dataLines = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    const colonIndex = line.indexOf(":");
    const field = colonIndex === -1 ? line : line.slice(0, colonIndex);
    let value = colonIndex === -1 ? "" : line.slice(colonIndex + 1);
    if (value.startsWith(" ")) {
      value = value.slice(1);
    }

    if (field === "event") {
      eventName = value.trim() || "message";
    } else if (field === "data") {
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  const rawData = dataLines.join("\n");
  let parsedData = rawData;
  try {
    parsedData = JSON.parse(rawData);
  } catch {
    // Preserve raw string if not JSON
  }

  return { event: eventName, data: parsedData };
}

/**
 * Consume a POST- or GET-based SSE stream via fetch + ReadableStream + TextDecoder.
 * Handles CRLF/LF separators, partial frames across chunks, multiple frames per chunk,
 * and AbortController cancellation.
 */
export async function streamSse(
  path,
  { method = "POST", body = undefined, onEvent, signal, token } = {}
) {
  const authToken = token !== undefined ? token : getStoredToken();
  const headers = {
    Accept: "text/event-stream",
  };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }

  let response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (networkError) {
    if (networkError && networkError.name === "AbortError") {
      throw networkError;
    }
    throw new ApiError("Unable to reach the streaming endpoint.", 0);
  }

  if (!response.ok) {
    if (response.status === 401) {
      triggerUnauthorized();
    }
    let parsed = null;
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
    throw new ApiError(
      parseApiErrorMessage(parsed, `Streaming request failed (${response.status}).`),
      response.status,
      parsed
    );
  }

  if (!response.body) {
    throw new ApiError("Streaming response body is unavailable.", 500);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";

      for (const frame of frames) {
        if (!frame.trim()) continue;
        const parsed = parseSseFrame(frame);
        if (parsed && typeof onEvent === "function") {
          onEvent(parsed);
        }
      }
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      const parsed = parseSseFrame(buffer);
      if (parsed && typeof onEvent === "function") {
        onEvent(parsed);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export function streamPostSse(path, body, options = {}) {
  return streamSse(path, { method: "POST", body, ...options });
}
