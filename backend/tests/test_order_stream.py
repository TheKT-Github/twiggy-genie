"""Deterministic backend tests for authenticated SSE live order tracking (T01-T15).

Uses `twiggy_genie_test` only and zero Gemini API calls.
"""

import asyncio
import json
import os
import unittest

from fastapi.testclient import TestClient

from app.core.database import ensure_app_indexes, get_client, get_database
from app.main import app
from app.services.order_service import stream_order_status
from app.services.order_simulator import step_due_orders

TEST_DB_NAME = "twiggy_genie_test"


def _assert_safe_test_db(db_name: str) -> None:
    if db_name == "twiggy_genie" or not db_name.endswith("_test"):
        raise RuntimeError(f"SAFETY ABORT: Refusing destructive operation on '{db_name}'.")


def _get_test_db():
    return get_client()[TEST_DB_NAME]


def _parse_sse_chunks(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_text.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        ev_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


class OrderStreamTests(unittest.IsolatedAsyncioTestCase):
    """Covers T01 through T15 for GET /api/orders/{order_id}/stream."""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ["DATABASE_NAME"] = TEST_DB_NAME
        os.environ["ORDER_SIMULATOR_ENABLED"] = "false"
        cls.db = _get_test_db()
        _assert_safe_test_db(cls.db.name)
        app.dependency_overrides[get_database] = _get_test_db
        ensure_app_indexes(cls.db)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        _assert_safe_test_db(cls.db.name)
        for col in ("restaurants", "dishes", "users", "carts", "order_confirmations", "orders"):
            cls.db[col].delete_many({})
        app.dependency_overrides.clear()

    def setUp(self) -> None:
        _assert_safe_test_db(self.db.name)
        for col in ("restaurants", "dishes", "users", "carts", "order_confirmations", "orders"):
            self.db[col].delete_many({})

        self.db.restaurants.insert_one(
            {
                "_id": "STR1",
                "id": "STR1",
                "name": "Stream Spice Kitchen",
                "city": "Bengaluru",
                "cuisine": "South Indian",
                "description": "Fast dosas.",
                "lat": 12.9716,
                "lng": 77.5946,
                "rating": 4.7,
                "open_hours": "09:00-23:00",
                "is_open": True,
                "price_band": 2,
            }
        )
        self.db.dishes.insert_one(
            {
                "_id": "STD1",
                "id": "STD1",
                "restaurant_id": "STR1",
                "name": "Masala Dosa",
                "veg_type": "veg",
                "jain_friendly": True,
                "spice_level": 2,
                "allergens": [],
                "price": 180,
                "prep_minutes": 10,
                "rating": 4.6,
            }
        )

    def _create_user_and_order(self) -> tuple[str, dict, str]:
        tok = self.client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}
        me = self.client.get("/api/users/me", headers=headers).json()
        user_doc = self.db.users.find_one({"email": me["email"]})
        self.client.post("/api/cart/items", json={"dish_id": "STD1", "quantity": 1}, headers=headers)
        prev = self.client.post("/api/orders/preview", json={}, headers=headers).json()
        order = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": prev["confirmation_id"]},
            headers=headers,
        ).json()
        return tok, user_doc, order["order_id"]

    def test_t02_t03_t04_t14_auth_and_ownership_before_stream(self) -> None:
        tok_a, _user_a, order_a_id = self._create_user_and_order()
        tok_b, _user_b, _order_b_id = self._create_user_and_order()
        before_count = self.db.orders.count_documents({})

        # T02: Missing token rejected
        r_no_auth = self.client.get(f"/api/orders/{order_a_id}/stream")
        self.assertEqual(r_no_auth.status_code, 401)

        # T03: Invalid token rejected
        r_bad_auth = self.client.get(
            f"/api/orders/{order_a_id}/stream",
            headers={"Authorization": "Bearer invalid.jwt.token"},
        )
        self.assertEqual(r_bad_auth.status_code, 401)

        # T04: Cross-user order stream rejected
        r_cross = self.client.get(
            f"/api/orders/{order_a_id}/stream",
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        self.assertEqual(r_cross.status_code, 404)

        # T14: Stream checks do not create or modify orders
        self.assertEqual(self.db.orders.count_documents({}), before_count)

    def test_t01_t05_t08_t09_t12_http_stream_terminal_and_cancellation(self) -> None:
        tok, _user, order_id = self._create_user_and_order()

        # Cancel order so stream emits initial status + done and terminates cleanly over TestClient
        cancel_res = self.client.post(
            f"/api/orders/{order_id}/cancel",
            json={"reason": "Testing stream"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        self.assertEqual(cancel_res.status_code, 200)

        # T01, T05, T08, T09, T12
        with self.client.stream(
            "GET",
            f"/api/orders/{order_id}/stream",
            headers={"Authorization": f"Bearer {tok}"},
        ) as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("cache-control"), "no-cache, no-transform")
            self.assertEqual(resp.headers.get("x-accel-buffering"), "no")
            raw = "".join(resp.iter_text())

        self.assertNotIn("confirmation_hash", raw)
        self.assertNotIn(tok, raw)
        events = _parse_sse_chunks(raw)
        self.assertEqual(events[0][0], "status")
        self.assertEqual(events[0][1]["status"], "CANCELLED")
        self.assertEqual(events[1][0], "done")
        self.assertEqual(events[1][1]["status"], "CANCELLED")

    async def test_t06_t07_t10_t11_t13_t15_transitions_dedup_heartbeat_disconnect_isolation(self) -> None:
        _tok_a, user_a, order_a_id = self._create_user_and_order()
        _tok_b, user_b, order_b_id = self._create_user_and_order()

        # T06, T07, T11, T15: Stream collects initial PLACED, heartbeat, ACCEPTED transition via simulator,
        # no duplicate PLACED spam, and no cross-user leakage from user_b's order
        collected: list[tuple[str, dict]] = []

        async def _consume() -> None:
            gen = stream_order_status(
                self.db,
                user_a,
                order_a_id,
                poll_interval_seconds=0.03,
                heartbeat_seconds=0.05,
                max_events=4,
            )
            async for chunk in gen:
                collected.extend(_parse_sse_chunks(chunk))

        consumer = asyncio.create_task(_consume())
        await asyncio.sleep(0.08)
        # Advance simulator for all due orders (including order_a and order_b)
        self.db.orders.update_many(
            {},
            {"$set": {"next_transition_at": self.db.orders.find_one({"order_id": order_a_id})["created_at"]}},
        )
        transitioned = step_due_orders(self.db)
        self.assertEqual(transitioned, 2)  # T15: simulator works normally
        await consumer

        event_names = [ev[0] for ev in collected]
        status_values = [ev[1]["status"] for ev in collected if ev[0] == "status"]
        self.assertEqual(event_names[0], "status")
        self.assertIn("heartbeat", event_names)  # T11: heartbeat emitted
        self.assertEqual(status_values, ["PLACED", "ACCEPTED"])  # T06 + T07: no duplicate PLACED spam
        # T13: all events belong to order_a_id, never order_b_id
        self.assertTrue(all(ev[1]["order_id"] == order_a_id for ev in collected))
        self.assertTrue(all(ev[1]["order_id"] != order_b_id for ev in collected))

        # T10: Client disconnect (task cancellation) cleans up cleanly without raising
        gen_cancel = stream_order_status(
            self.db, user_b, order_b_id, poll_interval_seconds=0.2, heartbeat_seconds=1.0
        )
        first = await anext(gen_cancel)
        self.assertIn("PLACED", first)
        await gen_cancel.aclose()


if __name__ == "__main__":
    unittest.main()
