import { useEffect, useState } from "react";
import { AlertTriangle, X } from "lucide-react";

export default function CancelOrderDialog({
  order,
  submitting,
  error,
  onConfirm,
  onClose,
}) {
  const [reason, setReason] = useState("");

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === "Escape" && !submitting) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [submitting, onClose]);

  if (!order) return null;

  function handleSubmit(event) {
    event.preventDefault();
    onConfirm(order.order_id, reason);
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cancel-dialog-title"
    >
      <div className="modal-card">
        <div className="modal-header">
          <div className="modal-title-wrap">
            <AlertTriangle size={18} className="modal-warn-icon" aria-hidden="true" />
            <h3 id="cancel-dialog-title">Cancel Order {order.order_id}?</h3>
          </div>
          <button
            type="button"
            className="icon-btn-subtle"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close cancellation dialog"
          >
            <X size={16} />
          </button>
        </div>

        <p className="modal-body-text">
          You are about to cancel your order from <strong>{order.restaurant_name}</strong> (Total: ₹
          {order.total}). This action cannot be undone.
        </p>

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="modal-form">
          <div className="form-field">
            <label htmlFor="cancel-reason-input">Reason (optional)</label>
            <input
              id="cancel-reason-input"
              type="text"
              maxLength={300}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Changed my mind"
              disabled={submitting}
            />
          </div>

          <div className="modal-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={onClose}
              disabled={submitting}
            >
              Keep Order
            </button>
            <button
              type="submit"
              className="btn-danger"
              disabled={submitting}
            >
              {submitting ? "Cancelling..." : "Confirm Cancellation"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
