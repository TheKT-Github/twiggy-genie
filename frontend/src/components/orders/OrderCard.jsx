import { ChevronRight } from "lucide-react";

export default function OrderCard({ order, isSelected, onSelect }) {
  return (
    <button
      type="button"
      className={`order-summary-card ${isSelected ? "is-selected" : ""}`}
      onClick={() => onSelect(order.order_id)}
      aria-pressed={isSelected}
    >
      <div className="order-summary-top">
        <strong className="order-summary-id">{order.order_id}</strong>
        <span className={`order-status-pill status-${String(order.status).toLowerCase()}`}>
          {order.status}
        </span>
      </div>

      <div className="order-summary-mid">
        <span>{order.restaurant_name}</span>
        <strong>₹{order.total}</strong>
      </div>

      <div className="order-summary-bottom">
        <span>{order.item_count} item{order.item_count === 1 ? "" : "s"}</span>
        <ChevronRight size={15} aria-hidden="true" />
      </div>
    </button>
  );
}
