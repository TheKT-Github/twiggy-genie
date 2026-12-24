import test from "node:test";
import assert from "node:assert/strict";
import {
  applyOrderStreamUpdate,
  createOrderStreamManager,
} from "../src/utils/orderStreamHelpers.js";

test("F01-F04, F08-F10: stream lifecycle, switching, stale ignore, dedup, cancellation, and terminal state", async () => {
  const updates = [];
  const statuses = [];
  const signals = [];
  let calls = 0;

  const manager = createOrderStreamManager({
    onOrderUpdate: (order) => updates.push(order),
    onConnectionChange: (s) => statuses.push(s),
    reconnectDelayMs: 10,
    maxReconnects: 1,
    streamFn: (orderId, { onEvent, signal }) => {
      calls += 1;
      signals.push({ orderId, signal });
      return new Promise((resolve) => {
        if (orderId === "ORD-1") {
          onEvent({ event: "status", data: { order_id: "ORD-1", status: "PLACED" } });
          onEvent({ event: "status", data: { order_id: "ORD-1", status: "ACCEPTED" } });
          // F04: Stale event from another order ID must be ignored
          onEvent({ event: "status", data: { order_id: "ORD-OTHER", status: "DELIVERED" } });
        } else if (orderId === "ORD-2") {
          onEvent({ event: "status", data: { order_id: "ORD-2", status: "CANCELLED" } });
          onEvent({ event: "done", data: { order_id: "ORD-2", status: "CANCELLED" } });
          resolve();
        }
        signal.addEventListener("abort", () => resolve(), { once: true });
      });
    },
  });

  // F01 & F02: Start stream and receive initial + transition updates
  manager.start("ORD-1");
  assert.equal(calls, 1);
  assert.deepEqual(
    updates.map((u) => `${u.order_id}:${u.status}`),
    ["ORD-1:PLACED", "ORD-1:ACCEPTED"]
  );

  // F10: Calling start with same orderId does not create duplicate stream
  manager.start("ORD-1");
  assert.equal(calls, 1);

  // F03: Switching orders aborts previous stream and opens new one
  manager.start("ORD-2");
  assert.equal(signals[0].signal.aborted, true);
  assert.equal(calls, 2);

  await new Promise((r) => setTimeout(r, 20));
  // F08 & F09: Cancellation & terminal state settles to "terminal"
  assert.equal(updates.at(-1).order_id, "ORD-2");
  assert.equal(updates.at(-1).status, "CANCELLED");
  assert.equal(statuses.at(-1), "terminal");
  manager.dispose();
});

test("F05-F07: logout, unmount, and reconnection state handling", async () => {
  const statuses = [];
  const signals = [];
  let attemptCount = 0;

  const manager = createOrderStreamManager({
    onOrderUpdate: () => {},
    onConnectionChange: (s) => statuses.push(s),
    reconnectDelayMs: 15,
    maxReconnects: 2,
    streamFn: (_orderId, { onEvent, signal }) => {
      attemptCount += 1;
      signals.push(signal);
      if (attemptCount === 1) {
        onEvent({ event: "status", data: { order_id: "ORD-9", status: "PREPARING" } });
        return Promise.reject(new Error("Temporary network drop"));
      }
      return new Promise((resolve) => {
        onEvent({ event: "status", data: { order_id: "ORD-9", status: "OUT_FOR_DELIVERY" } });
        signal.addEventListener("abort", () => resolve(), { once: true });
      });
    },
  });

  manager.start("ORD-9");
  await new Promise((r) => setTimeout(r, 40));

  // F07: Reconnecting state was entered and retried
  assert.ok(statuses.includes("reconnecting"));
  assert.equal(attemptCount, 2);

  // F05: Logout stops and aborts active stream
  manager.stop("disconnected");
  assert.equal(signals[1].aborted, true);
  assert.equal(statuses.at(-1), "disconnected");

  // F06: Unmount/dispose cleans up
  manager.dispose();
  assert.equal(manager.getActiveOrderId(), null);
});

test("applyOrderStreamUpdate updates existing order without duplicating", () => {
  const initial = [
    { order_id: "ORD-1", status: "PLACED" },
    { order_id: "ORD-2", status: "ACCEPTED" },
  ];
  const updated = applyOrderStreamUpdate(initial, { order_id: "ORD-1", status: "PREPARING" });
  assert.equal(updated.length, 2);
  assert.equal(updated[0].status, "PREPARING");
  assert.equal(updated[1].status, "ACCEPTED");
});
