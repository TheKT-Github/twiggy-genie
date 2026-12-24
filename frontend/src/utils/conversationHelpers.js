import { extractSafePreviewDisplay } from "./foodHelpers.js";

/**
 * Normalize GET /api/agent/conversations response safely.
 */
export function normalizeConversationList(payload) {
  if (!payload || !Array.isArray(payload.conversations)) {
    return [];
  }
  return payload.conversations
    .filter((item) => item && typeof item.conversation_id === "string")
    .map((item) => ({
      conversation_id: item.conversation_id,
      title:
        typeof item.title === "string" && item.title.trim()
          ? item.title.trim()
          : "Untitled conversation",
      message_count: Number(item.message_count ?? 0),
      has_pending_confirmation: Boolean(item.has_pending_confirmation),
      updated_at: item.updated_at || item.created_at || null,
    }));
}

/**
 * Normalize GET /api/agent/conversations/{id} into ChatPanel messages and
 * safe pending confirmation display state (never retaining raw confirmation_id).
 */
export function restoreConversationDetail(detail) {
  if (!detail || typeof detail.conversation_id !== "string") {
    return {
      conversationId: null,
      messages: [],
      pendingConfirmation: null,
    };
  }

  const rawMessages = Array.isArray(detail.messages) ? detail.messages : [];
  const messages = rawMessages
    .filter((msg) => msg && (msg.role === "user" || msg.role === "assistant"))
    .map((msg, idx) => ({
      id: `restored-${detail.conversation_id}-${idx}`,
      role: msg.role,
      content: typeof msg.content === "string" ? msg.content : "",
      toolEvents: Array.isArray(msg.tool_events)
        ? msg.tool_events
            .filter((ev) => ev && typeof ev.tool_name === "string")
            .map((ev) => ({
              tool_name: ev.tool_name,
              arguments: ev.arguments && typeof ev.arguments === "object" ? ev.arguments : {},
              status: ev.status || "success",
              result: ev.result ?? null,
              error: ev.error ?? null,
              duration_ms: ev.duration_ms ?? null,
            }))
        : [],
      isStreaming: false,
    }));

  // Only surface pending confirmation banner if backend reports an unexpired pending_confirmation;
  // strip confirmation_id so raw tokens are never stored or rendered in UI state.
  const pendingConfirmation = detail.pending_confirmation
    ? extractSafePreviewDisplay(detail.pending_confirmation)
    : null;

  return {
    conversationId: detail.conversation_id,
    messages,
    pendingConfirmation,
  };
}
