import { apiRequest } from "./client";

/**
 * List conversations belonging to the authenticated user.
 * GET /api/agent/conversations
 */
export function getConversations() {
  return apiRequest("/api/agent/conversations", { method: "GET" });
}

/**
 * Retrieve a single conversation and its message history.
 * GET /api/agent/conversations/{conversation_id}
 */
export function getConversationById(conversationId) {
  return apiRequest(
    `/api/agent/conversations/${encodeURIComponent(conversationId)}`,
    { method: "GET" }
  );
}
