import { useEffect, useRef, useState } from "react";
import { Send, Sparkles, Square } from "lucide-react";
import MenuCards from "./MenuCards";
import OrderPreviewCard from "./OrderPreviewCard";
import OrderStatusCard from "./OrderStatusCard";
import RestaurantCards from "./RestaurantCards";
import ToolActivityList from "./ToolActivityList";

const STARTER_PROMPTS = [
  "Find vegetarian restaurants in Bengaluru",
  "Show me Jain-friendly options under ₹300",
  "What is in my cart?",
  "Track my latest order",
];

export default function ChatPanel({
  user,
  messages,
  isStreaming,
  errorMessage,
  pendingConfirmation,
  onSendMessage,
  onStopStreaming,
  onAddDish,
  onViewOrders,
}) {
  const [input, setInput] = useState("");
  const endOfMessagesRef = useRef(null);

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isStreaming]);

  function submitCurrentInput() {
    const trimmed = input.trim();
    if (!trimmed || isStreaming) return;
    setInput("");
    onSendMessage(trimmed);
  }

  function handleFormSubmit(event) {
    event.preventDefault();
    submitCurrentInput();
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submitCurrentInput();
    }
  }

  const hasMessages = messages.length > 0;

  return (
    <main className="center-panel" aria-label="Genie chat workspace">
      <div className="conversation-area">
        {!hasMessages ? (
          <div className="welcome-card">
            <div className="welcome-badge">
              <Sparkles size={16} aria-hidden="true" />
              <span>Genie Ready</span>
            </div>
            <h1>Hello, {user?.name || "there"}</h1>
            <p className="welcome-description">
              Twiggy Genie helps you discover restaurants in <strong>{user?.city}</strong>,
              filter menus around your <strong>{user?.diet}</strong> preference
              {user?.allergens?.length ? ` (excluding ${user.allergens.join(", ")})` : ""},
              manage your cart, and safely preview and confirm orders.
            </p>

            <div className="starter-prompts-block">
              <p className="starter-label">Try asking Genie:</p>
              <div className="starter-grid">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-chip is-interactive"
                    onClick={() => onSendMessage(prompt)}
                    disabled={isStreaming}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <div className="messages-stream" role="log" aria-live="polite">
            {messages.map((msg, msgIdx) => {
              const isLastMessage = msgIdx === messages.length - 1;
              return (
                <article
                  key={msg.id}
                  className={`chat-bubble-row ${msg.role === "user" ? "is-user" : "is-assistant"}`}
                >
                  <div className={`chat-bubble ${msg.role === "user" ? "is-user" : "is-assistant"}`}>
                    {msg.role === "assistant" && (
                      <ToolActivityList events={msg.toolEvents} />
                    )}

                    {msg.content ? (
                      <p className="chat-text">{msg.content}</p>
                    ) : (
                      msg.isStreaming && (
                        <div className="thinking-indicator" aria-label="Genie is thinking">
                          <span className="thinking-dot" />
                          <span className="thinking-dot" />
                          <span className="thinking-dot" />
                          <span>Genie is working...</span>
                        </div>
                      )
                    )}

                    {msg.role === "assistant" &&
                      Array.isArray(msg.toolEvents) &&
                      msg.toolEvents.map((ev, evIdx) => {
                        if (ev.status !== "success" || !ev.result) return null;
                        if (ev.tool_name === "search_restaurants") {
                          return (
                            <RestaurantCards
                              key={`rc-${evIdx}`}
                              result={ev.result}
                              disabled={isStreaming}
                              onSelectRestaurant={(rest) =>
                                onSendMessage(`Show me the menu for ${rest.name} (${rest.id}).`)
                              }
                            />
                          );
                        }
                        if (ev.tool_name === "get_menu") {
                          return (
                            <MenuCards
                              key={`mc-${evIdx}`}
                              result={ev.result}
                              onAddDish={onAddDish}
                            />
                          );
                        }
                        if (ev.tool_name === "preview_order") {
                          return (
                            <OrderPreviewCard
                              key={`opc-${evIdx}`}
                              preview={ev.result}
                              userBudget={user?.default_budget}
                              isActivePending={Boolean(pendingConfirmation) && isLastMessage}
                              disabled={isStreaming}
                              onConfirmOrder={() =>
                                onSendMessage("Yes, confirm the order.")
                              }
                              onCancelPreview={() =>
                                onSendMessage("Cancel this order preview, I want to make changes.")
                              }
                            />
                          );
                        }
                        if (
                          ev.tool_name === "place_order" ||
                          ev.tool_name === "track_order" ||
                          ev.tool_name === "cancel_order"
                        ) {
                          return (
                            <OrderStatusCard
                              key={`osc-${evIdx}`}
                              result={ev.result}
                              onViewOrders={onViewOrders}
                            />
                          );
                        }
                        return null;
                      })}
                  </div>
                </article>
              );
            })}
            <div ref={endOfMessagesRef} />
          </div>
        )}
      </div>

      {pendingConfirmation && (
        <div className="confirmation-notice-bar" role="status">
          <span>
            Order preview ready for <strong>{pendingConfirmation.restaurant_name}</strong> (Total: ₹
            {pendingConfirmation.total}). Reply with explicit confirmation (for example:{" "}
            <em>&ldquo;Yes, confirm the order&rdquo;</em>) to place it.
          </span>
        </div>
      )}

      {errorMessage && (
        <div className="chat-error-banner" role="alert">
          {errorMessage}
        </div>
      )}

      <form className="composer-shell" onSubmit={handleFormSubmit} aria-label="Message composer">
        <textarea
          rows={1}
          className="composer-input composer-textarea"
          placeholder="Ask Genie to find restaurants, check menus, or manage your order..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isStreaming}
          aria-label="Message Genie"
        />

        {isStreaming ? (
          <button
            type="button"
            className="btn-secondary composer-send"
            onClick={onStopStreaming}
            aria-label="Stop generating"
          >
            <Square size={16} aria-hidden="true" />
            <span>Stop</span>
          </button>
        ) : (
          <button
            type="submit"
            className="btn-primary composer-send"
            disabled={!input.trim()}
            aria-label="Send message"
          >
            <Send size={18} aria-hidden="true" />
            <span>Send</span>
          </button>
        )}
      </form>
    </main>
  );
}
