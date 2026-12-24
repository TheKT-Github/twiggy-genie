import { streamPostSse } from "./sse";

/**
 * Send a chat message to Genie and stream real-time SSE events (`tool_start`,
 * `tool_result`, `message`, `done`, `error`) via POST /api/agent/chat.
 */
export function streamAgentChat(
  { message, conversationId = null },
  { onEvent, signal } = {}
) {
  return streamPostSse(
    "/api/agent/chat",
    {
      message,
      conversation_id: conversationId,
      stream: true,
    },
    { onEvent, signal }
  );
}
