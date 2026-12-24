import { apiRequest } from "./client";

/**
 * Retrieve the authenticated user's cart.
 * GET /api/cart
 */
export function getCart() {
  return apiRequest("/api/cart", { method: "GET" });
}

/**
 * Add a dish to the authenticated user's cart.
 * POST /api/cart/items
 */
export function addCartItem(dishId, quantity = 1) {
  return apiRequest("/api/cart/items", {
    method: "POST",
    body: { dish_id: dishId, quantity },
  });
}

/**
 * Update quantity of an item in the authenticated user's cart.
 * PATCH /api/cart/items/{dish_id}
 */
export function updateCartItem(dishId, quantity) {
  return apiRequest(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: "PATCH",
    body: { quantity },
  });
}

/**
 * Remove a single dish from the authenticated user's cart.
 * DELETE /api/cart/items/{dish_id}
 */
export function removeCartItem(dishId) {
  return apiRequest(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: "DELETE",
  });
}

/**
 * Clear all items from the authenticated user's cart.
 * DELETE /api/cart
 */
export function clearCart() {
  return apiRequest("/api/cart", { method: "DELETE" });
}
