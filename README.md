# Twiggy Genie

AI-powered food discovery, cart management, and order lifecycle backend built with **FastAPI**, **MongoDB (PyMongo)**, and the **official Python MCP SDK (`mcp==2.4.0`)**.

---

## Architecture Overview

- **Commerce API (`backend/app/`)**:
  - **Auth & Profiles:** Argon2 password hashing (`pwdlib`), `HS256` JWT authentication (`PyJWT`), and allowlisted profile updates.
  - **Restaurants & Menus:** MongoDB-backed search (`city`, `cuisine`, `veg_only`, `min_rating`, `max_price_band`, `is_open`) and menu filtering (`veg_type`, `jain_friendly`, `max_price`, `exclude_allergens`, `spice_level`).
  - **Cart & Guardrails:** User-scoped carts enforcing single-restaurant carts, open restaurants, dietary rules (`veg`, `jain`, `eggetarian`, `nonveg`), normalized allergen exclusions, and backend price snapshots.
  - **Orders & Confirmations:** Preview (`POST /api/orders/preview`) issues a single-use cryptographic `confirmation_id` (stored as a SHA-256 hash in MongoDB), estimates ETA (`prep_minutes` + Haversine travel time at `25 km/h`), and enforces explicit `confirm_high_value=true` above ₹2,000.
- **Remote MCP Server (`backend/app/mcp/`)**:
  - Built on `mcp.server.mcpserver.MCPServer` with **Streamable HTTP transport** at `/mcp`.
  - Protected by `MCPBearerAuthMiddleware`, which validates `Authorization: Bearer <token>` on every HTTP request (`initialize`, `tools/list`, `tools/call`) and binds the authenticated user and database to per-request `ContextVar`s.
  - All eight MCP tools delegate directly to the Commerce API services—no duplicated business logic or separate database.
- **Genie AI Agent (`backend/app/agent/`)**:
  - Powered by the official **`google-genai`** Python SDK (`GeminiClient`) and connected to `/mcp` over Streamable HTTP (`TwiggyMCPClient`).
  - Dynamically discovers all 8 MCP tool schemas, normalizes Pydantic JSON Schemas for Gemini `FunctionDeclaration`s, and executes multi-turn tool-calling loops.
  - Persists user-owned multi-turn conversations and `pending_confirmation` state in MongoDB (`conversations` collection).
  - Enforces backend guardrails: preview-before-place (never allowing `preview_order` and `place_order` in the same turn), explicit affirmative confirmation, `default_budget` warnings, `> ₹2,000` explicit high-value confirmation, and untrusted-data tagging for restaurant/menu descriptions.

---

## Local Setup & Startup

### 1. Environment Configuration
Copy `backend/.env.example` to `backend/.env` and set your local values:
```powershell
Copy-Item backend\.env.example backend\.env
```

Optional Gemini & Agent environment variables:
- `GEMINI_API_KEY` — Google Gemini API key (required for live Gemini calls)
- `GEMINI_MODEL` (default `gemini-3.5-flash-lite`)
- `GEMINI_TIMEOUT_SECONDS` (default `30.0`)
- `MCP_SERVER_URL` (default `http://127.0.0.1:8000/mcp` for unified FastAPI; set to `http://127.0.0.1:8001/mcp` if using standalone `app.mcp.run`)

Optional MCP environment variables:
- `MCP_HOST` (default `127.0.0.1`)
- `MCP_PORT` (default `8001`)
- `MCP_PATH` (default `/mcp`)
- `MCP_ALLOWED_HOSTS` (comma-separated allowed `Host` headers for remote deployment; use `*` only behind a trusted reverse proxy)

### 2. Run the Unified API + MCP Server
From `backend/`:
```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```
- REST API: `http://127.0.0.1:8000/docs`
- MCP endpoint: `http://127.0.0.1:8000/mcp`

### 3. Run the Standalone MCP Server
From `backend/`:
```powershell
.\.venv\Scripts\python.exe -m app.mcp.run
```
- Standalone MCP endpoint: `http://127.0.0.1:8001/mcp` (configured via `MCP_HOST`, `MCP_PORT`, `MCP_PATH`).

---

## Authentication & Obtaining a Test Token

Every `/mcp` request requires an `Authorization: Bearer <token>` header.

To obtain a fresh evaluation user token from `POST /api/eval/token`:
```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/eval/token" `
  -ContentType "application/json" `
  -Body '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```
Response:
```json
{
  "token": "<jwt-bearer-token>"
}
```

---

## MCP Tools (8 Registered Tools)

| Tool | Description |
| :--- | :--- |
| `search_restaurants` | Search restaurants by `city` and optional `cuisine`, `veg_only`, `max_price_band`, `min_rating`, `max_eta_minutes`, and `is_open` (uses structured DB fields, never untrusted descriptions). |
| `get_menu` | Retrieve dishes for a `restaurant_id` with optional `veg_type`, `jain_friendly`, `max_price`, `exclude_allergens`, and `spice_level` filters. |
| `add_to_cart` | Add a dish by `dish_id` and `quantity` to the authenticated user's cart, enforcing open restaurant, single-restaurant, diet, and allergen guardrails. |
| `view_cart` | Return the authenticated user's cart with quantities, unit price snapshots, restaurant info, and backend-calculated subtotal. |
| `preview_order` | Validate the cart, calculate subtotal, delivery fee, total, and ETA estimate, and issue a single-use `confirmation_id` without placing an order. |
| `place_order` | Atomically consume a valid, unexpired `confirmation_id` and place the order. Requires `confirm_high_value=true` when total exceeds ₹2,000. |
| `track_order` | Return a specific order by `order_id` or list all orders belonging to the authenticated user. |
| `cancel_order` | Cancel an order owned by the authenticated user if it is still in `PLACED`, `ACCEPTED`, or `PREPARING`. |

---

## Example MCP Client Connection (Python)

```python
import asyncio
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

TOKEN = "<jwt-bearer-token>"

async def main() -> None:
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {TOKEN}"}
    ) as http_client:
        async with streamable_http_client(
            "http://127.0.0.1:8000/mcp",
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([t.name for t in tools.tools])

asyncio.run(main())
```

---

## Genie AI Agent Endpoints & Confirmation Workflow

All agent endpoints require `Authorization: Bearer <token>` and isolate conversations to the authenticated user:

- `POST /api/agent/chat` — Send `{ "message": "...", "conversation_id": "...", "stream": false }`. Set `stream: true` (or `Accept: text/event-stream`) for real-time `asyncio.Queue`-backed SSE events yielded as they occur (`tool_start` before each MCP call, `tool_result` immediately after, `message`, `done`, and `error`).
- `GET /api/agent/conversations` — List the authenticated user's conversations.
- `GET /api/agent/conversations/{conversation_id}` — Retrieve full message history, tool events, and active `pending_confirmation` state.

### Multi-Turn Confirmation Workflow
1. **Discovery & Cart:** Genie calls `search_restaurants`, `get_menu`, `add_to_cart`, and `view_cart` via MCP. Dietary, allergen, closed-restaurant, and single-restaurant rules are enforced by the backend.
2. **Preview:** Genie calls `preview_order` and presents restaurant name, items, quantities, subtotal, delivery fee, total, and ETA estimate (plus warnings if total exceeds `default_budget` or ₹2,000). `place_order` is blocked in the same turn.
3. **Explicit Confirmation:** Only after the user replies with an explicit affirmative confirmation in a subsequent turn does the backend allow `place_order` (injecting `confirm_high_value=true` when `total > 2000` and clearing `pending_confirmation`).

---

## Running Tests

All tests run against the isolated `twiggy_genie_test` database and never modify `twiggy_genie`.

From `backend/`:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Latest verified test run: **24 tests passed** (`CommercePhase1Tests`: 7, `OrdersPhase2Tests`: 8, `MCPServerTests`: 4, `GenieAgentTests`: 5).
