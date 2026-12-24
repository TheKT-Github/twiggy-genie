/**
 * Pure adapter and helper functions for food cards, cart sync, and order lifecycle UI.
 */

const UNTRUSTED_PREFIX = "[UNTRUSTED_RESTAURANT_DESCRIPTION_DATA]:";

export const ORDER_LIFECYCLE_STEPS = [
  { key: "PLACED", label: "Order placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "Out for delivery" },
  { key: "DELIVERED", label: "Delivered" },
];

export const CANCELLABLE_ORDER_STATUSES = new Set([
  "PLACED",
  "ACCEPTED",
  "PREPARING",
]);

export function cleanRestaurantDescription(raw) {
  if (typeof raw !== "string") return "";
  return raw.replace(UNTRUSTED_PREFIX, "").trim();
}

export function shouldRefreshCartForTool(toolName, status) {
  if (status !== "success") return false;
  return toolName === "add_to_cart" || toolName === "place_order";
}

export function shouldRefreshOrdersForTool(toolName, status) {
  if (status !== "success") return false;
  return (
    toolName === "place_order" ||
    toolName === "track_order" ||
    toolName === "cancel_order"
  );
}

export function isOrderCancellable(status) {
  return typeof status === "string" && CANCELLABLE_ORDER_STATUSES.has(status);
}

/**
 * Map a backend order status and status_history into timeline step states.
 * Never fabricates timestamps or marks future steps completed.
 */
export function getOrderTimelineState(status, statusHistory = []) {
  const historyMap = new Map();
  if (Array.isArray(statusHistory)) {
    for (const entry of statusHistory) {
      if (entry && entry.status && !historyMap.has(entry.status)) {
        historyMap.set(entry.status, entry.at || null);
      }
    }
  }

  if (status === "CANCELLED") {
    return {
      isCancelled: true,
      isUnknown: false,
      cancelledAt: historyMap.get("CANCELLED") || null,
      steps: ORDER_LIFECYCLE_STEPS.map((step) => ({
        ...step,
        completed: historyMap.has(step.key),
        current: false,
        at: historyMap.get(step.key) || null,
      })),
    };
  }

  const activeIdx = ORDER_LIFECYCLE_STEPS.findIndex((s) => s.key === status);
  if (activeIdx === -1) {
    return {
      isCancelled: false,
      isUnknown: true,
      cancelledAt: null,
      steps: ORDER_LIFECYCLE_STEPS.map((step) => ({
        ...step,
        completed: false,
        current: false,
        at: historyMap.get(step.key) || null,
      })),
    };
  }

  return {
    isCancelled: false,
    isUnknown: false,
    cancelledAt: null,
    steps: ORDER_LIFECYCLE_STEPS.map((step, idx) => ({
      ...step,
      completed: idx < activeIdx || (idx === activeIdx && status === "DELIVERED"),
      current: idx === activeIdx && status !== "DELIVERED",
      at: historyMap.get(step.key) || null,
    })),
  };
}

/**
 * Extract safe display fields for OrderPreviewCard (never includes confirmation_id).
 */
export function extractSafePreviewDisplay(preview) {
  if (!preview || !preview.restaurant_name) return null;
  return {
    restaurant_name: preview.restaurant_name,
    delivery_address: preview.delivery_address || "",
    items: Array.isArray(preview.items) ? preview.items : [],
    subtotal: Number(preview.subtotal ?? 0),
    delivery_fee: Number(preview.delivery_fee ?? 0),
    total: Number(preview.total ?? 0),
    eta_minutes: preview.eta_minutes ?? null,
    requires_high_value_confirmation: Boolean(preview.requires_high_value_confirmation),
    high_value_threshold: Number(preview.high_value_threshold ?? 2000),
  };
}
