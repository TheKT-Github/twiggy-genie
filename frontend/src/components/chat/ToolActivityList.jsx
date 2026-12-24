import { AlertTriangle, CheckCircle2, Loader2, ShieldAlert } from "lucide-react";

const TOOL_LABELS = {
  search_restaurants: {
    running: "Searching restaurants...",
    done: "Searched restaurants",
  },
  get_menu: {
    running: "Loading menu...",
    done: "Loaded menu",
  },
  add_to_cart: {
    running: "Adding item to cart...",
    done: "Updated cart",
  },
  view_cart: {
    running: "Checking your cart...",
    done: "Checked cart",
  },
  preview_order: {
    running: "Preparing order preview...",
    done: "Prepared order preview",
  },
  place_order: {
    running: "Placing your order...",
    done: "Placed order",
  },
  track_order: {
    running: "Tracking your order...",
    done: "Tracked order",
  },
  cancel_order: {
    running: "Cancelling order...",
    done: "Cancelled order",
  },
};

function getToolLabel(toolName, status) {
  const entry = TOOL_LABELS[toolName];
  if (!entry) {
    return status === "running" ? `Running ${toolName}...` : toolName;
  }
  return status === "running" ? entry.running : entry.done;
}

export default function ToolActivityList({ events }) {
  if (!Array.isArray(events) || events.length === 0) {
    return null;
  }

  return (
    <div className="tool-activity-list" aria-label="MCP tool activity">
      {events.map((ev, index) => {
        const status = ev.status || "running";
        const label = getToolLabel(ev.tool_name, status);

        let Icon = Loader2;
        let iconClass = "tool-icon is-spinning";
        if (status === "success") {
          Icon = CheckCircle2;
          iconClass = "tool-icon is-success";
        } else if (status === "blocked") {
          Icon = ShieldAlert;
          iconClass = "tool-icon is-blocked";
        } else if (status === "error") {
          Icon = AlertTriangle;
          iconClass = "tool-icon is-error";
        }

        return (
          <div key={`${ev.tool_name}-${index}`} className={`tool-pill status-${status}`}>
            <Icon size={14} className={iconClass} aria-hidden="true" />
            <span className="tool-pill-label">{label}</span>
            {ev.duration_ms != null && status !== "running" && (
              <span className="tool-pill-time">{ev.duration_ms} ms</span>
            )}
            {(status === "error" || status === "blocked") && ev.error && (
              <span className="tool-pill-error">{ev.error}</span>
            )}
          </div>
        );
      })}
    </div>
  );
}
