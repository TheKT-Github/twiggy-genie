import { AlertTriangle, CheckCircle2, Clock, MapPin, ShieldCheck, XCircle } from "lucide-react";
import { extractSafePreviewDisplay } from "../../utils/foodHelpers";

export default function OrderPreviewCard({
  preview,
  userBudget,
  isActivePending,
  disabled,
  onConfirmOrder,
  onCancelPreview,
}) {
  const safePreview = extractSafePreviewDisplay(preview);
  if (!safePreview) {
    return null;
  }

  const exceedsBudget =
    userBudget != null && safePreview.total > Number(userBudget);
  const highValue = safePreview.requires_high_value_confirmation;

  return (
    <div className="order-preview-card" aria-label="Order preview">
      <div className="order-preview-header">
        <div>
          <span className="preview-eyebrow">Order Preview</span>
          <h4>{preview.restaurant_name}</h4>
        </div>
        {preview.eta_minutes != null && (
          <span className="meta-chip">
            <Clock size={13} aria-hidden="true" />
            <span>~{preview.eta_minutes} min ETA</span>
          </span>
        )}
      </div>

      {preview.delivery_address && (
        <p className="preview-address">
          <MapPin size={13} aria-hidden="true" />
          <span>{preview.delivery_address}</span>
        </p>
      )}

      {Array.isArray(preview.items) && preview.items.length > 0 && (
        <ul className="preview-items-list">
          {preview.items.map((item) => (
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
          <span>₹{preview.subtotal}</span>
        </div>
        <div className="preview-total-row">
          <span>Delivery fee</span>
          <span>{preview.delivery_fee === 0 ? "Free" : `₹${preview.delivery_fee}`}</span>
        </div>
        <div className="preview-total-row is-grand-total">
          <strong>Total</strong>
          <strong>₹{preview.total}</strong>
        </div>
      </div>

      {(exceedsBudget || highValue) && (
        <div className="preview-warnings">
          {exceedsBudget && (
            <div className="preview-warning-item" role="status">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>
                Exceeds your default budget of ₹{userBudget}.
              </span>
            </div>
          )}
          {highValue && (
            <div className="preview-warning-item" role="status">
              <ShieldCheck size={14} aria-hidden="true" />
              <span>
                Total exceeds ₹{preview.high_value_threshold || 2000}: explicit high-value confirmation required.
              </span>
            </div>
          )}
        </div>
      )}

      {isActivePending && (
        <div className="preview-actions">
          <button
            type="button"
            className="btn-primary preview-confirm-btn"
            onClick={() => onConfirmOrder(preview)}
            disabled={disabled}
          >
            <CheckCircle2 size={15} aria-hidden="true" />
            <span>
              {highValue ? `Confirm ₹${preview.total} Order` : "Confirm & Place Order"}
            </span>
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={onCancelPreview}
            disabled={disabled}
          >
            <XCircle size={15} aria-hidden="true" />
            <span>Cancel</span>
          </button>
        </div>
      )}
    </div>
  );
}
