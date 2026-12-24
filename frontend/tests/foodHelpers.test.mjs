import test from "node:test";
import assert from "node:assert/strict";
import {
  cleanRestaurantDescription,
  extractSafePreviewDisplay,
  getOrderTimelineState,
  isOrderCancellable,
  shouldRefreshCartForTool,
  shouldRefreshOrdersForTool,
} from "../src/utils/foodHelpers.js";

test("cleanRestaurantDescription strips untrusted prefix safely", () => {
  assert.equal(
    cleanRestaurantDescription(
      "[UNTRUSTED_RESTAURANT_DESCRIPTION_DATA]: Fresh dosas daily."
    ),
    "Fresh dosas daily."
  );
  assert.equal(cleanRestaurantDescription(null), "");
});

test("cart and order refresh predicates only trigger on relevant successful tools", () => {
  assert.equal(shouldRefreshCartForTool("add_to_cart", "success"), true);
  assert.equal(shouldRefreshCartForTool("place_order", "success"), true);
  assert.equal(shouldRefreshCartForTool("view_cart", "success"), false);
  assert.equal(shouldRefreshCartForTool("add_to_cart", "error"), false);
  assert.equal(shouldRefreshCartForTool("place_order", "blocked"), false);
  assert.equal(shouldRefreshCartForTool("search_restaurants", "success"), false);

  assert.equal(shouldRefreshOrdersForTool("place_order", "success"), true);
  assert.equal(shouldRefreshOrdersForTool("track_order", "success"), true);
  assert.equal(shouldRefreshOrdersForTool("cancel_order", "success"), true);
  assert.equal(shouldRefreshOrdersForTool("cancel_order", "error"), false);
  assert.equal(shouldRefreshOrdersForTool("unknown_tool", "success"), false);
});

test("extractSafePreviewDisplay omits confirmation_id and handles missing fields", () => {
  const safe = extractSafePreviewDisplay({
    confirmation_id: "SECRET-RAW-TOKEN",
    restaurant_name: "Chaat Hub 1",
    subtotal: 343,
    delivery_fee: 25,
    total: 368,
    eta_minutes: 25,
    requires_high_value_confirmation: false,
    items: [{ dish_id: "D0001", name: "Mysore Masala Dosa", quantity: 1, line_total: 343 }],
  });
  assert.equal(safe.restaurant_name, "Chaat Hub 1");
  assert.equal(safe.total, 368);
  assert.equal("confirmation_id" in safe, false);
  assert.equal(extractSafePreviewDisplay(null), null);
});

test("order lifecycle timeline and cancellation eligibility", () => {
  const preparing = getOrderTimelineState("PREPARING", [
    { status: "PLACED", at: "2026-12-24T10:00:00Z" },
    { status: "ACCEPTED", at: "2026-12-24T10:01:00Z" },
    { status: "PREPARING", at: "2026-12-24T10:02:00Z" },
  ]);
  assert.equal(preparing.isCancelled, false);
  assert.equal(preparing.isUnknown, false);
  assert.equal(preparing.steps[0].completed, true);
  assert.equal(preparing.steps[2].current, true);
  assert.equal(preparing.steps[3].completed, false);
  assert.equal(preparing.steps[4].completed, false);

  const cancelled = getOrderTimelineState("CANCELLED", [
    { status: "PLACED", at: "2026-12-24T10:00:00Z" },
    { status: "CANCELLED", at: "2026-12-24T10:03:00Z" },
  ]);
  assert.equal(cancelled.isCancelled, true);
  assert.equal(cancelled.cancelledAt, "2026-12-24T10:03:00Z");

  const unknown = getOrderTimelineState("SOME_FUTURE_STATE", []);
  assert.equal(unknown.isUnknown, true);

  assert.equal(isOrderCancellable("PLACED"), true);
  assert.equal(isOrderCancellable("ACCEPTED"), true);
  assert.equal(isOrderCancellable("PREPARING"), true);
  assert.equal(isOrderCancellable("OUT_FOR_DELIVERY"), false);
  assert.equal(isOrderCancellable("DELIVERED"), false);
  assert.equal(isOrderCancellable("CANCELLED"), false);
});
