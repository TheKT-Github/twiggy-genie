# Twiggy Genie — Architecture

This document describes the actual implemented architecture of Twiggy Genie as verified against the repository source code (`main`).

---

## 1. Architecture Overview

Twiggy Genie separates conversational reasoning, protocol transport, commerce rules, and persistence into clear layers:

- **React + Vite Frontend (`frontend/`):** Auth flows (`AuthPage`), empty-chat food-first landing (`WelcomeHero`, `CravingCards`), streaming chat & tool activity UI (`ChatPanel`, `ToolActivityList`), interactive restaurant/menu/preview/status cards, live cart (`CartPanel`), profile modal, conversation history, and live order tracking (`OrdersPanel`, `OrderStatusTimeline`).
- **FastAPI Backend (`backend/app/`):** REST endpoints (`/api/auth`, `/api/users`, `/api/restaurants`, `/api/cart`, `/api/orders`, `/api/agent`, `/api/eval/token`), CORS middleware, `/health` MongoDB ping, and lifespan management.
- **Authentication Layer (`app/core/security.py`, `app/mcp/auth.py`):** Argon2 password hashing (`pwdlib`), `HS256` JWT issuance/validation (`PyJWT`), and `MCPBearerAuthMiddleware` binding user and DB to per-request `ContextVar`s.
- **Gemini Agent & Guardrails (`app/agent/`):** Official `google-genai` SDK wrapper (`GeminiClient`), MCP JSON Schema normalizer, multi-turn orchestrator (`_execute_chat_turn`, `stream_chat_turn`), deterministic confirmation/budget/injection guardrails (`guardrails.py`), and `TwiggyMCPClient`.
- **Remote MCP Server (`app/mcp/server.py`):** Official `mcp==2.4.0` `MCPServer` mounted at `/mcp` over **Streamable HTTP** (`stateless_http=True`, `json_response=True`) registering exactly eight tools.
- **Commerce Services (`app/services/`):** Shared business logic used by both REST routes and MCP tools (`auth_service`, `restaurant_service`, `cart_service`, `order_service`, `preference_memory_service`).
- **MongoDB Atlas (`twiggy_genie_prod`):** Persistent storage for users, restaurants, dishes, carts, order confirmations, orders, and conversations.
- **Order Simulator (`app/services/order_simulator.py`):** Single-process `asyncio` background task started in FastAPI `lifespan` that transitions due non-cancelled orders through the five-stage lifecycle.

```mermaid
flowchart TD
    U["User (Browser)"] --> F["React + Vite Frontend (Vercel)"]
    F -->|"HTTPS REST / SSE (Bearer JWT)"| B["FastAPI Backend (Render)"]
    B --> A["JWT Auth Middleware"]
    B --> G["Gemini Agent Orchestrator"]
    G --> R["Deterministic Guardrails"]
    G --> PM["Preference Memory Service"]
    G --> C["TwiggyMCPClient (httpx2)"]
    C -->|"Streamable HTTP + Bearer JWT (/mcp)"| M["Remote MCP Server (8 Tools)"]
    M --> S["Commerce Services"]
    B --> S
    S --> D[("MongoDB Atlas (twiggy_genie_prod)")]
    O["Order Simulator (asyncio lifespan)"] --> D
    S -->|"SSE status / heartbeat / done"| F
```

*(Neither the frontend nor Gemini accesses MongoDB directly. All agent commerce actions flow through authenticated MCP tool calls.)*

---

## 2. Request Lifecycle (Chat & Tool Execution)

1. User sends an English or Hinglish message from `ChatPanel`.
2. Frontend calls `POST /api/agent/chat` with `Authorization: Bearer <jwt>` and `stream: true`.
3. FastAPI validates the JWT and resolves the authoritative `user` document from MongoDB.
4. `_execute_chat_turn()` loads the user-owned conversation (`conversation_id`, `user_id`), parses unexpired `pending_confirmation`, extracts any explicit hard budget (`extract_explicit_budget`), builds bounded `preference_memory` (up to 5 non-cancelled orders), and **atomically closes** `contextual_confirm_open` via `find_one_and_update` before calling Gemini or MCP.
5. `TwiggyMCPClient` opens an authenticated Streamable HTTP session to `MCP_SERVER_URL`, discovers the 8 tool schemas, and normalizes Pydantic JSON Schemas for Gemini `FunctionDeclaration`s.
6. Up to `MAX_TOOL_ROUNDS = 8` rounds execute:
   - Gemini returns text or tool calls (preserving raw thought-signature parts).
   - `sanitize_tool_arguments()` strips identity/profile/confirmation override keys.
   - `tool_start` SSE event emits immediately.
   - For `place_order`, `validate_place_order_gate()` enforces all deterministic confirmation rules before MCP is invoked.
   - Per-turn failed-call cache blocks repeated identical failed tool calls (and equivalent over-budget `preview_order` retries).
   - MCP executes the tool and `sanitize_untrusted_tool_output()` + `wrap_untrusted_function_response()` wrap external data before returning it to Gemini.
   - `tool_result` SSE event emits immediately.
7. At turn end, `[user_msg_doc, assistant_msg_doc]` are appended atomically alongside `pending_confirmation`, `explicit_max_total`, and the next `contextual_confirm_open` state.
8. Completed `message` and `done` SSE events are emitted to the frontend.

---

## 3. MCP Architecture

- **SDK & Transport:** `mcp==2.4.0`, Streamable HTTP at `/mcp` (`stateless_http=True`, `json_response=True`, no trailing-slash redirect).
- **Host/Origin Protection:** `TransportSecuritySettings` validates `Host` headers against `MCP_ALLOWED_HOSTS` (preventing DNS rebinding).
- **Per-Request Auth:** `MCPBearerAuthMiddleware` validates `Authorization: Bearer <jwt>` on every `/mcp` HTTP request (`initialize`, `tools/list`, `tools/call`) and binds the resolved user and database into request-scoped `ContextVar`s (reset in `finally`).
- **Eight Registered Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Error Handling:** Expected `HTTPException` and `ValidationError` exceptions are raised as `ToolError` so meaningful budget, dietary, allergen, closed-restaurant, and confirmation messages survive to the agent and UI; unexpected internal exceptions fall through as generic `Error executing tool <name>`.

---

## 4. Authentication Architecture

- **Password hashing:** Argon2 via `pwdlib.PasswordHash((Argon2Hasher(),))`.
- **Tokens:** `HS256` JWTs signed with `JWT_SECRET`, requiring `sub` (valid MongoDB `ObjectId`), `iat`, and `exp` (`JWT_EXPIRE_MINUTES`, default `60`).
- **Ownership:** Every cart, order, confirmation, conversation, and tracking stream query filters by `user_id = str(user["_id"])` resolved from the verified JWT — never from client or tool arguments.
- **Evaluation tokens:** `POST /api/eval/token` creates a fresh isolated user document with the requested profile (`diet`, `allergens`, `city`, `budget`) and returns a standard Bearer JWT compatible with REST routes and `/mcp`.

---

## 5. Database Design (MongoDB Collections & Indexes)

| Collection | Purpose | Key Fields | Indexes |
| :--- | :--- | :--- | :--- |
| `restaurants` | Supplied restaurant catalog (120 docs) | `_id`/`id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` | `city`, `is_open`, `cuisine` |
| `dishes` | Supplied dish catalog (3,000 docs) | `_id`/`id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` | `restaurant_id`, `veg_type`, `jain_friendly`, `price`, `spice_level`, `allergens` |
| `users` | Registered & eval user profiles | `_id`, `name`, `email`, `password_hash`, `city`, `diet`, `allergens`, `default_budget`, `delivery_address` | `email` (unique) |
| `carts` | Active user shopping cart (1 restaurant/cart) | `user_id`, `restaurant_id`, `items[]` (`dish_id`, `quantity`, `unit_price`) | `user_id` (unique) |
| `order_confirmations` | Pending single-use preview confirmations | `confirmation_hash` (SHA-256), `user_id`, `status`, `cart_snapshot`, `total`, `max_total`, `expires_at` | `confirmation_hash` (unique), `user_id` |
| `orders` | Placed & simulated orders | `order_id`, `confirmation_hash`, `user_id`, `restaurant_id`, `items[]`, `subtotal`, `delivery_fee`, `total`, `eta_minutes`, `status`, `status_history[]`, `next_transition_at`, `delivered_at` | `order_id` (unique), `confirmation_hash` (unique), `user_id`, `(status, next_transition_at)` |
| `conversations` | Multi-turn Genie chat histories | `conversation_id`, `user_id`, `title`, `messages[]`, `pending_confirmation`, `explicit_max_total`, `contextual_confirm_open`, `updated_at` | `conversation_id` (unique), `(user_id, updated_at desc)` |

*(Confirmation expiry is enforced in application logic via `expires_at <= now`, not a MongoDB TTL index.)*

---

## 6. Order Confirmation Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant F as React Frontend
    participant A as Agent Orchestrator
    participant M as Remote MCP (/mcp)
    participant S as Commerce Service
    participant D as MongoDB Atlas

    U->>F: Request food (English / Hinglish)
    F->>A: POST /api/agent/chat (Bearer JWT)
    A->>M: add_to_cart(dish_id, qty)
    M->>S: Validate diet, allergen, open/single restaurant
    S->>D: Update user cart
    D-->>S: Cart saved
    S-->>M: Cart response
    M-->>A: Tool result
    A->>M: preview_order(max_total)
    M->>S: Compute subtotal, delivery fee, ETA, max_total
    S->>D: Store SHA-256 confirmation_hash (pending)
    S-->>A: Preview + confirmation_id
    A->>D: Save messages, pending_confirmation, contextual_confirm_open=true
    A-->>F: Show summary & ask confirmation
    U->>F: "Haan, order kar do" (or contextual "Haan")
    F->>A: POST /api/agent/chat
    A->>D: Atomically set contextual_confirm_open=false (pre-value captured)
    A->>A: validate_place_order_gate() + inject server confirmation_id
    A->>M: place_order(confirmation_id, max_total, confirm_high_value)
    M->>S: Revalidate ownership, expiry, single-use, cart snapshot, budget
    S->>D: Atomic consume + insert order + clear cart
    D-->>S: Order created (PLACED)
    S-->>A: Order response
    A-->>F: Order confirmation & tracking card
```

- **Same-turn block:** `preview_order` and `place_order` cannot run in the same unconfirmed turn.
- **High-value (`> ₹2,000`):** Blocks generic short confirmations; requires explicit confirmation + `confirm_high_value=true`.
- **Failed / cancelled / unrelated intervening turns:** Close `contextual_confirm_open` before Gemini runs, blocking stale short `"Haan"` while keeping `pending_confirmation` for explicit confirmations.
- **Single-use & cart snapshot:** `order_service.place_order()` attempts a MongoDB transaction and falls back to an atomic `find_one_and_update` claim with rollback safety.

---

## 7. Guardrail Architecture

| Layer | Enforced Controls |
| :--- | :--- |
| **Deterministic backend (authoritative)** | Argon2/JWT auth, user-scoped DB queries, diet/Jain/egg checks, canonicalized allergen blocking (`core/allergens.py`), closed-restaurant & single-restaurant cart checks, server pricing, delivery-inclusive `max_total`, `> ₹2,000` high-value gate, SHA-256 single-use expiring confirmation IDs, cart snapshot match, same-turn placement block, atomic `contextual_confirm_open` window, identity-override key stripping, per-turn failed-call cache |
| **Agent-level (Gemini instructions)** | Untrusted-data provenance framing (`[UNTRUSTED_RESTAURANT_DESCRIPTION_DATA]`, `[UNTRUSTED_ORDER_HISTORY_DATA]`), clarifying questions on ambiguity, direct `place_order` when active preview is confirmed, concise card-friendly responses, English/Hinglish matching |

---

## 8. User Preference & Memory Architecture

- **Profile:** Stores `city`, `diet`, `allergens`, `default_budget`, and `delivery_address` per user; editable in `ProfileModal`.
- **Preference Memory (`preference_memory_service.py`):** Queries up to `PREFERENCE_MEMORY_MAX_ORDERS` (default `5`) recent non-cancelled user-scoped orders, filters items against **current** diet and canonicalized allergens, sanitizes untrusted labels, and attaches bounded factual JSON to the system prompt with zero extra Gemini calls. Past orders never authorize a new order.

---

## 9. Live Order Tracking Architecture

- **Simulator (`order_simulator.py`):** Single-worker `asyncio` loop advances due non-cancelled orders: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, persisting a distinct UTC `at` timestamp in `status_history` at each step.
- **Streaming endpoint:** `GET /api/orders/{order_id}/stream` verifies JWT and ownership synchronously (`401`/`404`), sets `Cache-Control: no-cache, no-transform` and `X-Accel-Buffering: no`, polls MongoDB every `0.5s`, emits `status` on changes, emits `heartbeat` every `15s`, and emits `done` + closes on `DELIVERED`/`CANCELLED`.
- **Frontend (`orderStreamHelpers.js`, `OrdersPanel.jsx`):** Uses `fetch` + `ReadableStream` (Bearer auth), aborts cleanly on order switch/logout/unmount, prevents stale cross-order updates, formats timestamps with seconds (`HH:MM:SS`), labels active ETA as `(simulated tracking)`, and shows `Delivered at <time>` on completion.

---

## 10. Error Handling

- `401`: Missing/invalid/expired JWT on REST or `/mcp`.
- `404`: Missing resource or cross-user order/conversation access (no existence leak).
- `400` / `409` / `410`: Dietary/allergen/closed-restaurant/budget violations, single-restaurant conflicts, cart snapshot mismatches, reused confirmations, expired confirmations.
- `429` / `502`: Gemini rate limits and upstream provider errors surfaced cleanly without secrets.
- `503`: `/health` reports database connectivity loss (logs only `exception_type` and numeric `code`, never URIs or credentials).

---

## 11. Deployment Architecture

- **GitHub (`TheKT-Github/twiggy-genie`, `main`):** Triggers auto-deploys on Render and Vercel.
- **Frontend (Vercel):** Static Vite build (`dist/`) served from `https://twiggy-genie-woad-seven.vercel.app`, configured via `VITE_API_BASE_URL`.
- **Backend + MCP (Render Web Service, Python `3.12.8`, `--workers 1`):** Serves REST API, `/mcp`, SSE streams, and the single-process `OrderSimulator` at `https://twiggy-genie-7xk2.onrender.com`.
- **Database (MongoDB Atlas):** `twiggy_genie_prod` with `tlsCAFile=certifi.where()` and `10s` server-selection/connect timeouts.
- **External AI:** Google Gemini API (`gemini-3.5-flash-lite`).

---

## 12. Key Trade-offs & Security Limitations

- **FastAPI + MongoDB + MCP:** Asynchronous API serving, flexible document storage for menus/conversations/order histories, and clean separation between LLM tool-calling and commerce logic.
- **Single-worker simulator:** Simple, zero extra infra (no Redis/Celery), suited to assessment scale; sleeps on Render Free tier after inactivity.
- **SSE over WebSockets:** Lightweight unidirectional push matching browser `fetch` Bearer auth and proxy headers; assistant text currently emits as a completed `message` event rather than token-by-token.
- **Security caveats:** Prompt-injection protection combines untrusted-data framing with deterministic backend gates (the LLM itself is not immune to adversarial prose). Full 25+ intent live evaluation is constrained by Gemini free-tier rate limits. Simulated commerce involves no real payments, dispatch, or courier GPS.
