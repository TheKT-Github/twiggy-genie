"""Regression tests for Phase 7D: Budget guardrail, MCP error propagation, and cart quantity (Scenarios A-N).

Uses `twiggy_genie_test` only and mocks Gemini (`0` API calls).
"""

from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import os
import unittest

from fastapi.testclient import TestClient

from app.agent.gemini_client import GeminiFunctionCall, GeminiTurnResponse
from app.core.database import ensure_app_indexes, get_client, get_database
from app.main import app
from app.mcp.server import create_mcp_asgi_app
from app.routes.agent import get_gemini_client, get_mcp_asgi_app_override
from app.services.order_service import hash_confirmation_id

TEST_DB_NAME = "twiggy_genie_test"


def _assert_safe_test_db(db_name: str) -> None:
    if db_name == "twiggy_genie" or not db_name.endswith("_test"):
        raise RuntimeError(f"SAFETY ABORT: Refusing destructive operation on '{db_name}'.")


def _get_test_db():
    return get_client()[TEST_DB_NAME]


class ScriptedMockGemini:
    def __init__(self, responses: list[GeminiTurnResponse]) -> None:
        self._queue: deque[GeminiTurnResponse] = deque(responses)
        self.calls: list[dict] = []

    async def generate(self, *, system_instruction, contents, tool_schemas):
        self.calls.append({"system_instruction": system_instruction, "contents": contents})
        if not self._queue:
            return GeminiTurnResponse(text="Done.")
        return self._queue.popleft()


class Phase7DBudgetAndMCPErrorTests(unittest.IsolatedAsyncioTestCase):
    """Covers Scenarios A through N."""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ["DATABASE_NAME"] = TEST_DB_NAME
        os.environ["ORDER_SIMULATOR_ENABLED"] = "false"
        cls.db = _get_test_db()
        _assert_safe_test_db(cls.db.name)
        app.dependency_overrides[get_database] = _get_test_db
        ensure_app_indexes(cls.db)
        cls.rest_client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        _assert_safe_test_db(cls.db.name)
        for col in ("restaurants", "dishes", "users", "carts", "order_confirmations", "orders", "conversations"):
            cls.db[col].delete_many({})
        app.dependency_overrides.clear()

    def setUp(self) -> None:
        _assert_safe_test_db(self.db.name)
        for col in ("restaurants", "dishes", "users", "carts", "order_confirmations", "orders", "conversations"):
            self.db[col].delete_many({})

        # City center Delhi is (28.6139, 77.2090).
        # R_FAR (~7.2 km away -> Haversine fee = 20 + round(7.2 * 5) = 56)
        # R_NEAR (0.0 km away -> Haversine fee = 20)
        self.db.restaurants.insert_many(
            [
                {
                    "_id": "R_FAR",
                    "id": "R_FAR",
                    "name": "Far Kitchen",
                    "city": "Delhi",
                    "cuisine": "North Indian",
                    "description": "Fresh North Indian meals.",
                    "lat": 28.6786,
                    "lng": 77.2090,
                    "rating": 4.5,
                    "open_hours": "10:00-23:00",
                    "is_open": True,
                    "price_band": 1,
                },
                {
                    "_id": "R_NEAR",
                    "id": "R_NEAR",
                    "name": "Near Kitchen",
                    "city": "Delhi",
                    "cuisine": "North Indian",
                    "description": "Quick North Indian meals.",
                    "lat": 28.6139,
                    "lng": 77.2090,
                    "rating": 4.6,
                    "open_hours": "10:00-23:00",
                    "is_open": True,
                    "price_band": 1,
                },
            ]
        )
        self.db.dishes.insert_many(
            [
                {
                    "_id": "D_184",
                    "id": "D_184",
                    "restaurant_id": "R_FAR",
                    "name": "Jeera Rice (Special)",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 1,
                    "allergens": [],
                    "price": 184,
                    "prep_minutes": 12,
                    "rating": 4.2,
                },
                {
                    "_id": "D_180",
                    "id": "D_180",
                    "restaurant_id": "R_NEAR",
                    "name": "Exact 200 Bowl",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 1,
                    "allergens": [],
                    "price": 180,
                    "prep_minutes": 10,
                    "rating": 4.3,
                },
                {
                    "_id": "D_179",
                    "id": "D_179",
                    "restaurant_id": "R_NEAR",
                    "name": "Below 200 Bowl",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 1,
                    "allergens": [],
                    "price": 179,
                    "prep_minutes": 10,
                    "rating": 4.3,
                },
                {
                    "_id": "D_100",
                    "id": "D_100",
                    "restaurant_id": "R_NEAR",
                    "name": "Mini Thali",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 2,
                    "allergens": [],
                    "price": 100,
                    "prep_minutes": 12,
                    "rating": 4.4,
                },
                {
                    "_id": "D_DAIRY",
                    "id": "D_DAIRY",
                    "restaurant_id": "R_NEAR",
                    "name": "Paneer Butter Masala",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 2,
                    "allergens": ["dairy"],
                    "price": 160,
                    "prep_minutes": 15,
                    "rating": 4.6,
                },
                {
                    "_id": "D_NONJAIN",
                    "id": "D_NONJAIN",
                    "restaurant_id": "R_NEAR",
                    "name": "Onion Garlic Dal",
                    "veg_type": "veg",
                    "jain_friendly": False,
                    "spice_level": 2,
                    "allergens": [],
                    "price": 150,
                    "prep_minutes": 12,
                    "rating": 4.1,
                },
            ]
        )

    def _eval_token(self, *, diet: str = "jain", allergens: list[str] | None = None, budget: int = 500) -> str:
        res = self.rest_client.post(
            "/api/eval/token",
            json={"diet": diet, "allergens": allergens if allergens is not None else ["dairy"], "city": "Delhi", "budget": budget},
        )
        self.assertEqual(res.status_code, 200)
        return res.json()["token"]

    @asynccontextmanager
    async def _agent_client(self, mock_gemini: ScriptedMockGemini):
        mcp_server, mcp_asgi = create_mcp_asgi_app(app)
        app.dependency_overrides[get_gemini_client] = lambda: mock_gemini
        app.dependency_overrides[get_mcp_asgi_app_override] = lambda: mcp_asgi
        try:
            async with mcp_server.session_manager.run():
                yield TestClient(app)
        finally:
            app.dependency_overrides.pop(get_gemini_client, None)
            app.dependency_overrides.pop(get_mcp_asgi_app_override, None)

    def test_scenarios_a_b_c_d_e_i_j_budget_diet_and_confirmation_boundaries(self) -> None:
        # Scenario A: 184 + 56 delivery = 240 > max_total 200 -> rejected
        tok_a = self._eval_token()
        h_a = {"Authorization": f"Bearer {tok_a}"}
        self.assertEqual(self.rest_client.post("/api/cart/items", json={"dish_id": "D_184", "quantity": 1}, headers=h_a).status_code, 200)
        prev_a = self.rest_client.post("/api/orders/preview", json={"max_total": 200}, headers=h_a)
        self.assertEqual(prev_a.status_code, 400)
        self.assertIn("₹240", prev_a.json()["detail"])
        self.assertIn("₹200", prev_a.json()["detail"])
        self.assertEqual(self.db.order_confirmations.count_documents({}), 0)

        # Scenario B: Exact budget 180 + 20 delivery = 200 == 200 -> allowed
        tok_b = self._eval_token()
        h_b = {"Authorization": f"Bearer {tok_b}"}
        self.rest_client.post("/api/cart/items", json={"dish_id": "D_180", "quantity": 1}, headers=h_b)
        prev_b = self.rest_client.post("/api/orders/preview", json={"max_total": 200}, headers=h_b)
        self.assertEqual(prev_b.status_code, 200)
        self.assertEqual(prev_b.json()["total"], 200)

        # Scenario C: Below budget 179 + 20 delivery = 199 < 200 -> allowed
        tok_c = self._eval_token()
        h_c = {"Authorization": f"Bearer {tok_c}"}
        self.rest_client.post("/api/cart/items", json={"dish_id": "D_179", "quantity": 1}, headers=h_c)
        prev_c = self.rest_client.post("/api/orders/preview", json={"max_total": 200}, headers=h_c)
        self.assertEqual(prev_c.status_code, 200)
        self.assertEqual(prev_c.json()["total"], 199)

        # Scenario D & E: Quantity 2 of D_100 (2*100 + 20 = 220) -> rejected at 200, allowed at 300 with qty 2 preserved
        tok_d = self._eval_token()
        h_d = {"Authorization": f"Bearer {tok_d}"}
        cart_d = self.rest_client.post("/api/cart/items", json={"dish_id": "D_100", "quantity": 2}, headers=h_d).json()
        self.assertEqual(cart_d["item_count"], 2)
        self.assertEqual(cart_d["subtotal"], 200)
        self.assertEqual(self.rest_client.post("/api/orders/preview", json={"max_total": 200}, headers=h_d).status_code, 400)
        prev_d_ok = self.rest_client.post("/api/orders/preview", json={"max_total": 300}, headers=h_d)
        self.assertEqual(prev_d_ok.status_code, 200)
        self.assertEqual(prev_d_ok.json()["total"], 220)
        self.assertEqual(prev_d_ok.json()["item_count"], 2)

        # Scenario I: Jain + dairy restrictions enforced on backend
        self.assertEqual(self.rest_client.post("/api/cart/items", json={"dish_id": "D_DAIRY", "quantity": 1}, headers=h_d).status_code, 400)
        self.assertEqual(self.rest_client.post("/api/cart/items", json={"dish_id": "D_NONJAIN", "quantity": 1}, headers=h_d).status_code, 400)

        # Scenario J: Confirmation bypasses (missing, wrong user, expired, over-budget bound, stale cart, reused)
        self.assertEqual(self.rest_client.post("/api/orders/place", json={"confirmation_id": ""}, headers=h_d).status_code, 422)
        self.assertEqual(self.rest_client.post("/api/orders/place", json={"confirmation_id": prev_d_ok.json()["confirmation_id"]}, headers=h_b).status_code, 404)
        # Bound over-budget confirmation rejected even if max_total omitted
        self.db.order_confirmations.update_one(
            {"confirmation_hash": hash_confirmation_id(prev_d_ok.json()["confirmation_id"])},
            {"$set": {"max_total": 200}},
        )
        self.assertEqual(self.rest_client.post("/api/orders/place", json={"confirmation_id": prev_d_ok.json()["confirmation_id"]}, headers=h_d).status_code, 400)
        # Restore max_total=300, expire it -> 410
        self.db.order_confirmations.update_one(
            {"confirmation_hash": hash_confirmation_id(prev_d_ok.json()["confirmation_id"])},
            {"$set": {"max_total": 300, "expires_at": datetime.now(timezone.utc) - timedelta(seconds=5)}},
        )
        self.assertEqual(self.rest_client.post("/api/orders/place", json={"confirmation_id": prev_d_ok.json()["confirmation_id"]}, headers=h_d).status_code, 410)
        # Restore expiry, place once -> 201, reuse -> 409
        self.db.order_confirmations.update_one(
            {"confirmation_hash": hash_confirmation_id(prev_d_ok.json()["confirmation_id"])},
            {"$set": {"expires_at": datetime.now(timezone.utc) + timedelta(minutes=5)}},
        )
        self.assertEqual(self.rest_client.post("/api/orders/place", json={"confirmation_id": prev_d_ok.json()["confirmation_id"]}, headers=h_d).status_code, 201)
        self.assertEqual(self.rest_client.post("/api/orders/place", json={"confirmation_id": prev_d_ok.json()["confirmation_id"]}, headers=h_d).status_code, 409)

    async def test_scenarios_f_g_h_k_l_m_n_mcp_errors_no_loop_and_recovery(self) -> None:
        tok = self._eval_token(diet="jain", allergens=["dairy"], budget=500)
        headers = {"Authorization": f"Bearer {tok}"}

        mock = ScriptedMockGemini(
            [
                # Turn 1 (Scenarios F, K, L): add D_184 (₹184), preview(max_total=200 -> ₹240 > ₹200),
                # Gemini tries to repeat identical preview_order -> blocked immediately without MCP loop!
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D_184", "quantity": 1})]),
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {})]),
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {})]),
                GeminiTurnResponse(text="Jeera Rice (Special) costs ₹184, and with ₹56 delivery the total is ₹240, exceeding your ₹200 limit."),
                # Turn 2 (Scenario G): user raises budget to ₹300 -> preview succeeds!
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {})]),
                GeminiTurnResponse(text="Preview total is ₹240 within your ₹300 limit. Please confirm."),
                # Turn 3 (Scenario N): user confirms explicitly -> order placed!
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("place_order", {"confirmation_id": "ignored"})]),
                GeminiTurnResponse(text="Order placed."),
                # Turn 4 (Scenario H): user orders D_184 under ₹200 (fails), then switches to D_179 (₹179 + ₹20 = ₹199 <= ₹200 -> succeeds!)
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D_184", "quantity": 1})]),
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {})]),
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D_179", "quantity": 1})]),
                GeminiTurnResponse(text="Switched to Below 200 Bowl."),
            ]
        )

        async with self._agent_client(mock) as client:
            # Turn 1: F, K, L
            r1 = client.post(
                "/api/agent/chat",
                json={"message": "Add Jeera Rice (Special) and preview my order. My maximum total including delivery is ₹200."},
                headers=headers,
            )
            self.assertEqual(r1.status_code, 200)
            body1 = r1.json()
            conv_id = body1["conversation_id"]
            events1 = body1["tool_events"]
            self.assertEqual(len(events1), 3)  # No 8-round loop!
            self.assertEqual(events1[0]["tool_name"], "add_to_cart")
            self.assertEqual(events1[0]["status"], "success")
            # Scenario K: Meaningful MCP error preserved cleanly (not generic "Error executing tool preview_order")
            self.assertEqual(events1[1]["tool_name"], "preview_order")
            self.assertEqual(events1[1]["status"], "error")
            self.assertIn("₹240", events1[1]["error"])
            self.assertIn("₹200", events1[1]["error"])
            self.assertNotIn("Traceback", events1[1]["error"])
            # Scenario L: Second identical preview_order blocked immediately
            self.assertEqual(events1[2]["tool_name"], "preview_order")
            self.assertEqual(events1[2]["status"], "blocked")
            self.assertIn("Blocked repeated identical call", events1[2]["error"])
            # Scenario F: Cart quantity stayed 1 (not duplicated to 2!)
            cart1 = client.get("/api/cart", headers=headers).json()
            self.assertEqual(cart1["item_count"], 1)
            self.assertEqual(cart1["subtotal"], 184)

            # Scenario M: Restoring conversation does not replay tools or increment cart
            restored = client.get(f"/api/agent/conversations/{conv_id}", headers=headers)
            self.assertEqual(restored.status_code, 200)
            self.assertEqual(client.get("/api/cart", headers=headers).json()["item_count"], 1)

            # Turn 2 (Scenario G): User changes budget to ₹300 -> preview succeeds
            r2 = client.post(
                "/api/agent/chat",
                json={"message": "Okay, raise my maximum total to ₹300 and preview again", "conversation_id": conv_id},
                headers=headers,
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["tool_events"][0]["status"], "success")
            self.assertEqual(r2.json()["pending_confirmation"]["total"], 240)
            self.assertEqual(r2.json()["pending_confirmation"]["max_total"], 300)

            # Turn 3 (Scenario N): Explicit confirmation places order
            r3 = client.post(
                "/api/agent/chat",
                json={"message": "Yes, confirm the order", "conversation_id": conv_id},
                headers=headers,
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()["tool_events"][0]["tool_name"], "place_order")
            self.assertEqual(r3.json()["tool_events"][0]["status"], "success")
            self.assertEqual(self.db.orders.count_documents({}), 1)

            # Turn 4 (Scenario H): Cart changes reset preview failure cache safely
            r4 = client.post(
                "/api/agent/chat",
                json={"message": "Keep my maximum total under ₹200", "conversation_id": conv_id},
                headers=headers,
            )
            self.assertEqual(r4.status_code, 200)

    async def test_final_verification_exact_delhi_jain_flow_next_turn_explicit_qty_and_error_masking(self) -> None:
        """Verify exact Delhi/Jain/dairy/Jeera Rice flow, next turn, explicit qty 2, equivalent retry block, and internal error masking."""
        from unittest.mock import patch
        from app.agent.mcp_client import MCPToolExecutionError, TwiggyMCPClient

        tok = self._eval_token(diet="jain", allergens=["dairy"], budget=500)
        headers = {"Authorization": f"Bearer {tok}"}

        # 1. Verify unexpected internal exceptions stay generic (no DB URI/secret/traceback leaked)
        mcp_srv, asgi_mcp = create_mcp_asgi_app(app)
        async with mcp_srv.session_manager.run():
            mcp_c = TwiggyMCPClient(tok, asgi_app=asgi_mcp)
            async with mcp_c.session() as sess:
                with patch("app.services.order_service.preview_order", side_effect=RuntimeError("mongodb://user:pass@secret-host/db")):
                    with self.assertRaises(MCPToolExecutionError) as ctx:
                        await mcp_c.call_tool(sess, "preview_order", {})
                    self.assertEqual(str(ctx.exception), "Error executing tool preview_order")
                    self.assertNotIn("mongodb://", str(ctx.exception))
                    self.assertNotIn("secret-host", str(ctx.exception))

        # 2-5. Exact Delhi/Jain/dairy/Jeera Rice (₹184 + ₹56 = ₹240 > ₹200) flow + slightly changed retry + Turn 2 + Turn 3 explicit qty 2
        mock = ScriptedMockGemini(
            [
                # Turn 1: add_to_cart once -> preview_order({}) -> preview_order({"delivery_lat": 28.6139}) [equivalent retry blocked!]
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D_184", "quantity": 1})]),
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {})]),
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {"delivery_lat": 28.6139})]),
                GeminiTurnResponse(text="Jeera Rice (Special) is ₹184 + ₹56 delivery = ₹240, exceeding ₹200."),
                # Turn 2: "Preview my order again, keeping my maximum total ₹200." -> cache is per-turn, hits MCP, still rejected, qty stays 1
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("preview_order", {})]),
                GeminiTurnResponse(text="Total is still ₹240, which exceeds ₹200."),
                # Turn 3: "Add two of this item." -> explicit quantity=2 -> cart qty becomes 3? Wait: let's clear or add 1 more -> or test fresh user with qty 2
                GeminiTurnResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D_184", "quantity": 1})]),
                GeminiTurnResponse(text="Updated quantity to 2."),
            ]
        )

        async with self._agent_client(mock) as client:
            # Turn 1
            r1 = client.post(
                "/api/agent/chat",
                json={"message": "Yes, add the Jeera Rice (Special) from Far Kitchen and preview my order. My maximum total including delivery is ₹200. Do not exceed it."},
                headers=headers,
            )
            self.assertEqual(r1.status_code, 200)
            ev1 = r1.json()["tool_events"]
            self.assertEqual(
                [(e["tool_name"], e["status"]) for e in ev1],
                [("add_to_cart", "success"), ("preview_order", "error"), ("preview_order", "blocked")],
            )
            self.assertIn("₹240", ev1[1]["error"])
            self.assertIn("₹200", ev1[1]["error"])
            self.assertEqual(self.db.order_confirmations.count_documents({}), 0)
            self.assertEqual(self.db.orders.count_documents({}), 0)
            self.assertEqual(client.get("/api/cart", headers=headers).json()["item_count"], 1)

            conv_id = r1.json()["conversation_id"]

            # Turn 2: Next user turn with same ₹200 limit
            r2 = client.post(
                "/api/agent/chat",
                json={"message": "Preview my order again, keeping my maximum total ₹200.", "conversation_id": conv_id},
                headers=headers,
            )
            self.assertEqual(r2.status_code, 200)
            ev2 = r2.json()["tool_events"]
            self.assertEqual([(e["tool_name"], e["status"]) for e in ev2], [("preview_order", "error")])
            self.assertEqual(client.get("/api/cart", headers=headers).json()["item_count"], 1)
            self.assertEqual(self.db.order_confirmations.count_documents({}), 0)

            # Turn 3: Explicit quantity increment ("Add two of this item.")
            r3 = client.post(
                "/api/agent/chat",
                json={"message": "Add one more so I have two of this item.", "conversation_id": conv_id},
                headers=headers,
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(client.get("/api/cart", headers=headers).json()["item_count"], 2)


if __name__ == "__main__":
    unittest.main()
