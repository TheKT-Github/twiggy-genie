# Twiggy Genie — Evaluation Guide (Phase 6A)

> **Status:** Runner implemented and verified in `mock` mode (0 Gemini calls). Live 25-intent evaluation results are **PENDING** execution in Phase 6B.

## 1. Setup & Prerequisites
- Dataset: `backend/data/intents.json` (40 sample user intents).
- Mock fixtures: `backend/evals/fixtures/mock_scenarios.json`.
- For `live` mode, ensure the unified FastAPI + MCP server (`http://127.0.0.1:8000`) and MongoDB (`twiggy_genie`) are running with `GEMINI_API_KEY` configured in `backend/.env`.

## 2. CLI Commands (PowerShell, from `backend/`)
```powershell
# Show CLI options
.\.venv\Scripts\python.exe -m evals.run_eval --help

# Zero-call deterministic mock evaluation
.\.venv\Scripts\python.exe -m evals.run_eval --mode mock --limit 25

# Live evaluation (requires explicit --confirm-live safety flag)
.\.venv\Scripts\python.exe -m evals.run_eval --mode live --confirm-live --limit 25 --delay 2.0

# Resume an interrupted evaluation from a previous result directory
.\.venv\Scripts\python.exe -m evals.run_eval --mode live --confirm-live --limit 25 --resume eval_results\<timestamp>
```

## 3. Output Files
Each run writes a timestamped folder `backend/eval_results/<mode>_<timestamp>/` containing:
- `results.json` (machine-readable full traces with secrets/tokens/confirmation IDs redacted)
- `results.csv` (per-intent summary)
- `summary.md` (human-readable metrics report)

## 4. Metric Definitions & Cost Limitations
- **Task Success Rate:** `passed / (passed + failed) * 100` (objectively evaluated tasks only; `NEEDS_REVIEW` and `API_ERROR` are reported separately).
- **Average Tool Calls:** Total MCP tool calls divided by attempted scenarios.
- **Latency:** Monotonic end-to-end wall time per scenario (average & median in ms).
- **Token Usage & Cost:** Token counts (`prompt_tokens`, `output_tokens`, `total_tokens`, `cached_tokens`) are captured from Gemini `usage_metadata` when available; otherwise reported as `NOT MEASURED`. Cost is reported as `NOT MEASURED` unless explicit provider pricing is configured.
