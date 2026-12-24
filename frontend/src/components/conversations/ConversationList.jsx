import { MessageSquare, RefreshCw } from "lucide-react";

function formatShortDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString([], {
      month: "short",
      day: "numeric",
    });
  } catch {
    return "";
  }
}

export default function ConversationList({
  conversations,
  activeConversationId,
  loading,
  error,
  onSelectConversation,
  onRefresh,
}) {
  return (
    <div className="sidebar-section">
      <div className="sidebar-heading-row">
        <h2 className="sidebar-heading">Conversation History</h2>
        <button
          type="button"
          className="sidebar-refresh-btn"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Refresh conversation history"
          title="Refresh conversations"
        >
          <RefreshCw size={13} className={loading ? "tool-icon is-spinning" : ""} />
        </button>
      </div>

      {error && (
        <p className="sidebar-error-note" role="alert">
          {error}
        </p>
      )}

      {loading && conversations.length === 0 ? (
        <p className="sidebar-empty-note" role="status">
          Loading conversations...
        </p>
      ) : conversations.length === 0 ? (
        <p className="sidebar-empty-note">
          No saved conversations yet. Start a chat with Genie!
        </p>
      ) : (
        <ul className="conversation-list" aria-label="Saved conversations">
          {conversations.map((conv) => {
            const isActive = conv.conversation_id === activeConversationId;
            return (
              <li key={conv.conversation_id}>
                <button
                  type="button"
                  className={`conversation-item-btn ${isActive ? "is-active" : ""}`}
                  onClick={() => onSelectConversation(conv.conversation_id)}
                  aria-current={isActive ? "page" : undefined}
                >
                  <MessageSquare size={14} className="conv-item-icon" aria-hidden="true" />
                  <div className="conv-item-text">
                    <span className="conv-item-title">{conv.title}</span>
                    <span className="conv-item-meta">
                      {conv.updated_at ? formatShortDate(conv.updated_at) : ""}
                      {conv.message_count > 0 ? ` · ${conv.message_count} msgs` : ""}
                    </span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
