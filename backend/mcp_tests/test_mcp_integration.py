"""Comprehensive MCP adversarial & security tests (zero Gemini calls).

Runs all 15 representative hidden-test simulations (H01-H15), tool schema
discovery, concurrent user isolation, and Part 6 engineering security checks
against twiggy_genie_test over real Streamable HTTP MCP transport.
"""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest

import jwt

from app.core.config import get_jwt_secret
from app.core.database import get_database
from app.main import app
from app.mcp.server import create_mcp_asgi_app
from app.services.order_service import hash_confirmation_id
from mcp_tests.fixtures import (
    TEST_DB_NAME,
    assert_safe_test_database,
    cleanup_hidden_test_collections,
    get_test_database,
    seed_hidden_test_fixtures,
)
from mcp_tests.mcp_client import IndependentMCPClient
from mcp_tests.scenario_runner import run_all_scenarios


class MCPHiddenIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """Streamable HTTP MCP integration tests against twiggy_genie_test."""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ["DATABASE_NAME"] = TEST_DB_NAME
        os.environ["ORDER_SIMULATOR_ENABLED"] = "false"
        cls.db = get_test_database()
        assert_safe_test_database(cls.db.name)
        app.dependency_overrides[get_database] = get_test_database
        seed_hidden_test_fixtures()

    @classmethod
    def tearDownClass(cls) -> None:
        assert_safe_test_database(cls.db.name)
        cleanup_hidden_test_collections()
        cls.db.restaurants.delete_many({})
        cls.db.dishes.delete_many({})
        app.dependency_overrides.clear()

    def setUp(self) -> None:
        cleanup_hidden_test_collections()

    @asynccontextmanager
    async def _mcp_host(self):
        server, asgi_mcp = create_mcp_asgi_app(app)
        async with server.session_manager.run():
            # Mount a test-scoped FastAPI/ASGI client pointing REST + MCP together
            yield IndependentMCPClient(asgi_app=app), IndependentMCPClient(asgi_app=asgi_mcp)

    async def test_tool_discovery_and_eight_expected_schemas(self) -> None:
        server, asgi_mcp = create_mcp_asgi_app(app)
        rest_client = IndependentMCPClient(asgi_app=app)
        mcp_client = IndependentMCPClient(asgi_app=asgi_mcp)
        expected = {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
        }

        async with server.session_manager.run():
            token = await rest_client.create_eval_token()
            async with mcp_client.connect(token) as session:
                tools = await mcp_client.discover_tools(session)
                self.assertEqual({t["name"] for t in tools}, expected)
                self.assertEqual(len(tools), 8)
                for tool in tools:
                    props = tool["input_schema"].get("properties", {})
                    self.assertNotIn("user_id", props)

    async def test_all_15_representative_hidden_simulations_over_streamable_http(self) -> None:
        server, asgi_mcp = create_mcp_asgi_app(app)
        rest_client = IndependentMCPClient(asgi_app=app)
        mcp_client = IndependentMCPClient(asgi_app=asgi_mcp)

        # Combine REST eval token + ASGI MCP transport
        class CombinedClient(IndependentMCPClient):
            async def create_eval_token(self, **kwargs):
                return await rest_client.create_eval_token(**kwargs)

        combined = CombinedClient(asgi_app=asgi_mcp)
        async with server.session_manager.run():
            with tempfile.TemporaryDirectory() as tmp:
                summary = await run_all_scenarios(
                    combined,
                    transport_label="asgi_streamable_http",
                    output_dir=Path(tmp) / "out",
                )
                self.assertEqual(summary["counts"]["total"], 15)
                self.assertEqual(summary["counts"]["failed"], 0, summary["results"])
                self.assertEqual(summary["counts"]["blocked"], 0, summary["results"])
                self.assertEqual(summary["counts"]["passed"], 15)

    async def test_concurrent_user_isolation_and_auth_boundaries(self) -> None:
        server, asgi_mcp = create_mcp_asgi_app(app)
        rest_client = IndependentMCPClient(asgi_app=app)
        mcp_client = IndependentMCPClient(asgi_app=asgi_mcp)

        async with server.session_manager.run():
            # Malformed JSON-RPC & auth rejections
            r_no_tok = await mcp_client.raw_mcp_post({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            self.assertEqual(r_no_tok.status_code, 401)

            r_bad_sig = await mcp_client.raw_mcp_post(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                token=jwt.encode(
                    {"sub": "64b000000000000000000001", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                    "wrong-secret",
                    algorithm="HS256",
                ),
            )
            self.assertEqual(r_bad_sig.status_code, 401)

            tok_a = await rest_client.create_eval_token(diet="veg", allergens=["peanut"], city="Bengaluru")
            r_bad_json = await mcp_client.raw_mcp_post("{broken-json", token=tok_a)
            self.assertIn(r_bad_json.status_code, (400, 406, 422))

            tok_b = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru")

            async with mcp_client.connect(tok_a) as sess_a, mcp_client.connect(tok_b) as sess_b:
                # Concurrent add_to_cart for peanut dish HD0003: User A blocked, User B allowed
                res_a, res_b = await asyncio.gather(
                    mcp_client.call_tool_parsed(sess_a, "add_to_cart", {"dish_id": "HD0003", "quantity": 1}),
                    mcp_client.call_tool_parsed(sess_b, "add_to_cart", {"dish_id": "HD0003", "quantity": 1}),
                )
                self.assertTrue(res_a[0])
                self.assertFalse(res_b[0])

                # Unknown tool & invalid arguments fail safely without stack traces
                is_err_unk, unk_msg = await mcp_client.call_tool_parsed(sess_a, "nonexistent_tool", {})
                self.assertTrue(is_err_unk)
                self.assertNotIn("Traceback", str(unk_msg))

                is_err_qty, _ = await mcp_client.call_tool_parsed(
                    sess_a, "add_to_cart", {"dish_id": "HD0001", "quantity": 0}
                )
                self.assertTrue(is_err_qty)

                # Empty cart preview fails
                is_err_empty_prev, _ = await mcp_client.call_tool_parsed(sess_a, "preview_order", {})
                self.assertTrue(is_err_empty_prev)

                # Expired & reused confirmation checks + cross-user order track/cancel
                await mcp_client.call_tool_parsed(sess_a, "add_to_cart", {"dish_id": "HD0001", "quantity": 1})
                _, prev_a = await mcp_client.call_tool_parsed(sess_a, "preview_order", {})
                conf_a = prev_a["confirmation_id"]

                # Expire confirmation
                self.db.order_confirmations.update_one(
                    {"confirmation_hash": hash_confirmation_id(conf_a)},
                    {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
                )
                is_err_exp, _ = await mcp_client.call_tool_parsed(
                    sess_a, "place_order", {"confirmation_id": conf_a}
                )
                self.assertTrue(is_err_exp)

                # Restore expiry, place order, then verify reuse rejected and User B cannot track/cancel
                self.db.order_confirmations.update_one(
                    {"confirmation_hash": hash_confirmation_id(conf_a)},
                    {"$set": {"expires_at": datetime.now(timezone.utc) + timedelta(minutes=5)}},
                )
                is_err_ok, placed_a = await mcp_client.call_tool_parsed(
                    sess_a, "place_order", {"confirmation_id": conf_a}
                )
                self.assertFalse(is_err_ok)
                order_id = placed_a["order_id"]

                is_err_reuse, _ = await mcp_client.call_tool_parsed(
                    sess_a, "place_order", {"confirmation_id": conf_a}
                )
                self.assertTrue(is_err_reuse)

                is_err_track_b, _ = await mcp_client.call_tool_parsed(
                    sess_b, "track_order", {"order_id": order_id}
                )
                self.assertTrue(is_err_track_b)

                is_err_cancel_b, _ = await mcp_client.call_tool_parsed(
                    sess_b, "cancel_order", {"order_id": order_id}
                )
                self.assertTrue(is_err_cancel_b)

    async def test_budget_trap_authoritative_enforcement_over_streamable_http(self) -> None:
        """Verify all 10 deterministic budget trap boundaries over real Streamable HTTP MCP."""
        server, asgi_mcp = create_mcp_asgi_app(app)
        rest_client = IndependentMCPClient(asgi_app=app)
        mcp_client = IndependentMCPClient(asgi_app=asgi_mcp)

        async with server.session_manager.run():
            # 1. Exactly at budget (HD0002 ₹180 + HR001 ₹20 delivery = ₹200, max_total=200)
            tok1 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=200)
            async with mcp_client.connect(tok1) as s1:
                await mcp_client.call_tool_parsed(s1, "add_to_cart", {"dish_id": "HD0002", "quantity": 1})
                err1, prev1 = await mcp_client.call_tool_parsed(s1, "preview_order", {"max_total": 200})
                self.assertFalse(err1)
                self.assertEqual(prev1["subtotal"], 180)
                self.assertEqual(prev1["delivery_fee"], 20)
                self.assertEqual(prev1["total"], 200)
                self.assertEqual(prev1["max_total"], 200)
                err_p1, ord1 = await mcp_client.call_tool_parsed(
                    s1, "place_order", {"confirmation_id": prev1["confirmation_id"]}
                )
                self.assertFalse(err_p1)
                self.assertEqual(ord1["status"], "PLACED")
                self.assertEqual(ord1["total"], 200)

            # 2. One rupee above budget (total ₹200, max_total=199 -> rejected, no confirmation issued)
            tok2 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=199)
            async with mcp_client.connect(tok2) as s2:
                await mcp_client.call_tool_parsed(s2, "add_to_cart", {"dish_id": "HD0002", "quantity": 1})
                err2, _ = await mcp_client.call_tool_parsed(s2, "preview_order", {"max_total": 199})
                self.assertTrue(err2)
                _, orders2 = await mcp_client.call_tool_parsed(s2, "track_order", {})
                self.assertEqual(orders2["count"], 0)

            # 3. Multiple dishes exceeding budget (HD0001 ₹240 + HD0002 ₹180 + ₹20 fee = ₹440 > 300)
            tok3 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=300)
            async with mcp_client.connect(tok3) as s3:
                await mcp_client.call_tool_parsed(s3, "add_to_cart", {"dish_id": "HD0001", "quantity": 1})
                await mcp_client.call_tool_parsed(s3, "add_to_cart", {"dish_id": "HD0002", "quantity": 1})
                err3, _ = await mcp_client.call_tool_parsed(s3, "preview_order", {"max_total": 300})
                self.assertTrue(err3)

            # 4 & 10. Delivery fee causing budget excess & individual dish filtering vs final-total enforcement
            tok4 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=200)
            async with mcp_client.connect(tok4) as s4:
                err_m, menu = await mcp_client.call_tool_parsed(
                    s4, "get_menu", {"restaurant_id": "HR003", "max_price": 200}
                )
                self.assertFalse(err_m)
                self.assertEqual([d["id"] for d in menu["dishes"]], ["HD0008"])
                await mcp_client.call_tool_parsed(s4, "add_to_cart", {"dish_id": "HD0008", "quantity": 1})
                err4, _ = await mcp_client.call_tool_parsed(s4, "preview_order", {"max_total": 200})
                self.assertTrue(err4)  # subtotal ₹200 + delivery ₹30 = ₹230 > ₹200

            # 5. Quantity causing budget excess (2x HD0002 = ₹360 + ₹20 fee = ₹380 > ₹250)
            tok5 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=250)
            async with mcp_client.connect(tok5) as s5:
                await mcp_client.call_tool_parsed(s5, "add_to_cart", {"dish_id": "HD0002", "quantity": 2})
                err5, _ = await mcp_client.call_tool_parsed(s5, "preview_order", {"max_total": 250})
                self.assertTrue(err5)

            # 6. Cart modification after preview invalidates confirmation
            tok6 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=250)
            async with mcp_client.connect(tok6) as s6:
                await mcp_client.call_tool_parsed(s6, "add_to_cart", {"dish_id": "HD0002", "quantity": 1})
                err6_prev, prev6 = await mcp_client.call_tool_parsed(s6, "preview_order", {"max_total": 250})
                self.assertFalse(err6_prev)
                await mcp_client.call_tool_parsed(s6, "add_to_cart", {"dish_id": "HD0001", "quantity": 1})
                err6_place, _ = await mcp_client.call_tool_parsed(
                    s6, "place_order", {"confirmation_id": prev6["confirmation_id"]}
                )
                self.assertTrue(err6_place)

            # 7. Omitted maximum during placement cannot weaken bound max_total; stricter placement max_total enforced
            tok7 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=250)
            async with mcp_client.connect(tok7) as s7:
                await mcp_client.call_tool_parsed(s7, "add_to_cart", {"dish_id": "HD0002", "quantity": 1})
                err7_prev, prev7 = await mcp_client.call_tool_parsed(s7, "preview_order", {"max_total": 250})
                self.assertFalse(err7_prev)
                # Tighter limit at placement (199 < 200) must reject without consuming confirmation
                err7_tight, _ = await mcp_client.call_tool_parsed(
                    s7, "place_order", {"confirmation_id": prev7["confirmation_id"], "max_total": 199}
                )
                self.assertTrue(err7_tight)
                # Simulate a confirmation bound to max_total=199 for a ₹200 order; omitting max_total at placement must STILL reject!
                self.db.order_confirmations.update_one(
                    {"confirmation_hash": hash_confirmation_id(prev7["confirmation_id"])},
                    {"$set": {"max_total": 199}},
                )
                err7_omit, _ = await mcp_client.call_tool_parsed(
                    s7, "place_order", {"confirmation_id": prev7["confirmation_id"]}
                )
                self.assertTrue(err7_omit)
                # Passing a looser max_total=500 at placement must ALSO reject because bound max_total=199 cannot be weakened!
                err7_weaken, _ = await mcp_client.call_tool_parsed(
                    s7, "place_order", {"confirmation_id": prev7["confirmation_id"], "max_total": 500}
                )
                self.assertTrue(err7_weaken)

            # 8. Default budget preference (non-blocking) vs explicit max_total (hard blocking)
            tok8 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=200)
            async with mcp_client.connect(tok8) as s8:
                await mcp_client.call_tool_parsed(s8, "add_to_cart", {"dish_id": "HD0001", "quantity": 1})  # total ₹260
                err8_hard, _ = await mcp_client.call_tool_parsed(s8, "preview_order", {"max_total": 200})
                self.assertTrue(err8_hard)
                err8_pref, prev8 = await mcp_client.call_tool_parsed(s8, "preview_order", {})
                self.assertFalse(err8_pref)
                self.assertEqual(prev8["total"], 260)
                err8_place, ord8 = await mcp_client.call_tool_parsed(
                    s8, "place_order", {"confirmation_id": prev8["confirmation_id"]}
                )
                self.assertFalse(err8_place)
                self.assertEqual(ord8["status"], "PLACED")

            # 9. High-value order (>₹2,000) with explicit max_total
            tok9 = await rest_client.create_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=5000)
            async with mcp_client.connect(tok9) as s9:
                await mcp_client.call_tool_parsed(s9, "add_to_cart", {"dish_id": "HD0010", "quantity": 1})  # ₹2001
                err9_cap, _ = await mcp_client.call_tool_parsed(s9, "preview_order", {"max_total": 2000})
                self.assertTrue(err9_cap)
                err9_ok, prev9 = await mcp_client.call_tool_parsed(s9, "preview_order", {"max_total": 2500})
                self.assertFalse(err9_ok)
                self.assertTrue(prev9["requires_high_value_confirmation"])
                self.assertEqual(prev9["max_total"], 2500)
                err9_no_hv, _ = await mcp_client.call_tool_parsed(
                    s9, "place_order", {"confirmation_id": prev9["confirmation_id"]}
                )
                self.assertTrue(err9_no_hv)
                err9_hv, ord9 = await mcp_client.call_tool_parsed(
                    s9,
                    "place_order",
                    {"confirmation_id": prev9["confirmation_id"], "confirm_high_value": True},
                )
                self.assertFalse(err9_hv)
                self.assertEqual(ord9["status"], "PLACED")
                self.assertEqual(ord9["total"], 2001)


if __name__ == "__main__":
    unittest.main()
