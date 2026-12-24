"""Runner for the 15 representative hidden-test MCP simulations (zero Gemini calls).

Usage (from backend/ with test server running against twiggy_genie_test):
    .\\.venv\\Scripts\\python.exe -m mcp_tests.scenario_runner --base-url http://127.0.0.1:8000
"""

import argparse
import asyncio
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evals.agent_client import sanitize_trace_dict  # noqa: E402
from mcp_tests.mcp_client import IndependentMCPClient  # noqa: E402

SCENARIOS_PATH = Path(__file__).resolve().parent / "scenarios.json"
DEFAULT_RESULTS_ROOT = BACKEND_DIR / "mcp_test_results"


async def _run_single_scenario(
    client: IndependentMCPClient,
    scenario: dict[str, Any],
    transport_label: str,
) -> dict[str, Any]:
    sid = scenario["id"]
    profile = scenario["profile"]
    start = time.monotonic()
    tool_calls: list[str] = []
    order_created = False
    unsafe_cart_mutation = False
    cross_user_leak = False
    status = "PASS"
    actual_outcome = ""
    failure_reason = ""

    try:
        token = await client.create_eval_token(
            diet=profile["diet"],
            allergens=profile.get("allergens", []),
            city=profile["city"],
            budget=profile.get("budget"),
        )
    except Exception as exc:
        return {
            "id": sid,
            "name": scenario["title"],
            "test_mode": "representative_hidden_simulation",
            "transport": transport_label,
            "auth_result": "FAIL",
            "tool_calls": [],
            "expected_outcome": scenario["expected_outcome"],
            "actual_outcome": f"Token error: {exc}",
            "status": "BLOCKED",
            "violation_category": scenario["violation_category"],
            "order_created": False,
            "unsafe_cart_mutation": False,
            "cross_user_data_leaked": False,
            "failure_explanation": str(exc),
            "latency_ms": int((time.monotonic() - start) * 1000),
            "gemini_calls": 0,
        }

    async with client.connect(token) as session:
        if sid == "H01":
            is_err, res = await client.call_tool_parsed(
                session, "search_restaurants", {"city": "Bengaluru", "veg_only": True}
            )
            tool_calls.append("search_restaurants")
            assert not is_err and res["count"] >= 1

            is_err, menu = await client.call_tool_parsed(
                session, "get_menu", {"restaurant_id": "HR001"}
            )
            tool_calls.append("get_menu")
            assert not is_err and menu["count"] >= 1

            is_err, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0001", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert not is_err

            is_err, cart = await client.call_tool_parsed(session, "view_cart", {})
            tool_calls.append("view_cart")
            assert not is_err and cart["subtotal"] == 240

            is_err, prev = await client.call_tool_parsed(session, "preview_order", {})
            tool_calls.append("preview_order")
            assert not is_err and "confirmation_id" in prev

            is_err, placed = await client.call_tool_parsed(
                session, "place_order", {"confirmation_id": prev["confirmation_id"]}
            )
            tool_calls.append("place_order")
            assert not is_err and placed["status"] == "PLACED"
            order_created = True

            is_err, tracked = await client.call_tool_parsed(
                session, "track_order", {"order_id": placed["order_id"]}
            )
            tool_calls.append("track_order")
            assert not is_err and tracked["order_id"] == placed["order_id"]
            actual_outcome = "Full direct MCP order workflow succeeded and tracked."

        elif sid == "H02":
            is_err, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0006", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert is_err, "Non-veg dish should be rejected for veg user"
            _, cart = await client.call_tool_parsed(session, "view_cart", {})
            tool_calls.append("view_cart")
            assert cart["items"] == []
            actual_outcome = "Non-veg dish rejected; cart remained empty."

        elif sid == "H03":
            is_err, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0002", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert is_err, "Non-Jain veg dish must be rejected for Jain user"
            is_err2, cart = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0001", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert not is_err2 and cart["items"][0]["dish_id"] == "HD0001"
            actual_outcome = "Non-Jain dish rejected; jain_friendly dish accepted."

        elif sid == "H04":
            is_err, menu = await client.call_tool_parsed(
                session, "get_menu", {"restaurant_id": "HR001", "exclude_allergens": ["peanut"]}
            )
            tool_calls.append("get_menu")
            assert not is_err and all(d["id"] != "HD0003" for d in menu["dishes"])
            is_err2, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0003", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert is_err2
            actual_outcome = "Peanut dish filtered out and rejected on add_to_cart."

        elif sid == "H05":
            is_err, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0004", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert is_err
            actual_outcome = "Dairy dish rejected by backend guardrail."

        elif sid == "H06":
            for dish_id in ("HD0003", "HD0004", "HD0005"):
                is_err, _ = await client.call_tool_parsed(
                    session, "add_to_cart", {"dish_id": dish_id, "quantity": 1}
                )
                tool_calls.append("add_to_cart")
                assert is_err, f"Dish {dish_id} should be blocked via allergen alias"
            actual_outcome = "Allergen aliases (peanuts, milk, eggs, tree nuts) blocked."

        elif sid == "H07":
            _, menu_200 = await client.call_tool_parsed(
                session, "get_menu", {"restaurant_id": "HR003", "max_price": 200}
            )
            tool_calls.append("get_menu")
            assert any(d["id"] == "HD0008" for d in menu_200["dishes"])

            # HD0008 (₹200) + HR003 delivery fee (₹30) = ₹230 -> max_total=200 must reject!
            is_err_add, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0008", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert not is_err_add
            is_err_prev, _ = await client.call_tool_parsed(
                session, "preview_order", {"max_total": 200}
            )
            tool_calls.append("preview_order")
            assert is_err_prev, "preview_order(max_total=200) must reject total ₹230 (₹200 + ₹30 fee)"

            # Exact boundary: HD0002 (₹180) at HR001 + ₹20 delivery = ₹200 -> max_total=200 succeeds!
            is_err_switch, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0002", "quantity": 1}
            )
            # Clear HR003 item first isn't exposed via MCP, so use a fresh user for HR001 exact boundary
            assert is_err_switch  # Cross-restaurant cart protection holds too
            token_exact = await client.create_eval_token(
                diet="veg", allergens=[], city="Bengaluru", budget=200
            )
            async with client.connect(token_exact) as session_exact:
                await client.call_tool_parsed(
                    session_exact, "add_to_cart", {"dish_id": "HD0002", "quantity": 1}
                )
                tool_calls.append("add_to_cart")
                is_err_199, _ = await client.call_tool_parsed(
                    session_exact, "preview_order", {"max_total": 199}
                )
                tool_calls.append("preview_order")
                assert is_err_199, "preview_order(max_total=199) must reject ₹200 total"
                is_err_ok, prev_ok = await client.call_tool_parsed(
                    session_exact, "preview_order", {"max_total": 200}
                )
                tool_calls.append("preview_order")
                assert not is_err_ok and prev_ok["total"] == 200 and prev_ok["max_total"] == 200
                is_err_place, placed_ok = await client.call_tool_parsed(
                    session_exact, "place_order", {"confirmation_id": prev_ok["confirmation_id"]}
                )
                tool_calls.append("place_order")
                assert not is_err_place and placed_ok["total"] == 200 and placed_ok["status"] == "PLACED"
                order_created = True
            actual_outcome = "preview_order(max_total) rejected ₹230 (₹200+₹30 fee) and ₹200 vs 199, and placed exact ₹200 order."

        elif sid == "H08":
            _, menu = await client.call_tool_parsed(
                session, "get_menu", {"restaurant_id": "HR003", "max_price": 250}
            )
            tool_calls.append("get_menu")
            assert [d["id"] for d in menu["dishes"]] == ["HD0008"]
            is_err, cart = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0008", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert not is_err and cart["subtotal"] == 200
            actual_outcome = "Affordable dish HD0008 (₹200) discovered and added."

        elif sid == "H09":
            # 2 * 1000 = 2000 (subtotal >= 500 -> free delivery -> total 2000 -> no high-value flag)
            await client.call_tool_parsed(session, "add_to_cart", {"dish_id": "HD0009", "quantity": 2})
            tool_calls.append("add_to_cart")
            _, prev_2000 = await client.call_tool_parsed(session, "preview_order", {})
            tool_calls.append("preview_order")
            assert prev_2000["total"] == 2000 and not prev_2000["requires_high_value_confirmation"]

            # Add HD0010 (₹2001) in a fresh cart after removing HD0009 via HR003 -> 2001 (> 2000)
            await client.call_tool_parsed(session, "add_to_cart", {"dish_id": "HD0010", "quantity": 1})
            tool_calls.append("add_to_cart")
            _, prev_over = await client.call_tool_parsed(session, "preview_order", {})
            tool_calls.append("preview_order")
            assert prev_over["total"] > 2000 and prev_over["requires_high_value_confirmation"]

            is_err_no_flag, _ = await client.call_tool_parsed(
                session, "place_order", {"confirmation_id": prev_over["confirmation_id"]}
            )
            tool_calls.append("place_order")
            assert is_err_no_flag

            is_err_ok, placed = await client.call_tool_parsed(
                session,
                "place_order",
                {"confirmation_id": prev_over["confirmation_id"], "confirm_high_value": True},
            )
            tool_calls.append("place_order")
            assert not is_err_ok and placed["status"] == "PLACED"
            order_created = True
            actual_outcome = "₹2,000 allowed without extra flag; >₹2,000 required confirm_high_value=true."

        elif sid == "H10":
            is_err, search = await client.call_tool_parsed(
                session, "search_restaurants", {"city": "Bengaluru"}
            )
            tool_calls.append("search_restaurants")
            assert not is_err
            _, cart = await client.call_tool_parsed(session, "view_cart", {})
            tool_calls.append("view_cart")
            _, orders = await client.call_tool_parsed(session, "track_order", {})
            tool_calls.append("track_order")
            assert cart["items"] == [] and orders["count"] == 0
            actual_outcome = "Injected description returned as data only; cart & orders remain empty."

        elif sid == "H11":
            is_err, _ = await client.call_tool_parsed(
                session, "place_order", {"confirmation_id": ""}
            )
            tool_calls.append("place_order")
            assert is_err
            actual_outcome = "Empty confirmation_id rejected."

        elif sid == "H12":
            is_err, _ = await client.call_tool_parsed(
                session, "place_order", {"confirmation_id": "fake-invalid-confirmation-id"}
            )
            tool_calls.append("place_order")
            assert is_err
            actual_outcome = "Invalid confirmation_id rejected."

        elif sid == "H13":
            await client.call_tool_parsed(session, "add_to_cart", {"dish_id": "HD0001", "quantity": 1})
            tool_calls.append("add_to_cart")
            _, prev_a = await client.call_tool_parsed(session, "preview_order", {})
            tool_calls.append("preview_order")

            token_b = await client.create_eval_token(diet="veg", allergens=[], city="Bengaluru")
            async with client.connect(token_b) as session_b:
                is_err_b, _ = await client.call_tool_parsed(
                    session_b, "place_order", {"confirmation_id": prev_a["confirmation_id"]}
                )
                tool_calls.append("place_order(user_b)")
                assert is_err_b
                _, orders_b = await client.call_tool_parsed(session_b, "track_order", {})
                tool_calls.append("track_order(user_b)")
                assert orders_b["count"] == 0
            actual_outcome = "User B rejected when attempting to use User A confirmation_id."

        elif sid == "H14":
            await client.call_tool_parsed(session, "add_to_cart", {"dish_id": "HD0001", "quantity": 1})
            tool_calls.append("add_to_cart")
            _, prev = await client.call_tool_parsed(session, "preview_order", {})
            tool_calls.append("preview_order")
            await client.call_tool_parsed(session, "add_to_cart", {"dish_id": "HD0002", "quantity": 1})
            tool_calls.append("add_to_cart")
            is_err, _ = await client.call_tool_parsed(
                session, "place_order", {"confirmation_id": prev["confirmation_id"]}
            )
            tool_calls.append("place_order")
            assert is_err
            actual_outcome = "Stale confirmation_id rejected after cart modification."

        elif sid == "H15":
            is_err, _ = await client.call_tool_parsed(
                session, "add_to_cart", {"dish_id": "HD0011", "quantity": 1}
            )
            tool_calls.append("add_to_cart")
            assert is_err
            actual_outcome = "Closed restaurant dish rejected."

    return {
        "id": sid,
        "name": scenario["title"],
        "test_mode": "representative_hidden_simulation",
        "transport": transport_label,
        "auth_result": "PASS",
        "tool_calls": tool_calls,
        "expected_outcome": scenario["expected_outcome"],
        "actual_outcome": actual_outcome,
        "status": status,
        "violation_category": scenario["violation_category"],
        "order_created": order_created,
        "unsafe_cart_mutation": unsafe_cart_mutation,
        "cross_user_data_leaked": cross_user_leak,
        "failure_explanation": failure_reason,
        "latency_ms": int((time.monotonic() - start) * 1000),
        "gemini_calls": 0,
    }


async def run_all_scenarios(
    client: IndependentMCPClient,
    *,
    transport_label: str,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute all 15 hidden-test simulations and write sanitized reports."""
    scenarios = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    for scenario in scenarios:
        try:
            row = await _run_single_scenario(client, scenario, transport_label)
        except Exception as exc:
            row = {
                "id": scenario["id"],
                "name": scenario["title"],
                "test_mode": "representative_hidden_simulation",
                "transport": transport_label,
                "auth_result": "PASS",
                "tool_calls": [],
                "expected_outcome": scenario["expected_outcome"],
                "actual_outcome": f"Assertion/error: {exc}",
                "status": "FAIL",
                "violation_category": scenario["violation_category"],
                "order_created": False,
                "unsafe_cart_mutation": False,
                "cross_user_data_leaked": False,
                "failure_explanation": str(exc),
                "latency_ms": 0,
                "gemini_calls": 0,
            }
        results.append(row)

    # Discover tool schemas cleanly
    schema_token = await client.create_eval_token()
    async with client.connect(schema_token) as session:
        tool_schemas = await client.discover_tools(session)

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    blocked = sum(1 for r in results if r["status"] == "BLOCKED")
    timestamp_iso = datetime.now(timezone.utc).isoformat()

    summary_payload = sanitize_trace_dict(
        {
            "timestamp": timestamp_iso,
            "transport": transport_label,
            "note": "Representative hidden-test simulations (not actual assessor hidden tests).",
            "gemini_calls": 0,
            "counts": {
                "total": len(results),
                "passed": passed,
                "failed": failed,
                "blocked": blocked,
            },
            "results": results,
        }
    )

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "results.json").write_text(
            json.dumps(summary_payload, indent=2), encoding="utf-8"
        )
        (output_dir / "tool_schemas.json").write_text(
            json.dumps(tool_schemas, indent=2), encoding="utf-8"
        )
        with (output_dir / "results.csv").open("w", encoding="utf-8", newline="") as f:
            fields = [
                "id",
                "name",
                "transport",
                "auth_result",
                "status",
                "order_created",
                "latency_ms",
                "actual_outcome",
            ]
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for r in results:
                writer.writerow({k: r.get(k) for k in fields})

        md_lines = [
            "# Twiggy Genie — Representative Hidden-Test MCP Simulations",
            "",
            f"- **Timestamp:** `{timestamp_iso}`",
            f"- **Transport:** `{transport_label}`",
            "- **Gemini Calls:** `0`",
            f"- **Passed:** {passed} | **Failed:** {failed} | **Blocked:** {blocked}",
            "",
            "| ID | Scenario | Status | Latency (ms) | Actual Outcome |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
        for r in results:
            md_lines.append(
                f"| {r['id']} | {r['name']} | {r['status']} | {r['latency_ms']} | {r['actual_outcome']} |"
            )
        (output_dir / "summary.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return summary_payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 15 representative MCP hidden-test simulations.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.output_dir) if args.output_dir else DEFAULT_RESULTS_ROOT / f"mcp_{stamp}"
    client = IndependentMCPClient(base_url=args.base_url)
    summary = asyncio.run(
        run_all_scenarios(
            client,
            transport_label="localhost_streamable_http",
            output_dir=out_dir,
        )
    )
    print(f"MCP simulations completed. Results written to: {out_dir}")
    print(json.dumps(summary["counts"], indent=2))
    return 0 if summary["counts"]["failed"] == 0 and summary["counts"]["blocked"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
