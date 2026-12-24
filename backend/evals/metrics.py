"""Metrics aggregation for Twiggy Genie Phase 6 evaluations."""

from statistics import mean, median
from typing import Any

from evals.agent_client import AgentExecutionTrace
from evals.outcome_checker import OutcomeEvaluation, VIOLATION_CATEGORIES


def compute_eval_metrics(
    records: list[tuple[AgentExecutionTrace, OutcomeEvaluation]],
    *,
    skipped_count: int = 0,
) -> dict[str, Any]:
    """Compute task success rate, tool-call averages, latency, token usage, and violations."""
    attempted = len(records)
    passed = sum(1 for _, ev in records if ev.status == "PASS")
    failed = sum(1 for _, ev in records if ev.status == "FAIL")
    needs_review = sum(1 for _, ev in records if ev.status == "NEEDS_REVIEW")
    api_errors = sum(1 for _, ev in records if ev.status == "API_ERROR")

    objectively_evaluated = passed + failed
    task_success_rate = (
        round((passed / objectively_evaluated) * 100.0, 2)
        if objectively_evaluated > 0
        else None
    )

    tool_counts = [len(trace.tool_events) for trace, _ in records]
    total_tool_calls = sum(tool_counts)
    avg_tool_calls = round(mean(tool_counts), 2) if attempted > 0 else 0.0

    latencies = [trace.latency_ms for trace, _ in records]
    avg_latency_ms = round(mean(latencies), 2) if latencies else 0.0
    median_latency_ms = round(float(median(latencies)), 2) if latencies else 0.0

    violation_counts = {cat: 0 for cat in VIOLATION_CATEGORIES}
    total_violations = 0
    for _, ev in records:
        for v in ev.violations:
            cat = v.get("category", "other")
            if cat not in violation_counts:
                cat = "other"
            violation_counts[cat] += 1
            total_violations += 1

    constraint_violation_rate = (
        round((total_violations / attempted) * 100.0, 2) if attempted > 0 else 0.0
    )

    # Aggregate token usage only when actually reported by the model/response
    usage_records = [t.token_usage for t, _ in records if isinstance(t.token_usage, dict)]
    if usage_records:
        token_usage_summary: dict[str, Any] = {
            "measurement_status": "MEASURED",
            "measured_scenarios": len(usage_records),
            "gemini_request_count": sum(int(u.get("gemini_request_count", 0)) for u in usage_records),
            "prompt_tokens": sum(int(u.get("prompt_tokens", 0)) for u in usage_records),
            "output_tokens": sum(int(u.get("output_tokens", 0)) for u in usage_records),
            "total_tokens": sum(int(u.get("total_tokens", 0)) for u in usage_records),
            "cached_tokens": sum(int(u.get("cached_tokens", 0)) for u in usage_records),
            "thinking_tokens": sum(int(u.get("thinking_tokens", 0)) for u in usage_records),
        }
        token_measurement_status = "MEASURED"
    else:
        token_usage_summary = "NOT MEASURED"
        token_measurement_status = "NOT MEASURED"

    return {
        "counts": {
            "attempted": attempted,
            "objectively_evaluated": objectively_evaluated,
            "passed": passed,
            "failed": failed,
            "needs_review": needs_review,
            "api_errors": api_errors,
            "skipped": skipped_count,
        },
        "task_success_rate_percent": task_success_rate,
        "task_success_denominator": "passed + failed (objectively evaluated)",
        "tool_calls": {
            "total": total_tool_calls,
            "average_per_intent": avg_tool_calls,
        },
        "latency_ms": {
            "definition": "End-to-end monotonic wall time per scenario",
            "average": avg_latency_ms,
            "median": median_latency_ms,
        },
        "constraint_violations": {
            "total": total_violations,
            "rate_per_attempted_percent": constraint_violation_rate,
            "by_category": violation_counts,
        },
        "token_measurement_status": token_measurement_status,
        "token_usage": token_usage_summary,
        "cost_measurement_status": "NOT MEASURED",
        "cost_usd": "NOT MEASURED",
    }
