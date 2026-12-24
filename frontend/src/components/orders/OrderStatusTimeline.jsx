import { CheckCircle2, Circle, Clock, XCircle } from "lucide-react";
import { getOrderTimelineState } from "../../utils/foodHelpers";

function formatShortTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

export default function OrderStatusTimeline({ status, statusHistory = [] }) {
  const state = getOrderTimelineState(status, statusHistory);

  if (state.isCancelled) {
    return (
      <div className="order-cancelled-banner" role="status">
        <XCircle size={18} aria-hidden="true" />
        <div>
          <strong>Order Cancelled</strong>
          {state.cancelledAt && (
            <span className="timeline-time">
              {" "}
              at {formatShortTime(state.cancelledAt)}
            </span>
          )}
        </div>
      </div>
    );
  }

  if (state.isUnknown) {
    return (
      <div className="order-unknown-status" role="status">
        Status: <strong>{status || "Unknown"}</strong>
      </div>
    );
  }

  return (
    <ol className="order-timeline" aria-label="Order lifecycle status">
      {state.steps.map((step) => {
        let Icon = Circle;
        let stateClass = "is-pending";
        if (step.completed) {
          Icon = CheckCircle2;
          stateClass = "is-completed";
        } else if (step.current) {
          Icon = Clock;
          stateClass = "is-current";
        }

        return (
          <li key={step.key} className={`timeline-step ${stateClass}`}>
            <Icon size={16} className="timeline-icon" aria-hidden="true" />
            <div className="timeline-text">
              <span className="timeline-label">{step.label}</span>
              {step.at && (
                <span className="timeline-time">{formatShortTime(step.at)}</span>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
