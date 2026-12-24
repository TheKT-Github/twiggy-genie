import { Clock, MapPin, RefreshCw, XCircle } from "lucide-react";
import { formatOrderTimestamp, isOrderCancellable } from "../../utils/foodHelpers";
import OrderStatusTimeline from "./OrderStatusTimeline";

function formatDateTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString([], {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return "";
  }
}

export default function OrderDetails({
  order,
  refreshing,
  onRefreshOrder,
  onRequestCancel,
}) {
  if (!order) return null;

  const cancellable = isOrderCancellable(order.status);

  return (
    <div className="order-details-card">
      <div className="order-details-header">
        <div>
          <span className="order-id-label">{order.order_id}</span>
          <h3>{order.restaurant_name}</h3>
          {order.created_at && (
            <span className="order-created-at">
              Placed {formatDateTime(order.created_at)}
            </span>
          )}
        </div>

        <button
          type="button"
          className="icon-btn-subtle"
          onClick={() => onRefreshOrder(order.order_id)}
          disabled={refreshing}
          aria-label={`Refresh status for ${order.order_id}`}
          title="Refresh order status"
        >
          <RefreshCw size={15} className={refreshing ? "tool-icon is-spinning" : ""} />
        </button>
      </div>

      <OrderStatusTimeline
        status={order.status}
        statusHistory={order.status_history}
      />

      {order.cancellation_reason && (
        <p className="order-cancel-reason">
          Cancellation reason: {order.cancellation_reason}
        </p>
      )}

      <div className="order-meta-grid">
        {order.delivery_address && (
          <div className="meta-chip">
            <MapPin size={14} aria-hidden="true" />
            <span>{order.delivery_address}</span>
          </div>
        )}
        {order.eta_minutes != null && order.status !== "CANCELLED" && order.status !== "DELIVERED" && (
          <div className="meta-chip">
            <Clock size={14} aria-hidden="true" />
            <span>~{order.eta_minutes} min estimated delivery (simulated tracking)</span>
          </div>
        )}
        {order.status === "DELIVERED" && order.delivered_at && (
          <div className="meta-chip">
            <Clock size={14} aria-hidden="true" />
            <span>Delivered at {formatOrderTimestamp(order.delivered_at)}</span>
          </div>
        )}
      </div>

      {Array.isArray(order.items) && order.items.length > 0 && (
        <ul className="preview-items-list">
          {order.items.map((item) => (
            <li key={item.dish_id} className="preview-item-row">
              <span>
                {item.quantity}x {item.name}
              </span>
              <span>₹{item.line_total}</span>
            </li>
          ))}
        </ul>
      )}

      <div className="preview-totals">
        <div className="preview-total-row">
          <span>Subtotal</span>
          <span>₹{order.subtotal}</span>
        </div>
        <div className="preview-total-row">
          <span>Delivery fee</span>
          <span>{order.delivery_fee === 0 ? "Free" : `₹${order.delivery_fee}`}</span>
        </div>
        <div className="preview-total-row is-grand-total">
          <strong>Total</strong>
          <strong>₹{order.total}</strong>
        </div>
      </div>

      {cancellable && (
        <div className="order-details-actions">
          <button
            type="button"
            className="btn-danger-outline"
            onClick={() => onRequestCancel(order)}
          >
            <XCircle size={15} aria-hidden="true" />
            <span>Cancel Order</span>
          </button>
        </div>
      )}
    </div>
  );
}
