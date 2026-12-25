import { useCallback, useEffect, useRef, useState } from "react";
import {
  LogOut,
  Menu,
  MessageSquarePlus,
  Package,
  ShoppingBag,
  SlidersHorizontal,
  Utensils,
  X,
} from "lucide-react";
import { streamAgentChat } from "../../api/agent";
import {
  addCartItem,
  clearCart as clearCartApi,
  getCart,
  removeCartItem,
  updateCartItem,
} from "../../api/commerce";
import { getConversationById, getConversations } from "../../api/conversations";
import { cancelOrder, getOrderById, getOrders } from "../../api/orders";
import { applyOrderStreamUpdate } from "../../utils/orderStreamHelpers";
import { useAuth } from "../../context/AuthContext";
import {
  normalizeConversationList,
  restoreConversationDetail,
} from "../../utils/conversationHelpers";
import {
  shouldRefreshCartForTool,
  shouldRefreshOrdersForTool,
} from "../../utils/foodHelpers";
import CartPanel from "../cart/CartPanel";
import ChatPanel from "../chat/ChatPanel";
import ConversationList from "../conversations/ConversationList";
import OrdersPanel from "../orders/OrdersPanel";
import ProfileModal from "../profile/ProfileModal";

function createLocalId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function AppShell() {
  const { user, logout, updateUser } = useAuth();
  const [navOpen, setNavOpen] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [pendingConfirmation, setPendingConfirmation] = useState(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [isLoadingConversation, setIsLoadingConversation] = useState(false);
  const [chatError, setChatError] = useState("");

  const [conversations, setConversations] = useState([]);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [conversationsError, setConversationsError] = useState("");

  const [cart, setCart] = useState(null);
  const [cartLoading, setCartLoading] = useState(false);
  const [cartMutatingId, setCartMutatingId] = useState(null);
  const [cartError, setCartError] = useState("");

  const [activeView, setActiveView] = useState("chat"); // "chat" | "orders"
  const [orders, setOrders] = useState([]);
  const [ordersLoading, setOrdersLoading] = useState(false);
  const [refreshingOrderId, setRefreshingOrderId] = useState(null);
  const [ordersError, setOrdersError] = useState("");

  const abortControllerRef = useRef(null);
  const chatEpochRef = useRef(0);
  const cartEpochRef = useRef(0);
  const ordersEpochRef = useRef(0);
  const convListEpochRef = useRef(0);

  useEffect(() => {
    if (!navOpen && !cartOpen) return undefined;
    function handleDrawerKeyDown(event) {
      if (event.key === "Escape") {
        setNavOpen(false);
        setCartOpen(false);
      }
    }
    window.addEventListener("keydown", handleDrawerKeyDown);
    return () => window.removeEventListener("keydown", handleDrawerKeyDown);
  }, [navOpen, cartOpen]);

  const refreshCart = useCallback(async () => {
    const reqEpoch = ++cartEpochRef.current;
    setCartLoading(true);
    setCartError("");
    try {
      const data = await getCart();
      if (cartEpochRef.current === reqEpoch) {
        setCart(data);
      }
    } catch (err) {
      if (cartEpochRef.current === reqEpoch) {
        setCartError(err?.message || "Could not load cart.");
      }
    } finally {
      if (cartEpochRef.current === reqEpoch) {
        setCartLoading(false);
      }
    }
  }, []);

  const refreshOrders = useCallback(async () => {
    const reqEpoch = ++ordersEpochRef.current;
    setOrdersLoading(true);
    setOrdersError("");
    try {
      const data = await getOrders();
      if (ordersEpochRef.current === reqEpoch) {
        setOrders(Array.isArray(data?.orders) ? data.orders : []);
      }
    } catch (err) {
      if (ordersEpochRef.current === reqEpoch) {
        setOrdersError(err?.message || "Could not load orders.");
      }
    } finally {
      if (ordersEpochRef.current === reqEpoch) {
        setOrdersLoading(false);
      }
    }
  }, []);

  const refreshSingleOrder = useCallback(async (orderId) => {
    if (!orderId) return;
    setRefreshingOrderId(orderId);
    try {
      const updated = await getOrderById(orderId);
      setOrders((prev) =>
        prev.some((o) => o.order_id === orderId)
          ? prev.map((o) => (o.order_id === orderId ? updated : o))
          : [updated, ...prev]
      );
    } catch (err) {
      setOrdersError(err?.message || "Could not refresh order status.");
    } finally {
      setRefreshingOrderId(null);
    }
  }, []);

  const handleOrderStreamUpdate = useCallback((updatedOrder) => {
    setOrders((prev) => applyOrderStreamUpdate(prev, updatedOrder));
  }, []);

  const refreshConversations = useCallback(async () => {
    const reqEpoch = ++convListEpochRef.current;
    setConversationsLoading(true);
    setConversationsError("");
    try {
      const data = await getConversations();
      if (convListEpochRef.current === reqEpoch) {
        setConversations(normalizeConversationList(data));
      }
    } catch (err) {
      if (convListEpochRef.current === reqEpoch) {
        setConversationsError(err?.message || "Could not load conversations.");
      }
    } finally {
      if (convListEpochRef.current === reqEpoch) {
        setConversationsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (user?.id) {
      refreshCart();
      refreshOrders();
      refreshConversations();
    } else {
      setCart(null);
      setOrders([]);
      setConversations([]);
      setProfileOpen(false);
    }
  }, [user?.id, refreshCart, refreshOrders, refreshConversations]);

  const resetChatState = useCallback(() => {
    chatEpochRef.current += 1;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setConversationId(null);
    setMessages([]);
    setPendingConfirmation(null);
    setIsStreaming(false);
    setIsLoadingConversation(false);
    setChatError("");
  }, []);

  // Clear chat state whenever authenticated user changes or logs out
  useEffect(() => {
    resetChatState();
  }, [user?.id, resetChatState]);

  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  function handleStopStreaming() {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsStreaming(false);
  }

  async function handleSendMessage(text) {
    if (isStreaming) return;

    const currentEpoch = chatEpochRef.current;
    const activeConversationId = conversationId;
    const userMsgId = createLocalId("user");
    const assistantMsgId = createLocalId("assistant");

    setChatError("");
    setIsStreaming(true);

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text, toolEvents: [] },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        toolEvents: [],
        isStreaming: true,
      },
    ]);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await streamAgentChat(
        { message: text, conversationId: activeConversationId },
        {
          signal: controller.signal,
          onEvent: ({ event, data }) => {
            if (chatEpochRef.current !== currentEpoch) return;

            if (event === "tool_start") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        toolEvents: [
                          ...m.toolEvents,
                          {
                            tool_name: data.tool_name,
                            arguments: data.arguments || {},
                            status: "running",
                          },
                        ],
                      }
                    : m
                )
              );
            } else if (event === "tool_result") {
              setMessages((prev) =>
                prev.map((m) => {
                  if (m.id !== assistantMsgId) return m;
                  const updatedEvents = [...m.toolEvents];
                  const runningIdx = updatedEvents.findIndex(
                    (ev) => ev.tool_name === data.tool_name && ev.status === "running"
                  );
                  const nextEvent = {
                    tool_name: data.tool_name,
                    arguments: data.arguments || {},
                    status: data.status || "success",
                    result: data.result ?? null,
                    error: data.error ?? null,
                    duration_ms: data.duration_ms ?? null,
                  };
                  if (runningIdx !== -1) {
                    updatedEvents[runningIdx] = nextEvent;
                  } else {
                    updatedEvents.push(nextEvent);
                  }
                  return { ...m, toolEvents: updatedEvents };
                })
              );
              if (shouldRefreshCartForTool(data.tool_name, data.status)) {
                refreshCart();
              }
              if (shouldRefreshOrdersForTool(data.tool_name, data.status)) {
                refreshOrders();
              }
            } else if (event === "message") {
              if (data.conversation_id) {
                setConversationId(data.conversation_id);
              }
              setPendingConfirmation(data.pending_confirmation ?? null);
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? { ...m, content: data.reply || "", isStreaming: false }
                    : m
                )
              );
            } else if (event === "done") {
              if (data?.conversation_id) {
                setConversationId(data.conversation_id);
              }
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId ? { ...m, isStreaming: false } : m
                )
              );
              refreshConversations();
            } else if (event === "error") {
              setChatError(data?.detail || "Genie encountered an error.");
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId ? { ...m, isStreaming: false } : m
                )
              );
            }
          },
        }
      );
    } catch (err) {
      if (chatEpochRef.current !== currentEpoch) return;
      if (err && err.name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  content: m.content || "Request cancelled.",
                  isStreaming: false,
                }
              : m
          )
        );
      } else {
        setChatError(err?.message || "Failed to connect to Genie.");
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId ? { ...m, isStreaming: false } : m
          )
        );
      }
    } finally {
      if (chatEpochRef.current === currentEpoch) {
        abortControllerRef.current = null;
        setIsStreaming(false);
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId ? { ...m, isStreaming: false } : m
          )
        );
      }
    }
  }

  async function handleAddDishFromMenu(dishId, quantity = 1) {
    const reqEpoch = ++cartEpochRef.current;
    const updated = await addCartItem(dishId, quantity);
    if (cartEpochRef.current === reqEpoch) {
      setCart(updated);
      setPendingConfirmation(null);
    }
    return updated;
  }

  async function handleUpdateCartQuantity(dishId, quantity) {
    const reqEpoch = ++cartEpochRef.current;
    setCartMutatingId(dishId);
    setCartError("");
    try {
      const updated = await updateCartItem(dishId, quantity);
      if (cartEpochRef.current === reqEpoch) {
        setCart(updated);
        setPendingConfirmation(null);
      }
    } catch (err) {
      if (cartEpochRef.current === reqEpoch) {
        setCartError(err?.message || "Could not update quantity.");
      }
    } finally {
      if (cartEpochRef.current === reqEpoch) {
        setCartMutatingId(null);
      }
    }
  }

  async function handleRemoveCartItem(dishId) {
    const reqEpoch = ++cartEpochRef.current;
    setCartMutatingId(dishId);
    setCartError("");
    try {
      const updated = await removeCartItem(dishId);
      if (cartEpochRef.current === reqEpoch) {
        setCart(updated);
        setPendingConfirmation(null);
      }
    } catch (err) {
      if (cartEpochRef.current === reqEpoch) {
        setCartError(err?.message || "Could not remove item.");
      }
    } finally {
      if (cartEpochRef.current === reqEpoch) {
        setCartMutatingId(null);
      }
    }
  }

  async function handleClearCart() {
    const reqEpoch = ++cartEpochRef.current;
    setCartMutatingId("__clear__");
    setCartError("");
    try {
      const updated = await clearCartApi();
      if (cartEpochRef.current === reqEpoch) {
        setCart(updated);
        setPendingConfirmation(null);
      }
    } catch (err) {
      if (cartEpochRef.current === reqEpoch) {
        setCartError(err?.message || "Could not clear cart.");
      }
    } finally {
      if (cartEpochRef.current === reqEpoch) {
        setCartMutatingId(null);
      }
    }
  }

  async function handleCancelOrder(orderId, reason) {
    const updated = await cancelOrder(orderId, reason);
    setOrders((prev) =>
      prev.map((o) => (o.order_id === orderId ? updated : o))
    );
    return updated;
  }

  async function handleSelectConversation(targetId) {
    if (!targetId) return;
    const nextEpoch = ++chatEpochRef.current;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsStreaming(false);
    setIsLoadingConversation(true);
    setChatError("");
    setActiveView("chat");
    setNavOpen(false);

    try {
      const detail = await getConversationById(targetId);
      if (chatEpochRef.current !== nextEpoch) return;
      const restored = restoreConversationDetail(detail);
      setConversationId(restored.conversationId);
      setMessages(restored.messages);
      setPendingConfirmation(restored.pendingConfirmation);
    } catch (err) {
      if (chatEpochRef.current === nextEpoch) {
        setChatError(err?.message || "Could not load selected conversation.");
      }
    } finally {
      if (chatEpochRef.current === nextEpoch) {
        setIsLoadingConversation(false);
      }
    }
  }

  function handleLogout() {
    cartEpochRef.current += 1;
    ordersEpochRef.current += 1;
    convListEpochRef.current += 1;
    resetChatState();
    setCart(null);
    setOrders([]);
    setConversations([]);
    setProfileOpen(false);
    setActiveView("chat");
    logout();
  }

  return (
    <div className="app-shell">
      {/* Mobile Header */}
      <header className="mobile-header">
        <button
          type="button"
          className="icon-btn"
          onClick={() => {
            setNavOpen((prev) => !prev);
            setCartOpen(false);
          }}
          aria-label={navOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={navOpen}
        >
          {navOpen ? <X size={20} /> : <Menu size={20} />}
        </button>

        <div className="mobile-brand">
          <Utensils size={18} aria-hidden="true" />
          <span>Twiggy Genie</span>
        </div>

        <button
          type="button"
          className="icon-btn mobile-cart-btn"
          onClick={() => {
            setCartOpen((prev) => !prev);
            setNavOpen(false);
          }}
          aria-label={cartOpen ? "Close cart panel" : "Open cart panel"}
          aria-expanded={cartOpen}
        >
          <ShoppingBag size={20} />
          {cart?.item_count > 0 && (
            <span className="mobile-cart-badge">{cart.item_count}</span>
          )}
        </button>
      </header>

      {(navOpen || cartOpen) && (
        <div
          className="drawer-backdrop"
          onClick={() => {
            setNavOpen(false);
            setCartOpen(false);
          }}
          aria-hidden="true"
        />
      )}

      {/* Left Sidebar */}
      <aside
        className={`sidebar-left ${navOpen ? "is-open" : ""}`}
        aria-label="Primary navigation"
      >
        <div className="sidebar-brand">
          <div className="brand-icon">
            <Utensils size={20} aria-hidden="true" />
          </div>
          <div>
            <span className="brand-title">Twiggy Genie</span>
            <span className="brand-subtitle">AI Food Assistant</span>
          </div>
        </div>

        <div className="sidebar-actions">
          <button
            type="button"
            className="btn-sidebar-primary"
            onClick={() => {
              resetChatState();
              setActiveView("chat");
              setNavOpen(false);
            }}
          >
            <MessageSquarePlus size={18} aria-hidden="true" />
            <span>New Chat</span>
          </button>
        </div>

        <ConversationList
          conversations={conversations}
          activeConversationId={conversationId}
          loading={conversationsLoading}
          error={conversationsError}
          onSelectConversation={handleSelectConversation}
          onRefresh={refreshConversations}
        />

        <nav className="sidebar-nav" aria-label="Workspace sections">
          <button
            type="button"
            className={`sidebar-nav-btn ${activeView === "orders" ? "is-active" : ""}`}
            onClick={() => {
              setActiveView((prev) => (prev === "orders" ? "chat" : "orders"));
              refreshOrders();
              setNavOpen(false);
            }}
          >
            <Package size={18} aria-hidden="true" />
            <span>Orders</span>
            {orders.length > 0 && (
              <span className="badge-count">{orders.length}</span>
            )}
          </button>

          <button
            type="button"
            className="sidebar-nav-btn"
            onClick={() => {
              setProfileOpen(true);
              setNavOpen(false);
            }}
          >
            <SlidersHorizontal size={18} aria-hidden="true" />
            <span>Profile &amp; Preferences</span>
          </button>
        </nav>

        <div className="sidebar-footer">
          <div className="user-summary" aria-label="Signed in user">
            <div className="user-avatar" aria-hidden="true">
              {user?.name?.charAt(0)?.toUpperCase() || "U"}
            </div>
            <div className="user-meta">
              <strong className="user-name">{user?.name}</strong>
              <span className="user-details">
                {user?.city} · {user?.diet}
              </span>
            </div>
          </div>

          <button type="button" className="btn-logout" onClick={handleLogout}>
            <LogOut size={16} aria-hidden="true" />
            <span>Log out</span>
          </button>
        </div>
      </aside>

      {/* Center Panel */}
      {activeView === "orders" ? (
        <OrdersPanel
          orders={orders}
          loading={ordersLoading}
          refreshingOrderId={refreshingOrderId}
          error={ordersError}
          isAuthenticated={Boolean(user?.id)}
          onRefreshOrders={refreshOrders}
          onRefreshOrder={refreshSingleOrder}
          onOrderStreamUpdate={handleOrderStreamUpdate}
          onCancelOrder={handleCancelOrder}
          onBackToChat={() => setActiveView("chat")}
        />
      ) : (
        <ChatPanel
          user={user}
          messages={messages}
          isStreaming={isStreaming}
          isLoadingConversation={isLoadingConversation}
          errorMessage={chatError}
          pendingConfirmation={pendingConfirmation}
          onSendMessage={handleSendMessage}
          onStopStreaming={handleStopStreaming}
          onAddDish={handleAddDishFromMenu}
          onViewOrders={() => {
            setActiveView("orders");
            refreshOrders();
          }}
        />
      )}

      {/* Right Sidebar */}
      <aside
        className={`sidebar-right ${cartOpen ? "is-open" : ""}`}
        aria-label="Shopping cart"
      >
        <CartPanel
          cart={cart}
          loading={cartLoading}
          mutatingId={cartMutatingId}
          error={cartError}
          isStreaming={isStreaming}
          onUpdateQuantity={handleUpdateCartQuantity}
          onRemoveItem={handleRemoveCartItem}
          onClearCart={handleClearCart}
          onRefreshCart={refreshCart}
          onRequestPreview={() => {
            setCartOpen(false);
            setActiveView("chat");
            handleSendMessage("Preview my order.");
          }}
        />
      </aside>

      <ProfileModal
        isOpen={profileOpen}
        user={user}
        onProfileSaved={(updated) => updateUser(updated)}
        onClose={() => setProfileOpen(false)}
      />
    </div>
  );
}
