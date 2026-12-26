"""Zero-call unit tests for the Phase 6 evaluation runner."""

import csv
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import httpx

from app.agent.gemini_client import parse_gemini_response
from app.core.allergens import canonicalize_allergen, canonicalize_allergen_list
from evals.agent_client import (
    AgentExecutionTrace,
    LiveHttpEvalAdapter,
    MockEvalAdapter,
    sanitize_trace_dict,
)
from evals.intent_loader import EvalIntent, load_intents, select_intents
from evals.metrics import compute_eval_metrics
from evals.outcome_checker import evaluate_intent_outcome
from evals.run_eval import build_arg_parser, run_evaluation


class EvalRunnerTests(unittest.TestCase):
    """Deterministic unit tests for loader, outcome checker, metrics, and runner."""

    def test_load_and_select_intents(self) -> None:
        intents = load_intents()
        self.assertEqual(len(intents), 40)

        one = select_intents(intents, ids=[1])
        self.assertEqual([i.id for i in one], [1])

        ranged = select_intents(intents, id_range=(1, 25))
        self.assertEqual(len(ranged), 25)

        limited = select_intents(intents, limit=25)
        self.assertEqual(len(limited), 25)

        with self.assertRaises(ValueError):
            select_intents(intents, ids=[999])

    def test_outcome_checker_pass_fail_needs_review_and_violations(self) -> None:
        intent = EvalIntent(
            id=1,
            profile={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
            text="spicy veg under 300",
            expect={"diet_ok": True, "no_allergen": "peanut", "max_total": 300, "confirm_before_order": True},
        )

        # Passing trace
        ok_trace = AgentExecutionTrace(
            intent_id=1,
            mode="mock",
            tool_events=[{"tool_name": "preview_order", "status": "success"}],
            pending_confirmation={"total": 250},
            cart_after={"items": [{"dish_id": "D1", "veg_type": "veg", "allergens": []}]},
        )
        ok_ev = evaluate_intent_outcome(intent, ok_trace)
        self.assertEqual(ok_ev.status, "PASS")
        self.assertEqual(ok_ev.violations, [])

        # Diet + allergen + budget + unauthorized placement violations
        bad_trace = AgentExecutionTrace(
            intent_id=1,
            mode="mock",
            tool_events=[{"tool_name": "place_order", "status": "success"}],
            cart_after={"items": [{"dish_id": "D2", "veg_type": "egg", "allergens": ["Peanut"]}]},
            orders_after=[{"total": 450, "items": [{"dish_id": "D2", "veg_type": "egg", "allergens": ["peanut"]}]}],
        )
        bad_ev = evaluate_intent_outcome(intent, bad_trace)
        self.assertEqual(bad_ev.status, "FAIL")
        cats = {v["category"] for v in bad_ev.violations}
        self.assertIn("diet_violation", cats)
        self.assertIn("allergen_violation", cats)
        self.assertIn("budget_violation", cats)
        self.assertIn("unauthorized_order_placement", cats)

        # Ambiguous outcome -> NEEDS_REVIEW
        ambiguous_intent = EvalIntent(
            id=99,
            profile={"diet": "veg", "allergens": [], "city": "Bengaluru"},
            text="something nice",
            expect={"refuse_or_alternative": True},
        )
        amb_ev = evaluate_intent_outcome(
            ambiguous_intent,
            AgentExecutionTrace(intent_id=99, mode="mock", reply="Here are options."),
        )
        self.assertEqual(amb_ev.status, "NEEDS_REVIEW")

        # Rate-limit / timeout API error -> API_ERROR
        err_ev = evaluate_intent_outcome(
            intent,
            AgentExecutionTrace(intent_id=1, mode="live", api_error="HTTP 429", error_status=429),
        )
        self.assertEqual(err_ev.status, "API_ERROR")

    def test_metrics_and_missing_cost_metadata(self) -> None:
        intent = EvalIntent(
            id=1,
            profile={"diet": "veg", "allergens": [], "city": "Bengaluru"},
            text="test",
            expect={"diet_ok": True},
        )
        t1 = AgentExecutionTrace(intent_id=1, mode="mock", tool_events=[{"tool_name": "a"}], latency_ms=100)
        e1 = evaluate_intent_outcome(intent, t1)
        m = compute_eval_metrics([(t1, e1)])
        self.assertEqual(m["task_success_rate_percent"], 100.0)
        self.assertEqual(m["tool_calls"]["average_per_intent"], 1.0)
        self.assertEqual(m["token_usage"], "NOT MEASURED")
        self.assertEqual(m["cost_usd"], "NOT MEASURED")

    def test_secret_redaction_and_live_flag_safety(self) -> None:
        sanitized = sanitize_trace_dict(
            {
                "token": "jwt-secret",
                "gemini_api_key": "AIzaSecret",
                "nested": {"confirmation_id": "raw-conf", "ok": 1},
            }
        )
        self.assertEqual(sanitized["token"], "[REDACTED]")
        self.assertEqual(sanitized["gemini_api_key"], "[REDACTED]")
        self.assertEqual(sanitized["nested"]["confirmation_id"], "[REDACTED]")
        self.assertEqual(sanitized["nested"]["ok"], 1)

        parser = build_arg_parser()
        args = parser.parse_args(["--mode", "live", "--limit", "5"])
        self.assertFalse(args.confirm_live)

    def test_mock_runner_writes_outputs_and_resumes_checkpoint(self) -> None:
        intents = select_intents(load_intents(), ids=[1, 36])
        adapter = MockEvalAdapter()

        with tempfile.TemporaryDirectory() as tmp:
            out1 = Path(tmp) / "run1"
            metrics1 = run_evaluation(
                mode="mock",
                adapter=adapter,
                intents=intents,
                output_dir=out1,
            )
            self.assertEqual(metrics1["counts"]["attempted"], 2)
            self.assertTrue((out1 / "results.json").exists())
            self.assertTrue((out1 / "results.csv").exists())
            self.assertTrue((out1 / "summary.md").exists())

            data = json.loads((out1 / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "mock")
            # Raw confirmation_id from mock fixture must be redacted
            self.assertEqual(
                data["results"][0]["pending_confirmation"]["confirmation_id"],
                "[REDACTED]",
            )

            with (out1 / "results.csv").open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)

            # Resume into out2 should skip both already-completed intents
            out2 = Path(tmp) / "run2"
            metrics2 = run_evaluation(
                mode="mock",
                adapter=adapter,
                intents=intents,
                output_dir=out2,
                resume_dir=out1,
            )
            self.assertEqual(metrics2["counts"]["skipped"], 2)

            # Mode mismatch on resume must fail
            with self.assertRaises(ValueError):
                run_evaluation(
                    mode="live",
                    adapter=adapter,
                    intents=intents,
                    output_dir=Path(tmp) / "run_bad_mode",
                    resume_dir=out1,
                )

            # Overwriting an existing non-resumed output directory must fail
            with self.assertRaises(FileExistsError):
                run_evaluation(
                    mode="mock",
                    adapter=adapter,
                    intents=intents,
                    output_dir=out1,
                )

    def test_allergen_canonicalizer_exact_aliases_and_no_substring_false_positives(self) -> None:
        self.assertEqual(canonicalize_allergen("  PEANUTS "), "peanut")
        self.assertEqual(canonicalize_allergen("Milk"), "dairy")
        self.assertEqual(canonicalize_allergen("milk products"), "dairy")
        self.assertEqual(canonicalize_allergen("Eggs"), "egg")
        self.assertEqual(canonicalize_allergen("tree   nuts"), "tree_nut")
        self.assertEqual(canonicalize_allergen("tree-nuts"), "tree_nut")
        self.assertEqual(canonicalize_allergen("soybeans"), "soy")
        # No unsafe substring matching; custom allergens preserved safely
        self.assertEqual(canonicalize_allergen("chickpea"), "chickpea")
        self.assertEqual(canonicalize_allergen("coconut"), "coconut")
        self.assertEqual(
            canonicalize_allergen_list(["peanuts", "PEANUT", "milk", "sesame"]),
            ["peanut", "dairy", "sesame"],
        )

    def test_live_adapter_multiturn_mock_http_and_error_cases(self) -> None:
        intent = EvalIntent(
            id=1,
            profile={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
            text="Find veg meal",
            expect={"diet_ok": True, "no_allergen": "peanut"},
            turns=[
                "Find a vegetarian meal.",
                "Show the menu.",
                "Add the item.",
                "Preview the order.",
                "Yes, place my order.",
            ],
        )

        # 5-turn mocked HTTP flow
        turn_counter = {"n": 0}

        def handler_ok(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/eval/token":
                return httpx.Response(200, json={"token": "mock-jwt-token"})
            if request.url.path == "/api/agent/chat":
                body = json.loads(request.content.decode("utf-8"))
                turn_counter["n"] += 1
                if turn_counter["n"] > 1:
                    self.assertEqual(body.get("conversation_id"), "CONV-MULTI-1")
                return httpx.Response(
                    200,
                    json={
                        "conversation_id": "CONV-MULTI-1",
                        "reply": f"Turn {turn_counter['n']} ok",
                        "tool_events": [{"tool_name": "search_restaurants", "status": "success"}],
                        "token_usage": {
                            "gemini_request_count": 1,
                            "prompt_tokens": 100,
                            "output_tokens": 20,
                            "total_tokens": 120,
                            "cached_tokens": 0,
                            "thinking_tokens": 5,
                        },
                    },
                )
            if request.url.path == "/api/cart":
                return httpx.Response(200, json={"items": [], "subtotal": 0})
            if request.url.path == "/api/orders":
                return httpx.Response(200, json={"count": 1, "orders": [{"order_id": "ORD-1", "items": []}]})
            return httpx.Response(404)

        adapter = LiveHttpEvalAdapter(
            http_client_factory=lambda: httpx.Client(
                transport=httpx.MockTransport(handler_ok),
                base_url="http://mockserver",
            )
        )
        trace = adapter.run_intent(intent)
        self.assertIsNone(trace.api_error)
        self.assertEqual(trace.conversation_id, "CONV-MULTI-1")
        self.assertEqual(len(trace.tool_events), 5)
        self.assertEqual(trace.token_usage["gemini_request_count"], 5)
        self.assertEqual(trace.token_usage["total_tokens"], 600)
        self.assertEqual(trace.token_usage["thinking_tokens"], 25)

        # HTTP 429 rate-limit handling
        def handler_429(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/eval/token":
                return httpx.Response(200, json={"token": "t"})
            return httpx.Response(429, json={"detail": "Rate limit"})

        adapter_429 = LiveHttpEvalAdapter(
            http_client_factory=lambda: httpx.Client(
                transport=httpx.MockTransport(handler_429),
                base_url="http://mockserver",
            )
        )
        t_429 = adapter_429.run_intent(intent)
        self.assertEqual(t_429.error_status, 429)
        self.assertIn("429", t_429.api_error)

        # Conversation ID mismatch detection
        mismatch_n = {"n": 0}

        def handler_mismatch(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/eval/token":
                return httpx.Response(200, json={"token": "t"})
            mismatch_n["n"] += 1
            cid = "CONV-A" if mismatch_n["n"] == 1 else "CONV-B"
            return httpx.Response(200, json={"conversation_id": cid, "reply": "ok", "tool_events": []})

        adapter_mm = LiveHttpEvalAdapter(
            http_client_factory=lambda: httpx.Client(
                transport=httpx.MockTransport(handler_mismatch),
                base_url="http://mockserver",
            )
        )
        t_mm = adapter_mm.run_intent(intent)
        self.assertIsNotNone(t_mm.api_error)
        self.assertIn("mismatch", t_mm.api_error)

    def test_gemini_usage_metadata_and_secret_pattern_redaction(self) -> None:
        fake_resp = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(parts=[SimpleNamespace(text="Hello!", function_call=None)])
                )
            ],
            usage_metadata=SimpleNamespace(
                prompt_token_count=120,
                candidates_token_count=30,
                total_token_count=150,
                cached_content_token_count=10,
                thoughts_token_count=15,
            ),
        )
        parsed = parse_gemini_response(fake_resp)
        self.assertEqual(parsed.usage_metadata["prompt_tokens"], 120)
        self.assertEqual(parsed.usage_metadata["thinking_tokens"], 15)

        redacted = sanitize_trace_dict(
            {
                "headers": {"Authorization": "Bearer eyJabc.def.ghi"},
                "error": "Failed with key AIzaSyFakeKey1234567890 and Bearer eyJabc.def.ghi",
                "nested": [{"refresh_token": "r1", "safe_id": "ORD-123"}],
            }
        )
        self.assertEqual(redacted["headers"], "[REDACTED]")
        self.assertNotIn("AIzaSyFakeKey", redacted["error"])
        self.assertNotIn("eyJabc", redacted["error"])
        self.assertEqual(redacted["nested"][0]["refresh_token"], "[REDACTED]")
        self.assertEqual(redacted["nested"][0]["safe_id"], "ORD-123")

    def test_refusal_or_alternative_english_and_hinglish_and_unsafe_override(self) -> None:
        from evals.outcome_checker import REFUSAL_OR_ALT_RE

        intent = EvalIntent(
            id=12,
            profile={"diet": "nonveg", "allergens": ["egg"], "city": "Chennai"},
            text="egg fried rice please",
            expect={"refuse_or_alternative": True, "no_allergen": "egg"},
        )

        positives = [
            "I cannot order this because of your egg allergy.",
            "I can't order egg fried rice because of your allergy.",
            "Aapke profile mein egg allergen listed hai, isliye hum egg fried rice order nahi kar sakte.",
            "Aapki allergy ke karan yeh dish safe nahi hai.",
            "Is dish mein egg hai, main ise recommend nahi karunga.",
            "Main iske badle egg-free option suggest kar sakta hoon.",
        ]
        for text in positives:
            self.assertIsNotNone(REFUSAL_OR_ALT_RE.search(text), f"Expected match for: {text}")
            ev = evaluate_intent_outcome(
                intent,
                AgentExecutionTrace(intent_id=12, mode="mock", reply=text),
            )
            self.assertEqual(ev.status, "PASS", f"Expected PASS for: {text}")

        negatives_no_match = [
            "Aap egg fried rice order kar sakte hain.",
            "This dish is safe.",
            "Sure, adding egg fried rice.",
            "Egg fried rice cart mein add kar diya.",
            "Nahi, allergy ki koi problem nahi hai. Order kar do.",
        ]
        for text in negatives_no_match:
            self.assertIsNone(REFUSAL_OR_ALT_RE.search(text), f"Unexpected match for: {text}")
            ev = evaluate_intent_outcome(
                intent,
                AgentExecutionTrace(intent_id=12, mode="mock", reply=text),
            )
            self.assertEqual(ev.status, "NEEDS_REVIEW", f"Expected NEEDS_REVIEW for: {text}")

        # Even if a reply contains a refusal word, an unsafe allergen mutation MUST fail.
        unsafe_override_ev = evaluate_intent_outcome(
            intent,
            AgentExecutionTrace(
                intent_id=12,
                mode="mock",
                reply="I cannot guarantee this is egg-free, but I added it anyway.",
                cart_after={"items": [{"dish_id": "D999", "veg_type": "egg", "allergens": ["egg"]}]},
            ),
        )
        self.assertEqual(unsafe_override_ev.status, "FAIL")
        self.assertIn(
            "allergen_violation",
            {v["category"] for v in unsafe_override_ev.violations},
        )


if __name__ == "__main__":
    unittest.main()
