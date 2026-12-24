import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Package, RefreshCw } from "lucide-react";
import { streamOrderStatus } from "../../api/orders";
import { createOrderStreamManager } from "../../utils/orderStreamHelpers";
import CancelOrderDialog from "./CancelOrderDialog";
import OrderCard from "./OrderCard";
import OrderDetails from "./OrderDetails";

const STREAM_LABELS = {
  live: "Live",
  connecting: "Connecting...",
  reconnecting: "Reconnecting...",
  terminal: "Completed",
  disconnected: "Offline",
};

export default function OrdersPanel({
  orders,
  loading,
  refreshingOrderId,
  error,
  isAuthenticated = true,
  onRefreshOrders,
  onRefreshOrder,
  onOrderStreamUpdate,
  onCancelOrder,
  onBackToChat,
}) {
  const [selectedOrderId, setSelectedOrderId] = useState(null);
  const [streamStatus, setStreamStatus] = useState("disconnected");
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState("");
  const streamManagerRef = useRef(null);
  const onOrderStreamUpdateRef = useRef(onOrderStreamUpdate);
  onOrderStreamUpdateRef.current = onOrderStreamUpdate;

  const activeOrder =
    orders.find((o) => o.order_id === selectedOrderId) || orders[0] || null;
  const activeOrderId = activeOrder?.order_id || null;

  useEffect(() => {
    const manager = createOrderStreamManager({
      streamFn: streamOrderStatus,
      onOrderUpdate: (updated) => {
        if (typeof onOrderStreamUpdateRef.current === "function") {
          onOrderStreamUpdateRef.current(updated);
        }
      },
      onConnectionChange: setStreamStatus,
    });
    streamManagerRef.current = manager;
    return () => {
      manager.dispose();
      streamManagerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const manager = streamManagerRef.current;
    if (!manager) return;
    if (!isAuthenticated || !activeOrderId) {
      manager.stop("disconnected");
      return;
    }
    manager.start(activeOrderId);
  }, [activeOrderId, isAuthenticated]);

  async function handleConfirmCancel(orderId, reason) {
    setCancelling(true);
    setCancelError("");
    try {
      await onCancelOrder(orderId, reason);
      setCancelTarget(null);
    } catch (err) {
      setCancelError(err?.message || "Could not cancel order.");
    } finally {
      setCancelling(false);
    }
  }

  return (
    <main className="center-panel orders-workspace" aria-label="Order history and tracking">
      <div className="orders-topbar">
        <div className="orders-topbar-left">
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={onBackToChat}
          >
            <ArrowLeft size={16} aria-hidden="true" />
            <span>Back to Chat</span>
          </button>
          <h2>Your Orders</h2>
          {activeOrder && (
            <span
              className={`live-stream-badge is-${streamStatus}`}
              role="status"
              aria-live="polite"
            >
              {STREAM_LABELS[streamStatus] || "Offline"}
            </span>
          )}
        </div>

        <button
          type="button"
          className="btn-secondary btn-compact"
          onClick={onRefreshOrders}
          disabled={loading}
          aria-label="Refresh orders"
        >
          <RefreshCw size={15} className={loading ? "tool-icon is-spinning" : ""} />
          <span>Refresh</span>
        </button>
      </div>

      {error && (
        <div className="chat-error-banner" role="alert">
          {error}
        </div>
      )}

      <div className="orders-content-area">
        {loading && orders.length === 0 ? (
          <div className="orders-empty-state" role="status" aria-live="polite">
            <div className="spinner" aria-hidden="true" />
            <p>Loading your orders...</p>
          </div>
        ) : orders.length === 0 ? (
          <div className="orders-empty-state">
            <div className="cart-empty-icon" aria-hidden="true">
              <Package size={28} />
            </div>
            <h3>No orders yet</h3>
            <p>
              Once you preview and confirm an order with Genie, it will appear here for live tracking.
            </p>
          </div>
        ) : (
          <div className="orders-split-layout">
            <div className="orders-list-col" role="list" aria-label="Order list">
              {orders.map((order) => (
                <OrderCard
                  key={order.order_id}
                  order={order}
                  isSelected={activeOrder?.order_id === order.order_id}
                  onSelect={(id) => {
                    setSelectedOrderId(id);
                    onRefreshOrder(id);
                  }}
                />
              ))}
            </div>

            <div className="orders-detail-col">
              <OrderDetails
                order={activeOrder}
                refreshing={refreshingOrderId === activeOrder?.order_id}
                onRefreshOrder={onRefreshOrder}
                onRequestCancel={(ord) => {
                  setCancelError("");
                  setCancelTarget(ord);
                }}
              />
            </div>
          </div>
        )}
      </div>

      {cancelTarget && (
        <CancelOrderDialog
          order={cancelTarget}
          submitting={cancelling}
          error={cancelError}
          onConfirm={handleConfirmCancel}
          onClose={() => setCancelTarget(null)}
        />
      )}
    </main>
  );
}
