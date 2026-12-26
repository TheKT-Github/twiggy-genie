import test from "node:test";
import assert from "node:assert/strict";
import {
  ORDER_TIME_ZONE,
  cleanRestaurantDescription,
  extractSafePreviewDisplay,
  formatOrderDateTime,
  formatOrderTimestamp,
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

test("formatOrderTimestamp preserves seconds so sub-minute transitions stay distinct", () => {
  const t1 = formatOrderTimestamp("2026-12-24T10:15:05Z");
  const t2 = formatOrderTimestamp("2026-12-24T10:15:15Z");
  const t3 = formatOrderTimestamp("2026-12-24T10:15:25Z");
  assert.ok(t1.length > 0);
  assert.notEqual(t1, t2);
  assert.notEqual(t2, t3);
  assert.equal(formatOrderTimestamp(""), "");
  assert.equal(formatOrderTimestamp("invalid-date"), "");

  const placedOnly = getOrderTimelineState("PLACED", [
    { status: "PLACED", at: "2026-12-24T10:15:05Z" },
  ]);
  assert.equal(placedOnly.steps[0].current, true);
  assert.equal(placedOnly.steps[0].at, "2026-12-24T10:15:05Z");
  assert.equal(placedOnly.steps[1].completed, false);
  assert.equal(placedOnly.steps[1].at, null);
  assert.equal(placedOnly.steps[4].at, null);
});

test("order timestamps convert UTC to IST (Asia/Kolkata) consistently with seconds", () => {
  assert.equal(ORDER_TIME_ZONE, "Asia/Kolkata");

  assert.equal(formatOrderTimestamp("2026-12-26T17:16:34Z"), "10:46:34 PM");
  assert.equal(formatOrderTimestamp("2026-12-26T17:16:45Z"), "10:46:45 PM");
  assert.equal(formatOrderTimestamp("2026-12-26T17:16:56Z"), "10:46:56 PM");
  assert.equal(formatOrderTimestamp("2026-12-26T17:17:06Z"), "10:47:06 PM");
  assert.equal(formatOrderTimestamp("2026-12-26T17:17:17Z"), "10:47:17 PM");

  // Midnight rollover into the next IST calendar date.
  assert.equal(formatOrderTimestamp("2026-12-26T18:30:00Z"), "12:00:00 AM");
  const rolloverDateTime = formatOrderDateTime("2026-12-26T18:30:00Z");
  assert.match(rolloverDateTime, /27/);
  assert.match(rolloverDateTime, /Dec/i);
  assert.match(rolloverDateTime, /2026/);
  assert.match(rolloverDateTime, /12:00\s*AM/);

  // Missing and invalid values never throw.
  assert.equal(formatOrderDateTime(""), "");
  assert.equal(formatOrderDateTime(null), "");
  assert.equal(formatOrderDateTime("invalid-date"), "");

  // Timeline labels and step timestamps match across both chat and Orders panel callers.
  const timeline = getOrderTimelineState("DELIVERED", [
    { status: "PLACED", at: "2026-12-26T17:16:34Z" },
    { status: "ACCEPTED", at: "2026-12-26T17:16:45Z" },
    { status: "PREPARING", at: "2026-12-26T17:16:56Z" },
    { status: "OUT_FOR_DELIVERY", at: "2026-12-26T17:17:06Z" },
    { status: "DELIVERED", at: "2026-12-26T17:17:17Z" },
  ]);
  assert.deepEqual(
    timeline.steps.map((step) => step.label),
    ["Order placed", "Accepted", "Preparing", "Out for delivery", "Delivered"]
  );
  assert.deepEqual(
    timeline.steps.map((step) => formatOrderTimestamp(step.at)),
    ["10:46:34 PM", "10:46:45 PM", "10:46:56 PM", "10:47:06 PM", "10:47:17 PM"]
  );
});
