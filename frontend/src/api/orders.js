import { apiRequest } from "./client";
import { streamSse } from "./sse";

/**
 * List all orders belonging to the authenticated user.
 * GET /api/orders
 */
export function getOrders() {
  return apiRequest("/api/orders", { method: "GET" });
}

/**
 * Retrieve details for a single order owned by the authenticated user.
 * GET /api/orders/{order_id}
 */
export function getOrderById(orderId) {
  return apiRequest(`/api/orders/${encodeURIComponent(orderId)}`, {
    method: "GET",
  });
}

/**
 * Cancel an eligible order owned by the authenticated user.
 * POST /api/orders/{order_id}/cancel
 */
export function cancelOrder(orderId, reason = null) {
  const body = reason && reason.trim() ? { reason: reason.trim() } : {};
  return apiRequest(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: "POST",
    body,
  });
}

/**
 * Stream live status updates for a single order owned by the authenticated user.
 * GET /api/orders/{order_id}/stream
 */
export function streamOrderStatus(orderId, { onEvent, signal, token } = {}) {
  return streamSse(`/api/orders/${encodeURIComponent(orderId)}/stream`, {
    method: "GET",
    onEvent,
    signal,
    token,
  });
}
