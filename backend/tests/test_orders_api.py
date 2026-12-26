"""Isolated integration tests for Twiggy Genie Commerce API Phase 2 (Orders).

Uses the dedicated `twiggy_genie_test` database and enforces a strict safety
guard so destructive setup/teardown never touches `twiggy_genie`.
"""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.database import ensure_app_indexes, get_client, get_database
from app.main import app
from app.services.order_service import _ensure_utc, _serialize_order, hash_confirmation_id
from app.services.order_simulator import step_due_orders

TEST_DB_NAME = "twiggy_genie_test"

TEST_RESTAURANTS = [
    {
        "_id": "OR001",
        "id": "OR001",
        "name": "Spice Route Kitchen",
        "city": "Bengaluru",
        "cuisine": "South Indian",
        "description": "Fresh South Indian meals.",
        "lat": 12.9716,
        "lng": 77.5946,
        "rating": 4.7,
        "open_hours": "09:00-23:00",
        "is_open": True,
        "price_band": 2,
    },
    {
        "_id": "OR002",
        "id": "OR002",
        "name": "Royal Banquet",
        "city": "Bengaluru",
        "cuisine": "North Indian",
        "description": "Luxury thalis.",
        "lat": 12.9800,
        "lng": 77.6100,
        "rating": 4.5,
        "open_hours": "10:00-23:00",
        "is_open": True,
        "price_band": 4,
    },
]

TEST_DISHES = [
    {
        "_id": "OD0001",
        "id": "OD0001",
        "restaurant_id": "OR001",
        "name": "Veg Thali",
        "veg_type": "veg",
        "jain_friendly": True,
        "spice_level": 2,
        "allergens": [],
        "price": 300,
        "prep_minutes": 15,
        "rating": 4.6,
    },
    {
        "_id": "OD0002",
        "id": "OD0002",
        "restaurant_id": "OR001",
        "name": "Masala Dosa",
        "veg_type": "veg",
        "jain_friendly": False,
        "spice_level": 3,
        "allergens": [],
        "price": 150,
        "prep_minutes": 10,
        "rating": 4.4,
    },
    {
        "_id": "OD0003",
        "id": "OD0003",
        "restaurant_id": "OR002",
        "name": "Grand Feast Platter",
        "veg_type": "veg",
        "jain_friendly": True,
        "spice_level": 2,
        "allergens": [],
        "price": 1200,
        "prep_minutes": 25,
        "rating": 4.8,
    },
]


def assert_safe_test_database(db_name: str) -> None:
    """Refuse any destructive test operation if the target is not a test database."""
    if db_name == "twiggy_genie" or not db_name.endswith("_test"):
        raise RuntimeError(
            f"SAFETY ABORT: Refusing destructive test operation on database '{db_name}'."
        )


def get_test_database():
    """Return the isolated test database."""
    return get_client()[TEST_DB_NAME]


class OrdersPhase2Tests(unittest.TestCase):
    """End-to-end tests for order preview, confirmation, placement, cancel, and lifecycle."""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ["DATABASE_NAME"] = TEST_DB_NAME
        os.environ["ORDER_SIMULATOR_ENABLED"] = "false"
        os.environ["ORDER_SIMULATOR_STEP_SECONDS"] = "0.05"
        cls.db = get_test_database()
        assert_safe_test_database(cls.db.name)

        app.dependency_overrides[get_database] = get_test_database
        ensure_app_indexes(cls.db)

        for collection in ("restaurants", "dishes", "users", "carts", "order_confirmations", "orders"):
            cls.db[collection].delete_many({})
        cls.db.restaurants.insert_many(TEST_RESTAURANTS)
        cls.db.dishes.insert_many(TEST_DISHES)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        assert_safe_test_database(cls.db.name)
        for collection in ("restaurants", "dishes", "users", "carts", "order_confirmations", "orders"):
            cls.db[collection].delete_many({})
        app.dependency_overrides.clear()

    def setUp(self) -> None:
        assert_safe_test_database(self.db.name)
        for collection in ("users", "carts", "order_confirmations", "orders"):
            self.db[collection].delete_many({})
        self.db.restaurants.update_one({"id": "OR001"}, {"$set": {"is_open": True}})
        self.db.restaurants.update_one({"id": "OR002"}, {"$set": {"is_open": True}})

    def _auth_headers(self, email: str = "orderuser@example.com") -> dict[str, str]:
        res = self.client.post(
            "/api/auth/signup",
            json={
                "name": "Order User",
                "email": email,
                "password": "StrongPassword123!",
                "city": "Bengaluru",
                "diet": "veg",
                "allergens": [],
                "delivery_address": "100 Indiranagar, Bengaluru",
                "default_budget": 1000,
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    def _add_to_cart(self, headers: dict[str, str], dish_id: str, quantity: int = 1) -> None:
        res = self.client.post(
            "/api/cart/items",
            json={"dish_id": dish_id, "quantity": quantity},
            headers=headers,
        )
        self.assertEqual(res.status_code, 200, res.text)

    def test_preview_hashes_confirmation_and_estimates_eta(self) -> None:
        headers = self._auth_headers()
        self._add_to_cart(headers, "OD0001", 1)

        preview_res = self.client.post(
            "/api/orders/preview",
            json={"delivery_lat": 12.9916, "delivery_lng": 77.6146},
            headers=headers,
        )
        self.assertEqual(preview_res.status_code, 200, preview_res.text)
        preview = preview_res.json()

        self.assertEqual(preview["status"], "pending")
        self.assertEqual(preview["subtotal"], 300)
        self.assertGreater(preview["delivery_fee"], 0)
        self.assertEqual(preview["total"], preview["subtotal"] + preview["delivery_fee"])
        self.assertTrue(preview["eta_is_estimate"])
        self.assertGreaterEqual(preview["eta_minutes"], 20)
        self.assertFalse(preview["requires_high_value_confirmation"])

        # Raw confirmation_id must NOT be stored in MongoDB; only its SHA-256 hash
        raw_id = preview["confirmation_id"]
        expected_hash = hash_confirmation_id(raw_id)
        stored = self.db.order_confirmations.find_one({"confirmation_hash": expected_hash})
        self.assertIsNotNone(stored)
        self.assertNotIn("confirmation_id", stored)

    def test_missing_invalid_expired_wrong_user_and_reused_confirmation(self) -> None:
        headers_a = self._auth_headers("usera@example.com")
        headers_b = self._auth_headers("userb@example.com")
        self._add_to_cart(headers_a, "OD0001", 2)  # subtotal 600

        # Missing confirmation_id -> 422
        self.assertEqual(
            self.client.post("/api/orders/place", json={}, headers=headers_a).status_code,
            422,
        )

        # Invalid confirmation_id -> 404
        self.assertEqual(
            self.client.post(
                "/api/orders/place",
                json={"confirmation_id": "invalid-token-value"},
                headers=headers_a,
            ).status_code,
            404,
        )

        preview = self.client.post("/api/orders/preview", headers=headers_a).json()
        conf_id = preview["confirmation_id"]

        # Another user cannot use User A's confirmation -> 404
        self.assertEqual(
            self.client.post(
                "/api/orders/place",
                json={"confirmation_id": conf_id},
                headers=headers_b,
            ).status_code,
            404,
        )

        # Expired confirmation -> 410
        conf_hash = hash_confirmation_id(conf_id)
        self.db.order_confirmations.update_one(
            {"confirmation_hash": conf_hash},
            {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
        )
        self.assertEqual(
            self.client.post(
                "/api/orders/place",
                json={"confirmation_id": conf_id},
                headers=headers_a,
            ).status_code,
            410,
        )

        # Restore expiry and place successfully -> 201
        self.db.order_confirmations.update_one(
            {"confirmation_hash": conf_hash},
            {"$set": {"expires_at": datetime.now(timezone.utc) + timedelta(minutes=5)}},
        )
        placed = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id},
            headers=headers_a,
        )
        self.assertEqual(placed.status_code, 201, placed.text)

        # Reused confirmation_id -> 409
        reused = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id},
            headers=headers_a,
        )
        self.assertEqual(reused.status_code, 409)

    def test_cart_modified_after_preview_rejected(self) -> None:
        headers = self._auth_headers("mod@example.com")
        self._add_to_cart(headers, "OD0001", 1)
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]

        # Modify cart after preview
        self._add_to_cart(headers, "OD0002", 1)
        res = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id},
            headers=headers,
        )
        self.assertEqual(res.status_code, 409)

    def test_closed_restaurant_rejected_at_placement(self) -> None:
        headers = self._auth_headers("closed@example.com")
        self._add_to_cart(headers, "OD0001", 2)
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]

        # Close restaurant before placement
        self.db.restaurants.update_one({"id": "OR001"}, {"$set": {"is_open": False}})
        res = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id},
            headers=headers,
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.db.orders.count_documents({}), 0)

    def test_high_value_confirmation_threshold_cannot_be_bypassed(self) -> None:
        headers = self._auth_headers("highval@example.com")
        self._add_to_cart(headers, "OD0003", 2)  # 2 * 1200 = 2400 (> 2000)

        preview = self.client.post("/api/orders/preview", headers=headers).json()
        self.assertTrue(preview["requires_high_value_confirmation"])
        self.assertGreater(preview["total"], 2000)
        conf_id = preview["confirmation_id"]

        # Omitting confirm_high_value fails with 400 and does NOT consume confirmation
        no_confirm = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id},
            headers=headers,
        )
        self.assertEqual(no_confirm.status_code, 400)

        # Passing confirm_high_value=false also fails with 400 and leaves confirmation pending
        false_confirm = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id, "confirm_high_value": False},
            headers=headers,
        )
        self.assertEqual(false_confirm.status_code, 400)

        stored = self.db.order_confirmations.find_one(
            {"confirmation_hash": hash_confirmation_id(conf_id)}
        )
        self.assertEqual(stored["status"], "pending")

        # Explicit confirm_high_value=true succeeds
        ok = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id, "confirm_high_value": True},
            headers=headers,
        )
        self.assertEqual(ok.status_code, 201, ok.text)

    def test_failure_during_order_insert_rolls_back_confirmation(self) -> None:
        headers = self._auth_headers("rollback@example.com")
        self._add_to_cart(headers, "OD0001", 2)
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
        conf_hash = hash_confirmation_id(conf_id)

        # Force _build_order_document / insert failure after confirmation validation
        with patch(
            "app.services.order_service._place_with_transaction",
            return_value=None,
        ), patch.object(
            self.db.orders.__class__,
            "insert_one",
            side_effect=RuntimeError("Simulated DB write failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    "/api/orders/place",
                    json={"confirmation_id": conf_id},
                    headers=headers,
                )

        # No order created, and confirmation was rolled back to pending (not stuck consumed)
        self.assertEqual(self.db.orders.count_documents({}), 0)
        stored = self.db.order_confirmations.find_one({"confirmation_hash": conf_hash})
        self.assertEqual(stored["status"], "pending")

        # User can now retry placement cleanly and succeed
        retry = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_id},
            headers=headers,
        )
        self.assertEqual(retry.status_code, 201, retry.text)
        self.assertEqual(self.db.orders.count_documents({}), 1)

    def test_concurrent_order_placement_prevents_duplicates(self) -> None:
        headers = self._auth_headers("concurrent@example.com")
        self._add_to_cart(headers, "OD0001", 2)
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]

        def attempt_place(_idx: int) -> int:
            res = self.client.post(
                "/api/orders/place",
                json={"confirmation_id": conf_id},
                headers=headers,
            )
            return res.status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            statuses = list(pool.map(attempt_place, range(5)))

        self.assertEqual(statuses.count(201), 1, f"Unexpected statuses: {statuses}")
        self.assertEqual(statuses.count(409), 4, f"Unexpected statuses: {statuses}")
        self.assertEqual(self.db.orders.count_documents({}), 1)

    def test_order_ownership_cancellation_and_lifecycle_simulator(self) -> None:
        headers_a = self._auth_headers("owner_a@example.com")
        headers_b = self._auth_headers("owner_b@example.com")
        self._add_to_cart(headers_a, "OD0001", 2)

        conf_a = self.client.post("/api/orders/preview", headers=headers_a).json()["confirmation_id"]
        order_a = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_a},
            headers=headers_a,
        ).json()
        order_id_a = order_a["order_id"]

        # Ownership checks
        self.assertEqual(self.client.get("/api/orders", headers=headers_a).json()["count"], 1)
        self.assertEqual(self.client.get("/api/orders", headers=headers_b).json()["count"], 0)
        self.assertEqual(
            self.client.get(f"/api/orders/{order_id_a}", headers=headers_b).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/api/orders/{order_id_a}/cancel", headers=headers_b).status_code,
            404,
        )

        # Lifecycle transitions: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
        sim_time = datetime.now(timezone.utc)
        for expected_status in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
            sim_time += timedelta(seconds=10)
            step_due_orders(self.db, now=sim_time)
            current = self.client.get(f"/api/orders/{order_id_a}", headers=headers_a).json()
            self.assertEqual(current["status"], expected_status)

        # Cannot cancel DELIVERED order -> 409
        self.assertEqual(
            self.client.post(f"/api/orders/{order_id_a}/cancel", headers=headers_a).status_code,
            409,
        )

        # Place a second order, cancel it, and verify simulator never transitions it
        self._add_to_cart(headers_a, "OD0002", 2)
        conf_2 = self.client.post("/api/orders/preview", headers=headers_a).json()["confirmation_id"]
        order_2 = self.client.post(
            "/api/orders/place",
            json={"confirmation_id": conf_2},
            headers=headers_a,
        ).json()
        order_id_2 = order_2["order_id"]

        cancel_res = self.client.post(
            f"/api/orders/{order_id_2}/cancel",
            json={"reason": "Changed my mind"},
            headers=headers_a,
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.json()["status"], "CANCELLED")

        # Simulator tick must leave CANCELLED order untouched
        step_due_orders(self.db, now=datetime.now(timezone.utc) + timedelta(seconds=60))
        after_tick = self.client.get(f"/api/orders/{order_id_2}", headers=headers_a).json()
        self.assertEqual(after_tick["status"], "CANCELLED")


class OrderTimestampSerializationTests(unittest.TestCase):
    """Focused unit tests verifying UTC-aware order timestamp serialization."""

    def _sample_order_doc(
        self,
        *,
        created_at: datetime,
        updated_at: datetime,
        history: list[dict],
        cancelled_at: datetime | None = None,
        delivered_at: datetime | None = None,
        order_status: str = "DELIVERED",
    ) -> dict:
        return {
            "order_id": "ORD-TEST123456",
            "user_id": "user-1",
            "restaurant_id": "OR001",
            "restaurant_name": "Spice Route Kitchen",
            "delivery_address": "12 MG Road, Bengaluru",
            "items": [
                {
                    "dish_id": "OD0001",
                    "name": "Veg Thali",
                    "unit_price": 300,
                    "quantity": 1,
                    "line_total": 300,
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "allergens": [],
                }
            ],
            "item_count": 1,
            "subtotal": 300,
            "delivery_fee": 35,
            "total": 335,
            "eta_minutes": 30,
            "eta_is_estimate": True,
            "status": order_status,
            "status_history": history,
            "cancellation_reason": None,
            "created_at": created_at,
            "updated_at": updated_at,
            "cancelled_at": cancelled_at,
            "delivered_at": delivered_at,
        }

    def test_naive_mongodb_utc_timestamp_serializes_with_z(self) -> None:
        naive = datetime(2026, 12, 26, 17, 16, 34)
        doc = self._sample_order_doc(
            created_at=naive,
            updated_at=naive,
            history=[{"status": "PLACED", "at": naive}],
            order_status="PLACED",
        )
        payload = _serialize_order(doc).model_dump(mode="json")
        self.assertEqual(payload["created_at"], "2026-12-26T17:16:34Z")
        self.assertEqual(payload["updated_at"], "2026-12-26T17:16:34Z")
        self.assertEqual(payload["status_history"][0]["at"], "2026-12-26T17:16:34Z")

    def test_aware_utc_timestamp_serializes_with_z(self) -> None:
        aware_utc = datetime(2026, 12, 26, 17, 16, 34, tzinfo=timezone.utc)
        doc = self._sample_order_doc(
            created_at=aware_utc,
            updated_at=aware_utc,
            history=[{"status": "PLACED", "at": aware_utc}],
            order_status="PLACED",
        )
        payload = _serialize_order(doc).model_dump(mode="json")
        self.assertEqual(payload["created_at"], "2026-12-26T17:16:34Z")
        self.assertEqual(payload["status_history"][0]["at"], "2026-12-26T17:16:34Z")

    def test_aware_non_utc_timestamp_converts_to_utc_preserving_instant(self) -> None:
        ist = timezone(timedelta(hours=5, minutes=30))
        aware_ist = datetime(2026, 12, 26, 22, 46, 34, tzinfo=ist)
        normalized = _ensure_utc(aware_ist)
        self.assertEqual(normalized.tzinfo, timezone.utc)
        self.assertEqual(normalized, datetime(2026, 12, 26, 17, 16, 34, tzinfo=timezone.utc))

        doc = self._sample_order_doc(
            created_at=aware_ist,
            updated_at=aware_ist,
            history=[{"status": "PLACED", "at": aware_ist}],
            order_status="PLACED",
        )
        payload = _serialize_order(doc).model_dump(mode="json")
        self.assertEqual(payload["created_at"], "2026-12-26T17:16:34Z")
        self.assertEqual(payload["status_history"][0]["at"], "2026-12-26T17:16:34Z")

    def test_status_history_sequence_and_optional_timestamps_and_no_mutation(self) -> None:
        raw_history = [
            {"status": "PLACED", "at": datetime(2026, 12, 26, 17, 16, 34)},
            {"status": "ACCEPTED", "at": datetime(2026, 12, 26, 17, 16, 45)},
            {"status": "PREPARING", "at": datetime(2026, 12, 26, 17, 16, 56)},
            {"status": "OUT_FOR_DELIVERY", "at": datetime(2026, 12, 26, 17, 17, 6)},
            {"status": "DELIVERED", "at": datetime(2026, 12, 26, 17, 17, 17)},
        ]
        doc = self._sample_order_doc(
            created_at=datetime(2026, 12, 26, 17, 16, 34),
            updated_at=datetime(2026, 12, 26, 17, 17, 17),
            delivered_at=datetime(2026, 12, 26, 17, 17, 17),
            cancelled_at=None,
            history=raw_history,
        )

        payload = _serialize_order(doc).model_dump(mode="json")

        self.assertEqual(
            [e["status"] for e in payload["status_history"]],
            ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"],
        )
        self.assertEqual(
            [e["at"] for e in payload["status_history"]],
            [
                "2026-12-26T17:16:34Z",
                "2026-12-26T17:16:45Z",
                "2026-12-26T17:16:56Z",
                "2026-12-26T17:17:06Z",
                "2026-12-26T17:17:17Z",
            ],
        )
        self.assertEqual(payload["delivered_at"], "2026-12-26T17:17:17Z")
        self.assertIsNone(payload["cancelled_at"])
        self.assertEqual(payload["order_id"], "ORD-TEST123456")
        self.assertEqual(payload["restaurant_name"], "Spice Route Kitchen")
        self.assertEqual(payload["subtotal"], 300)
        self.assertEqual(payload["delivery_fee"], 35)
        self.assertEqual(payload["total"], 335)
        self.assertEqual(payload["eta_minutes"], 30)

        # Verify source doc and nested history dicts were not mutated.
        self.assertIsNone(doc["created_at"].tzinfo)
        self.assertIsNone(doc["delivered_at"].tzinfo)
        for entry in raw_history:
            self.assertIsNone(entry["at"].tzinfo)

    def test_place_and_read_equivalent_instants_and_cancelled_at(self) -> None:
        aware_dt = datetime(2026, 12, 26, 17, 16, 34, tzinfo=timezone.utc)
        naive_dt = datetime(2026, 12, 26, 17, 16, 34)
        placed_payload = _serialize_order(
            self._sample_order_doc(
                created_at=aware_dt,
                updated_at=aware_dt,
                history=[{"status": "PLACED", "at": aware_dt}],
                order_status="PLACED",
            )
        ).model_dump(mode="json")
        read_payload = _serialize_order(
            self._sample_order_doc(
                created_at=naive_dt,
                updated_at=naive_dt,
                history=[{"status": "PLACED", "at": naive_dt}],
                order_status="PLACED",
            )
        ).model_dump(mode="json")
        self.assertEqual(placed_payload["created_at"], read_payload["created_at"])
        self.assertEqual(
            placed_payload["status_history"][0]["at"],
            read_payload["status_history"][0]["at"],
        )

        cancelled_payload = _serialize_order(
            self._sample_order_doc(
                created_at=naive_dt,
                updated_at=datetime(2026, 12, 26, 17, 20, 0),
                cancelled_at=datetime(2026, 12, 26, 17, 20, 0),
                delivered_at=None,
                history=[
                    {"status": "PLACED", "at": naive_dt},
                    {"status": "CANCELLED", "at": datetime(2026, 12, 26, 17, 20, 0)},
                ],
                order_status="CANCELLED",
            )
        ).model_dump(mode="json")
        self.assertEqual(cancelled_payload["cancelled_at"], "2026-12-26T17:20:00Z")
        self.assertEqual(cancelled_payload["status_history"][1]["at"], "2026-12-26T17:20:00Z")
        self.assertIsNone(cancelled_payload["delivered_at"])


if __name__ == "__main__":
    unittest.main()
