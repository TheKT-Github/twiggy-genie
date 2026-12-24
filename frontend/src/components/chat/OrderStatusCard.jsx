import { Clock, Package } from "lucide-react";
import { formatOrderTimestamp } from "../../utils/foodHelpers";
import OrderStatusTimeline from "../orders/OrderStatusTimeline";

export default function OrderStatusCard({ result, onViewOrders }) {
  if (!result) return null;

  // track_order can return either a single order ({order_id, ...}) or list ({count, orders: [...]})
  const ordersList = Array.isArray(result.orders)
    ? result.orders
    : result.order_id
      ? [result]
      : [];

  if (ordersList.length === 0) {
    return null;
  }

  return (
    <div className="inline-order-cards" aria-label="Order status">
      {ordersList.slice(0, 3).map((ord) => (
        <div key={ord.order_id} className="inline-order-card">
          <div className="inline-order-top">
            <div className="inline-order-id">
              <Package size={15} aria-hidden="true" />
              <strong>{ord.order_id}</strong>
            </div>
            <span className={`order-status-pill status-${String(ord.status).toLowerCase()}`}>
              {ord.status}
            </span>
          </div>

          <div className="inline-order-meta">
            <span>{ord.restaurant_name}</span>
            <strong>₹{ord.total}</strong>
          </div>

          <OrderStatusTimeline
            status={ord.status}
            statusHistory={ord.status_history}
          />

          {ord.eta_minutes != null && ord.status !== "CANCELLED" && ord.status !== "DELIVERED" && (
            <div className="meta-chip">
              <Clock size={13} aria-hidden="true" />
              <span>~{ord.eta_minutes} min ETA (simulated tracking)</span>
            </div>
          )}
          {ord.status === "DELIVERED" && ord.delivered_at && (
            <div className="meta-chip">
              <Clock size={13} aria-hidden="true" />
              <span>Delivered at {formatOrderTimestamp(ord.delivered_at)}</span>
            </div>
          )}

          {typeof onViewOrders === "function" && (
            <button
              type="button"
              className="btn-link inline-order-link"
              onClick={onViewOrders}
            >
              Open in Orders panel
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
