# Twiggy Genie

Twiggy Genie is an AI-powered food-ordering assistant that combines a conversational **Gemini** agent with a **FastAPI** commerce backend, **MongoDB Atlas**, a **React + Vite** frontend, and a remotely accessible **Streamable HTTP MCP server** exposing eight authenticated commerce tools. It supports **English and Hinglish** (Roman-script Hindi-English) ordering, dietary preferences, allergen and budget guardrails, explicit order confirmation, cross-order preference memory, and simulated live order tracking.

---

## Live Application

| Component | URL |
| :--- | :--- |
| **Live Frontend (Vercel)** | https://twiggy-genie-woad-seven.vercel.app |
| **Production Backend (Render)** | https://twiggy-genie-7xk2.onrender.com |
| **Health Endpoint** | https://twiggy-genie-7xk2.onrender.com/health |
| **Remote MCP Endpoint** | https://twiggy-genie-7xk2.onrender.com/mcp |
| **GitHub Repository** | https://github.com/TheKT-Github/twiggy-genie |

> Authenticated MCP requests require `Authorization: Bearer <jwt>`. Never publish real tokens or secrets.

---

## Key Features & Implementation Status

| Feature | Status | Notes |
| :--- | :--- | :--- |
| User signup & login (`Argon2` + `HS256` JWT) | Implemented and tested | User-scoped carts, orders, and conversations |
| User profile (city, diet, allergens, default budget, address) | Implemented and tested | Immediate sync with backend guardrails |
| Restaurant discovery & menu retrieval | Implemented and tested | 6 cities, 120 restaurants, 3,000 dishes |
| English & Hinglish natural-language ordering | Implemented and live tested | Roman-script Hinglish + English replies |
| Dietary guardrails (`veg`, `jain`, `eggetarian`, `nonveg`) | Implemented and tested | Backend-authoritative; Jain uses `jain_friendly` flag |
| Allergen canonicalization & exclusions | Implemented and tested | Maps aliases (`peanuts`→`peanut`, `milk`→`dairy`, etc.) |
| Budget guardrails (`default_budget` vs hard `max_total`) | Implemented and tested | Delivery-fee-inclusive hard cap enforcement |
| Cart management & single-restaurant rule | Implemented and tested | Server-authoritative prices and quantities |
| Order preview & single-use confirmation ID | Implemented and tested | SHA-256 hashed, expiring, cart-snapshot-bound |
| Explicit & contextual Hinglish confirmation | Implemented and live tested | Atomic `contextual_confirm_open` window |
| High-value confirmation (`> ₹2,000`) | Implemented and tested | Blocks generic short replies; requires `confirm_high_value=true` |
| Remote MCP server (Streamable HTTP, 8 tools) | Implemented and live tested | Verified against Render HTTPS endpoint |
| Simulated order lifecycle & live tracking (SSE) | Implemented and live tested | `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` |
| Cross-order preference memory | Implemented and tested | Bounded, user-scoped, non-cancelled history |
| Streaming tool trace in UI | Implemented and tested | Real-time `tool_start`/`tool_result` SSE; assistant text emitted as completed `message` event |
| Responsive React UI (desktop & mobile) | Implemented and tested | Dark food-first AuthPage & WelcomeHero with 6 local assets |
| Real payments / UPI | Not implemented | Simulated commerce only |
| Real restaurant dispatch / courier GPS | Not implemented | Simulated order progression only |
| Voice ordering / group ordering | Not implemented | Out of scope for assessment |
| Additional languages beyond English/Hinglish | Planned | Not implemented |
| Official hidden evaluation | Results unavailable | External assessment harness |

---

## Technology Stack

- **Frontend:** React `^18.3.1`, Vite `^5.4.14`, JavaScript, CSS, `lucide-react` `^0.468.0` (deployed on **Vercel**)
- **Backend:** FastAPI `0.168.4`, Uvicorn `0.58.0`, Pydantic `2.14.4` (deployed on **Render**, Python `3.12.8`; local dev `.venv` Python `3.14.2`)
- **Database:** MongoDB / **MongoDB Atlas** (`pymongo==4.20.3`, `dnspython==2.9.2`, `certifi==2026.11.20`)
- **AI Agent:** Google **Gemini** (`gemini-3.5-flash-lite`) via official `google-genai==3.12.0` SDK
- **MCP Server & Client:** Official Python MCP SDK (`mcp==2.4.0`), Streamable HTTP transport (`stateless_http=True`, `json_response=True`)
- **Auth & Security:** Argon2 (`pwdlib==0.4.2`, `argon2-cffi==25.1.0`), `PyJWT==2.15.1` (`HS256`)
- **Streaming:** Server-Sent Events (SSE) for chat tool activity and live order tracking
- **Tooling versions verified locally:** Node.js `v20.15.0`, npm `10.8.2`

---

## Project Structure

```text
twiggy-genie/
├── README.md
├── ARCHITECTURE.md
├── .gitignore
├── docs/
│   ├── DECISIONS.md
│   ├── EVALUATION.md
│   └── MCP_TESTING.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── core/          # config, database, security, allergens
│   │   ├── models/        # Pydantic schemas (user, restaurant, cart, order, agent)
│   │   ├── routes/        # auth, users, restaurants, cart, orders, agent, eval
│   │   ├── services/      # auth, restaurant, cart, order, simulator, preference memory
│   │   ├── mcp/           # server.py (8 tools), auth.py (Bearer middleware), run.py
│   │   └── agent/         # gemini_client, mcp_client, guardrails, orchestrator
│   ├── data/              # restaurants.json (120), dishes.json (3,000), intents.json (40), CSVs, README
│   ├── scripts/
│   │   └── import_dataset.py
│   ├── evals/             # run_eval.py, agent_client, intent_loader, metrics, outcome_checker, tests/
│   ├── mcp_tests/         # scenario_runner.py, scenarios.json, test_mcp_integration.py
│   └── tests/             # unit & integration suites (56 tests)
└── frontend/
    ├── .env.example
    ├── index.html
    ├── package.json
    ├── vite.config.js
    ├── public/assets/food/ # biryani.jpg, pizza.jpg, burger.jpg, indian.jpg, dessert.jpg, snacks.jpg
    ├── src/
    │   ├── App.jsx, main.jsx
    │   ├── api/           # client, auth, commerce, agent, conversations, orders, sse
    │   ├── context/       # AuthContext
    │   ├── pages/         # AuthPage, DashboardPage
    │   ├── components/    # auth, layout, chat, cart, orders, profile, conversations
    │   ├── utils/         # foodHelpers, conversationHelpers, orderStreamHelpers, profileHelpers, welcomeFoodAssets
    │   └── styles/index.css
    └── tests/             # Node test suites (20 tests)
```

---

## Prerequisites

- **Python** `3.11+` (Render uses `3.12.8`; local tested on `3.14.2`)
- **Node.js** `20+` and **npm** `10+`
- **MongoDB** (local `127.0.0.1:27017` or MongoDB Atlas cluster)
- **Google Gemini API key** (for live agent responses)
- **Git**

---

## Local Installation (Windows PowerShell)

```powershell
# 1. Clone repository
git clone https://github.com/TheKT-Github/twiggy-genie.git
cd twiggy-genie

# 2. Backend virtual environment & dependencies
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Configure backend environment (fill in your own local values)
Copy-Item .env.example .env

# 4. Import supplied dataset (idempotent; preserves original IDs)
.\.venv\Scripts\python.exe scripts\import_dataset.py

# 5. Start unified FastAPI + MCP server
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
# 6. Install frontend dependencies & configure env
cd twiggy-genie\frontend
npm install
Copy-Item .env.example .env

# 7. Start Vite dev server
npm run dev
```

Open `http://localhost:5173`. API docs are available at `http://127.0.0.1:8000/docs`, health at `http://127.0.0.1:8000/health`, and MCP at `http://127.0.0.1:8000/mcp`.

*(Standalone MCP runner is also available via `.\.venv\Scripts\python.exe -m app.mcp.run`, defaulting to `http://127.0.0.1:8001/mcp`.)*

---

## Environment Variables

Templates are provided in [backend/.env.example](backend/.env.example) and [frontend/.env.example](frontend/.env.example). Never commit real `.env` files or secrets.

### Backend (`backend/.env` or Render Environment)

| Variable | Required | Default / Example | Purpose |
| :--- | :--- | :--- | :--- |
| `MONGODB_URI` | Yes | `mongodb://127.0.0.1:27017` | MongoDB local or Atlas SRV URI |
| `DATABASE_NAME` | Yes | `twiggy_genie` (`twiggy_genie_prod` in prod) | Target MongoDB database |
| `JWT_SECRET` | Yes | `<random-32+-char-secret>` | HS256 JWT signing secret |
| `GEMINI_API_KEY` | Yes | `<your-gemini-api-key>` | Google Gemini API key |
| `MCP_SERVER_URL` | Prod required | `http://127.0.0.1:8000/mcp` | Streamable HTTP MCP URL used by Genie |
| `MCP_ALLOWED_HOSTS` | Prod required | `127.0.0.1:*,localhost:*,testserver,testserver:*` | Comma-separated allowed `Host` headers (no protocol) |
| `CORS_ALLOWED_ORIGINS` | Prod required | `http://127.0.0.1:5173,http://localhost:5173` | Explicit allowed browser origins |
| `GEMINI_MODEL` | Optional | `gemini-3.5-flash-lite` | Gemini model ID |
| `GEMINI_TIMEOUT_SECONDS` | Optional | `30.0` | Timeout per Gemini request |
| `JWT_EXPIRE_MINUTES` | Optional | `60` | JWT lifetime in minutes |
| `ORDER_SIMULATOR_ENABLED` | Optional | `true` | Enable background lifecycle simulator |
| `ORDER_SIMULATOR_STEP_SECONDS` | Optional | `5.0` (`10.0` in `.env.example`) | Seconds between simulated transitions |
| `ORDER_CONFIRMATION_TTL_SECONDS` | Optional | `600` | Pending confirmation expiry in seconds |
| `ORDER_HIGH_VALUE_THRESHOLD` | Optional | `2000` | INR threshold requiring `confirm_high_value=true` |
| `PREFERENCE_MEMORY_MAX_ORDERS` | Optional | `5` | Max recent non-cancelled orders in memory |
| `MCP_PATH` | Optional | `/mcp` | HTTP path for MCP endpoint |
| `PYTHON_VERSION` | Render | `3.12.8` | Pins Linux Python runtime on Render |

### Frontend (`frontend/.env` or Vercel Environment)

| Variable | Required | Default / Example | Purpose |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | Prod required | Blank in dev (uses Vite proxy) | Backend origin (`https://twiggy-genie-7xk2.onrender.com`) |

---

## Dataset

The supplied dataset committed under `backend/data/` (`restaurants.json`, `dishes.json`, `intents.json`) contains:

- **6 cities:** Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai
- **120 restaurants:** 20 per city (111 open, 9 closed)
- **3,000 dishes:** 500 per city (25 per restaurant)
- **40 sample intents:** `backend/data/intents.json`

Unsupported cities (such as Varanasi) are outside the provided dataset; Genie honestly informs the user and lists the six supported cities.

---

## Authentication & Evaluation Token

- Passwords are hashed with **Argon2** (`pwdlib`).
- Authenticated routes and `/mcp` require `Authorization: Bearer <jwt>`.
- Data access (carts, orders, conversations, tracking streams) is strictly scoped to the JWT subject (`user_id`).

To issue a fresh disposable evaluation user and JWT:

```powershell
Invoke-RestMethod -Method Post -Uri "https://twiggy-genie-7xk2.onrender.com/api/eval/token" `
  -ContentType "application/json" `
  -Body '{"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}'
```

Response:

```json
{
  "token": "<jwt-bearer-token>"
}
```

---

## MCP Tools (Exactly 8 Registered Tools)

| Tool | Purpose | Key Arguments | Validation / Notes |
| :--- | :--- | :--- | :--- |
| `search_restaurants` | Search restaurants by city and filters | `city` (req), `cuisine`, `veg_only`, `max_price_band`, `min_rating`, `max_eta_minutes`, `is_open=true` | Structured DB fields; Haversine + 15 min baseline prep ETA estimate |
| `get_menu` | Retrieve filtered restaurant menu | `restaurant_id` (req), `veg_type`, `jain_friendly`, `max_price`, `exclude_allergens`, `spice_level` | Canonicalized allergen exclusion; `404` on unknown ID |
| `add_to_cart` | Add dish to user cart | `dish_id` (req), `quantity=1` | Open restaurant, single-restaurant cart, diet/Jain/allergen checks |
| `view_cart` | Inspect user's current cart | none | User-scoped quantities, unit price snapshots, subtotal |
| `preview_order` | Validate cart & issue confirmation ID | `delivery_lat`, `delivery_lng`, `max_total` | Delivery-inclusive `max_total` check; SHA-256 hashed single-use `confirmation_id` |
| `place_order` | Place simulated order atomically | `confirmation_id` (req), `confirm_high_value`, `max_total` | Ownership, expiry, single-use, cart snapshot, `> ₹2,000` gate |
| `track_order` | Track one order or list user orders | `order_id` (opt) | Strictly user-scoped (`404` on other users' orders) |
| `cancel_order` | Cancel an eligible order | `order_id` (req), `reason` | Allowed only in `PLACED`, `ACCEPTED`, or `PREPARING` |

---

## Example Conversation (Verified Production Hinglish Flow)

```text
User: Urban Junction 109 se ek Pav Bhaji (Special) (D2710) cart mein add kar do.
Genie: Adds the requested dish and shows an order preview (₹138 subtotal + ₹36 delivery = ₹174 total, ETA ~31 min) and asks for confirmation.

User: Haan, order kar do.
Genie: Calls place_order directly using the active server-side preview confirmation, creates the simulated order, and shares status & tracking details.
```

*(Exact assistant wording varies across runs.)*

---

## Order Confirmation & Simulated Tracking

1. **Add & Preview:** `preview_order` validates the cart, calculates subtotal, delivery fee (`0` if subtotal ≥ `₹500`, else `min(80, 20 + round(distance_km * 5))`), total, and ETA estimate, and issues a single-use cryptographic `confirmation_id` (stored only as a SHA-256 hash).
2. **Confirm:** `preview_order` and `place_order` cannot run in the same unconfirmed turn. Orders `> ₹2,000` require explicit confirmation (short replies like `Haan` / `Kar do` are blocked) and `confirm_high_value=true`.
3. **Contextual Hinglish Window:** An atomic `contextual_confirm_open` flag allows short affirmations (`Haan`, `Haan ji`, `Kar do`, `Haan, kar do`) **only** immediately after a successful `preview_order` + placement question; any failed, cancelled, rejected, or unrelated intervening turn closes the window.
4. **Place:** `place_order` atomically consumes the confirmation ID, verifies expiry, ownership, cart snapshot, and `max_total`, creates the order, and clears the cart.
5. **Simulated Lifecycle (SSE):** `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (configurable `ORDER_SIMULATOR_STEP_SECONDS`; default `5.0s`). Streamed via authenticated `GET /api/orders/{order_id}/stream`.

> **Simulation notice:** All orders, payments, and delivery progressions are simulated. No real restaurant dispatch, payment gateway, or courier GPS is used.

---

## Guardrails

- **Deterministic backend enforcement:** Diet (`veg`, `jain`, `eggetarian`), canonicalized allergen blocking, closed-restaurant & single-restaurant cart checks, server-authoritative pricing, delivery-inclusive `max_total` enforcement, `> ₹2,000` high-value gate, SHA-256 single-use expiring confirmations, cart snapshot validation, same-turn preview/place blocking, atomic `contextual_confirm_open` window, per-turn failed-call loop prevention, identity-override key stripping (`UNTRUSTED_IDENTITY_OVERRIDE_KEYS`), and user-scoped MongoDB queries.
- **Agent-level controls (Gemini system instructions):** Untrusted-data tagging (`[UNTRUSTED_RESTAURANT_DESCRIPTION_DATA]`, `[UNTRUSTED_ORDER_HISTORY_DATA]`), clarifying questions on ambiguity, concise summaries, and Hinglish/English response alignment.

*(Prompt-injection defense is layered but not mathematically perfect on LLM-generated prose; deterministic backend checks prevent unauthorized state mutations.)*

---

## Testing & Verification

### Automated Test Suites (Offline / Isolated `twiggy_genie_test`)

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v         # 56/56 passed
.\.venv\Scripts\python.exe -m unittest discover -s mcp_tests -v     # 4/4 passed (incl. 15 hidden-sim & 10 budget-trap cases)
.\.venv\Scripts\python.exe -m unittest discover -s evals/tests -v   # 8/8 passed
```

From `frontend/`:

```powershell
node --test tests/foodHelpers.test.mjs tests/orderStream.test.mjs tests/profileAndConversations.test.mjs tests/sse.test.mjs tests/uiPolish.test.mjs tests/welcomeLanding.test.mjs  # 20/20 passed
npm run build  # Vite production build passed
```

### Live Production Verification Summary

- **Phase 9E & 9E.1 (Render + Atlas + Remote MCP):** `/health` `200`, unauthenticated `/mcp` `401`, authenticated Streamable HTTP `initialize` passed, all 8 tools discovered, all **120 restaurants** and **3,000 dishes** verified across all 6 cities with `0` duplicates and `0` orphans.
- **Phase 10B / 10B.1 / 10B.2 (Live Gemini & Hinglish):** Verified contextless `Haan` safety (`0` orders), negative confirmation (`Nahi, abhi order mat karo.` → `0` orders), direct MCP placement + confirmation reuse rejection + cross-user `404`, and final live 3-turn Hinglish flow (`add_to_cart` → `preview_order` → `"Haan, order kar do."` calling `place_order` directly, creating 1 order `₹174` matching preview, verified `PLACED → ACCEPTED` tracking transition).

---

## Evaluation

See [docs/EVALUATION.md](docs/EVALUATION.md) for details.

- **Dataset:** `40` authored sample intents in `backend/data/intents.json`.
- **Runner:** `backend/evals/run_eval.py` supports deterministic `mock` mode (0 Gemini calls) and `--confirm-live` `live` mode with `--base-url`, `--limit`, `--range`, `--delay`, and `--resume`.
- **Metrics implemented:** Task success rate, constraint violations, average tool calls, end-to-end latency, Gemini token usage (`prompt_tokens`, `output_tokens`, `total_tokens`, `cached_tokens`), and cost (`NOT MEASURED` unless provider pricing is configured).
- **Status:** Mock evaluation and 8 runner unit tests pass; the full 25+ live Gemini evaluation run has **not** been executed against production due to free-tier Gemini rate limits. No hidden-test scores are claimed.

---

## Known Limitations & Future Improvements

**Known limitations:**
- Simulated commerce, payments, and delivery tracking (no real payment gateway, restaurant dispatch, or courier GPS).
- Dataset covers 6 cities only (120 restaurants, 3,000 dishes); Jain filtering relies on the dataset's `jain_friendly` boolean without ingredient-level lists.
- Gemini free-tier latency and HTTP `429` rate limits during rapid multi-turn searches.
- Render Free tier sleeps after inactivity (~30–45s cold start).
- Assistant chat text streams as a completed `message` event (tool activity streams in real time).
- `max_eta_minutes` filtering is exposed on MCP `search_restaurants`, not on REST `GET /api/restaurants`.
- Live 25+ intent evaluation and official hidden evaluation results are not included.

**Future improvements:**
- Expanded live evaluation coverage across all 40 intents with paid-tier quota.
- Additional regional language support and token-by-token text streaming.
- Enhanced observability, structured metrics, and real payment/dispatch integrations.

---

## AI Usage Disclosure

This project was developed with AI-assisted tooling:
- **Google Antigravity** assisted with implementation, debugging, automated/browser testing, and documentation workflows.
- **Cursor** assisted with backend development.
- **ChatGPT** assisted with planning, architecture/security review, debugging guidance, and prompt preparation.
- **Google Gemini** (`gemini-3.5-flash-lite`) powers the runtime conversational agent.
- The developer guided the implementation, reviewed generated code and implementation reports, tested key workflows, verified selected production integrations, and made architectural, deployment, and submission decisions.

---

## Troubleshooting

- **Slow first request / timeout:** Render Free tier sleeps when idle; hit `/health` first (~30–45s wake).
- **`421 Invalid Host header` on `/mcp`:** Ensure `MCP_ALLOWED_HOSTS` includes the exact deployed hostname (e.g., `twiggy-genie-7xk2.onrender.com,twiggy-genie-7xk2.onrender.com:*`).
- **`503` on `/health`:** Check `MONGODB_URI` formatting (no quotes, URL-encoded password) and ensure Atlas Network Access allows `0.0.0.0/0`.
- **CORS errors in browser:** Add the exact frontend origin (e.g., `https://twiggy-genie-woad-seven.vercel.app`) to `CORS_ALLOWED_ORIGINS` on Render.
- **Gemini `429` errors:** Free-tier rate limit; space requests apart or avoid broad exploratory multi-menu prompts.
