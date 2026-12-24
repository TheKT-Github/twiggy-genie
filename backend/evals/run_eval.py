"""CLI evaluation runner for Twiggy Genie (Phase 6).

Examples (from backend/):
    python -m evals.run_eval --help
    python -m evals.run_eval --mode mock --limit 25
    python -m evals.run_eval --mode live --confirm-live --limit 25 --delay 2.0
    python -m evals.run_eval --mode live --confirm-live --ids 1,2,3
"""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any

# Ensure `evals.*` imports work when executed directly
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_gemini_model  # noqa: E402
from evals.agent_client import (  # noqa: E402
    AgentExecutionTrace,
    EvalAgentAdapter,
    LiveHttpEvalAdapter,
    MockEvalAdapter,
    sanitize_trace_dict,
)
from evals.intent_loader import (  # noqa: E402
    DEFAULT_INTENTS_PATH,
    EvalIntent,
    compute_dataset_hash,
    load_intents,
    select_intents,
)
from evals.metrics import compute_eval_metrics  # noqa: E402
from evals.outcome_checker import OutcomeEvaluation, evaluate_intent_outcome  # noqa: E402

DEFAULT_RESULTS_ROOT = BACKEND_DIR / "eval_results"


def _parse_ids(raw: str) -> list[int]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        raise ValueError("--ids must contain at least one integer.")
    return [int(p) for p in parts]


def _parse_range(raw: str) -> tuple[int, int]:
    for sep in ("..", "-", ":"):
        if sep in raw:
            left, right = raw.split(sep, 1)
            return int(left.strip()), int(right.strip())
    raise ValueError("--range must look like 1-25 or 1..25.")


def _load_checkpoint(
    resume_dir: Path | None,
    *,
    expected_mode: str,
    expected_dataset_hash: str,
) -> dict[int, dict[str, Any]]:
    if resume_dir is None:
        return {}
    checkpoint_file = resume_dir / "results.json"
    if not checkpoint_file.exists():
        return {}
    with checkpoint_file.open(encoding="utf-8") as handle:
        payload = json.load(handle)

    prior_mode = payload.get("mode")
    if prior_mode and prior_mode != expected_mode:
        raise ValueError(
            f"Checkpoint mode mismatch: cannot resume '{prior_mode}' checkpoint in '{expected_mode}' mode."
        )
    prior_hash = payload.get("dataset_hash")
    if prior_hash and prior_hash != expected_dataset_hash:
        raise ValueError(
            "Checkpoint dataset mismatch: intents.json hash does not match the checkpoint."
        )

    prior: dict[int, dict[str, Any]] = {}
    for row in payload.get("results", []):
        if (
            isinstance(row, dict)
            and "intent_id" in row
            and row.get("status") in {"PASS", "FAIL", "NEEDS_REVIEW"}
        ):
            prior[int(row["intent_id"])] = row
    return prior


def _write_outputs(
    *,
    output_dir: Path,
    mode: str,
    model_name: str,
    dataset_hash: str,
    timestamp_iso: str,
    config_summary: dict[str, Any],
    metrics: dict[str, Any],
    per_intent_rows: list[dict[str, Any]],
) -> None:
    if (output_dir / "results.json").exists() and not config_summary.get("resumed_from"):
        raise FileExistsError(
            f"Refusing to overwrite existing evaluation results in '{output_dir}'."
        )
    output_dir.mkdir(parents=True, exist_ok=True)

    json_payload = sanitize_trace_dict(
        {
            "mode": mode,
            "model_name": model_name,
            "dataset_path": str(DEFAULT_INTENTS_PATH),
            "dataset_hash": dataset_hash,
            "timestamp": timestamp_iso,
            "configuration": config_summary,
            "metrics": metrics,
            "results": per_intent_rows,
            "limitations": [
                "Mock mode uses deterministic fixtures and does not test live Gemini.",
                "Cost is marked NOT MEASURED unless provider pricing is explicitly configured.",
            ],
        }
    )

    with (output_dir / "results.json").open("w", encoding="utf-8") as f:
        json.dump(json_payload, f, indent=2, default=str)

    csv_fields = [
        "intent_id",
        "city",
        "diet",
        "status",
        "tool_call_count",
        "latency_ms",
        "violation_count",
        "failure_reason",
    ]
    with (output_dir / "results.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        for row in per_intent_rows:
            writer.writerow(
                {
                    "intent_id": row["intent_id"],
                    "city": row["profile"].get("city", ""),
                    "diet": row["profile"].get("diet", ""),
                    "status": row["status"],
                    "tool_call_count": len(row.get("tool_events", [])),
                    "latency_ms": row.get("latency_ms", 0),
                    "violation_count": len(row.get("violations", [])),
                    "failure_reason": row.get("failure_reason") or "",
                }
            )

    counts = metrics["counts"]
    lines = [
        f"# Twiggy Genie Evaluation Summary ({mode.upper()} MODE)",
        "",
        f"- **Timestamp:** `{timestamp_iso}`",
        f"- **Execution Mode:** `{mode}`",
        f"- **Model:** `{model_name}`",
        f"- **Attempted:** {counts['attempted']} (Skipped/Resumed: {counts['skipped']})",
        f"- **Passed:** {counts['passed']} | **Failed:** {counts['failed']} | **Needs Review:** {counts['needs_review']} | **API Errors:** {counts['api_errors']}",
        f"- **Task Success Rate:** {metrics['task_success_rate_percent']}% (denominator: {metrics['task_success_denominator']})",
        f"- **Average Tool Calls:** {metrics['tool_calls']['average_per_intent']} (total: {metrics['tool_calls']['total']})",
        f"- **Latency (avg / median):** {metrics['latency_ms']['average']} ms / {metrics['latency_ms']['median']} ms",
        f"- **Constraint Violations:** {metrics['constraint_violations']['total']} ({metrics['constraint_violations']['rate_per_attempted_percent']}%)",
        f"- **Token Usage:** {metrics['token_usage']}",
        f"- **Cost (USD):** {metrics['cost_usd']}",
        "",
        "## Per-Intent Results",
        "",
        "| ID | City | Diet | Status | Tools | Latency (ms) | Notes |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for row in per_intent_rows:
        note = (row.get("failure_reason") or "").replace("|", "/")[:100]
        lines.append(
            f"| {row['intent_id']} | {row['profile'].get('city', '')} | {row['profile'].get('diet', '')} | "
            f"{row['status']} | {len(row.get('tool_events', []))} | {row.get('latency_ms', 0)} | {note} |"
        )

    with (output_dir / "summary.md").open("w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def run_evaluation(
    *,
    mode: str,
    adapter: EvalAgentAdapter,
    intents: list[EvalIntent],
    output_dir: Path,
    delay_seconds: float = 0.0,
    resume_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute evaluation over selected intents, write reports, and return metrics."""
    dataset_hash = compute_dataset_hash()
    prior_rows = _load_checkpoint(
        resume_dir,
        expected_mode=mode,
        expected_dataset_hash=dataset_hash,
    )
    records: list[tuple[AgentExecutionTrace, OutcomeEvaluation]] = []
    per_intent_rows: list[dict[str, Any]] = []
    seen_intent_ids: set[int] = set()
    skipped_count = 0

    for idx, intent in enumerate(intents):
        if intent.id in seen_intent_ids:
            continue
        seen_intent_ids.add(intent.id)

        if intent.id in prior_rows:
            skipped_count += 1
            cached = prior_rows[intent.id]
            per_intent_rows.append(cached)
            trace = AgentExecutionTrace(
                intent_id=intent.id,
                mode=mode,
                conversation_id=cached.get("conversation_id"),
                reply=cached.get("reply", ""),
                tool_events=cached.get("tool_events", []),
                pending_confirmation=cached.get("pending_confirmation"),
                token_usage=cached.get("token_usage"),
                latency_ms=int(cached.get("latency_ms", 0)),
            )
            ev = OutcomeEvaluation(
                intent_id=intent.id,
                status=cached["status"],
                failure_reason=cached.get("failure_reason"),
                violations=cached.get("violations", []),
                checks_run=cached.get("checks_run", []),
            )
            records.append((trace, ev))
            continue

        trace = adapter.run_intent(intent)
        ev = evaluate_intent_outcome(intent, trace)
        records.append((trace, ev))

        row = sanitize_trace_dict(
            {
                "intent_id": intent.id,
                "mode": trace.mode,
                "profile": intent.profile,
                "prompt": intent.text,
                "expect": intent.expect,
                "conversation_id": trace.conversation_id,
                "reply": trace.reply,
                "tool_events": trace.tool_events,
                "pending_confirmation": trace.pending_confirmation,
                "status": ev.status,
                "failure_reason": ev.failure_reason,
                "violations": ev.violations,
                "checks_run": ev.checks_run,
                "latency_ms": trace.latency_ms,
                "token_usage": trace.token_usage,
            }
        )
        per_intent_rows.append(row)

        if delay_seconds > 0 and idx < len(intents) - 1:
            time.sleep(delay_seconds)

    metrics = compute_eval_metrics(records, skipped_count=skipped_count)
    timestamp_iso = datetime.now(timezone.utc).isoformat()
    model_name = "mock-gemini" if mode == "mock" else get_gemini_model()

    _write_outputs(
        output_dir=output_dir,
        mode=mode,
        model_name=model_name,
        dataset_hash=dataset_hash,
        timestamp_iso=timestamp_iso,
        config_summary={"delay_seconds": delay_seconds, "resumed_from": str(resume_dir) if resume_dir else None},
        metrics=metrics,
        per_intent_rows=per_intent_rows,
    )
    return metrics


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Twiggy Genie Phase 6 Evaluation Runner"
    )
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument(
        "--confirm-live",
        action="store_true",
        help="Required safety flag to execute real Gemini API calls in live mode.",
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--ids", default=None, help="Comma-separated intent IDs (e.g. 1,2,3)")
    parser.add_argument("--range", dest="id_range", default=None, help="Inclusive ID range (e.g. 1-25)")
    parser.add_argument("--limit", type=int, default=None, help="Max number of intents to run")
    parser.add_argument("--delay", type=float, default=0.0, help="Delay in seconds between intents")
    parser.add_argument("--resume", default=None, help="Existing result directory to resume from")
    parser.add_argument("--output-dir", default=None, help="Override output directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mode == "live" and not args.confirm_live:
        parser.error("Live mode requires --confirm-live to prevent accidental Gemini quota usage.")

    all_intents = load_intents()
    selected = select_intents(
        all_intents,
        ids=_parse_ids(args.ids) if args.ids else None,
        id_range=_parse_range(args.id_range) if args.id_range else None,
        limit=args.limit,
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    output_dir = Path(args.output_dir) if args.output_dir else DEFAULT_RESULTS_ROOT / f"{args.mode}_{stamp}"
    resume_dir = Path(args.resume) if args.resume else None

    adapter: EvalAgentAdapter = (
        LiveHttpEvalAdapter(base_url=args.base_url)
        if args.mode == "live"
        else MockEvalAdapter()
    )

    metrics = run_evaluation(
        mode=args.mode,
        adapter=adapter,
        intents=selected,
        output_dir=output_dir,
        delay_seconds=args.delay,
        resume_dir=resume_dir,
    )
    print(f"Evaluation finished ({args.mode} mode). Results written to: {output_dir}")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
