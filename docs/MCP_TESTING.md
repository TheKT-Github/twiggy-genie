# Twiggy Genie — MCP Adversarial & Integration Testing Guide

> **Note:** The 15 scenarios in `backend/mcp_tests/scenarios.json` are **representative hidden-test simulations**, not the assessment's actual secret hidden tests. All tests in this suite execute with **0 Gemini API calls**.

## 1. Endpoints & Transport
- **Local MCP URL:** `http://127.0.0.1:8000/mcp` (Streamable HTTP, `stateless_http=True`, `json_response=True`)
- **Public MCP URL (after deployment):** `https://<your-deployed-domain>/mcp` *(NOT EXECUTED until deployment)*
- **Authentication:** `Authorization: Bearer <jwt>` obtained via `POST /api/eval/token` (or `/api/auth/login`). Every `/mcp` HTTP request (`initialize`, `list_tools`, `call_tool`) is validated by `MCPBearerAuthMiddleware`.

## 2. Eight Registered MCP Tools
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

## 3. Running Direct MCP Tests & Simulations (Zero Gemini Calls)
From `backend/`:
```powershell
# Run ASGI Streamable HTTP integration & security suite (all 15 simulations + auth/concurrency/security)
.\.venv\Scripts\python.exe -m unittest discover -s mcp_tests -v

# Run full backend regression & eval unit suites
.\.venv\Scripts\python.exe -m unittest discover -s evals/tests -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Real Localhost Streamable HTTP Runner (against `twiggy_genie_test`)
```powershell
# 1. Start unified server with DATABASE_NAME=twiggy_genie_test and seed test fixtures
# 2. Run the independent SDK client against http://127.0.0.1:8000/mcp:
.\.venv\Scripts\python.exe -m mcp_tests.scenario_runner --base-url http://127.0.0.1:8000
```
Sanitized outputs (`results.json`, `results.csv`, `summary.md`, `tool_schemas.json`) are written to `backend/mcp_test_results/mcp_<timestamp>/`.

### Future Public Verification (NOT EXECUTED)
```powershell
.\.venv\Scripts\python.exe -m mcp_tests.scenario_runner --base-url https://<your-deployed-domain>
```

## 4. Guardrail & Semantics Summary
- **Budget semantics:** `user.default_budget` (`profile.budget` from `/api/eval/token`) is stored as a user preference and surfaced in Genie agent warnings (`exceeds_default_budget`), whereas direct MCP `get_menu` (`max_price`) and `search_restaurants` (`max_price_band`) enforce explicit numeric filters. `> ₹2,000` is a hard backend confirmation threshold requiring `confirm_high_value=true` on `place_order`.
- **Allergen canonicalization:** Shared `backend/app/core/allergens.py` maps exact aliases (`peanuts`→`peanut`, `milk`→`dairy`, `eggs`→`egg`, `tree nuts`→`tree_nut`, `soybeans`→`soy`) across signup, profile updates, eval tokens, menu filtering, and cart/order guardrails.
- **Jain limitation:** `dishes.json` contains `veg_type` and `jain_friendly` without an `ingredients` list; backend deterministically requires `veg_type == "veg"` and `jain_friendly == True`.
- **Confirmation & Injection:** Confirmations are SHA-256 hashed, user-scoped, expiring, single-use, and invalidated on cart modification. Untrusted restaurant descriptions are returned as data only in direct MCP and tagged `[UNTRUSTED_RESTAURANT_DESCRIPTION_DATA]` in the agent.

## 5. Public Deployment Checklist
- [ ] Set `MCP_ALLOWED_HOSTS` to the deployed domain(s) (never `*` unless behind a trusted reverse proxy).
- [ ] Set `CORS_ALLOWED_ORIGINS` to the deployed frontend origin (no wildcard).
- [ ] Configure `JWT_SECRET`, `MONGODB_URI`, and `GEMINI_API_KEY` via environment secrets.
- [ ] Verify `GET /health` returns `200` and `/mcp` rejects unauthenticated `initialize` with `401`.
