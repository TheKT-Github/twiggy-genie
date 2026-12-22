# Architecture & Design Decisions — Twiggy Genie (Commerce API Phase 1)

## 1. FastAPI + Pydantic
- **Why:** FastAPI provides automatic request/response validation via Pydantic v2, clean dependency injection (`Depends`) for authentication and database access, and built-in OpenAPI documentation (`/docs`, `/openapi.json`).
- **How applied:** All request payloads use `ConfigDict(extra="forbid")` where appropriate (such as profile updates and cart mutations) so unexpected or protected fields are rejected immediately with HTTP `422`.

## 2. MongoDB (PyMongo)
- **Why:** Restaurant menus, dish attributes (including variable-length `allergens` arrays), and user-scoped carts map naturally to MongoDB documents without rigid join tables.
- **Data integrity:** The seeded `restaurants` (120) and `dishes` (3,000) collections keep their original dataset IDs (`R001`–`R120`, `D0001`–`D3000`) and are treated as read-only source data by the Commerce API.
- **Indexes:**
  - `users.email` (`unique=True`) prevents duplicate account registrations even under concurrent signups.
  - `carts.user_id` (`unique=True`) guarantees at most one cart per user and pairs with `DuplicateKeyError` handling for concurrent cart creation.

## 3. JWT Authentication (`PyJWT`, `HS256`)
- **Why:** Stateless bearer tokens work cleanly across REST clients, future MCP tools, and the React frontend without server-side session storage.
- **Security rules:**
  - Signed with `JWT_SECRET` from environment configuration using fixed `HS256`.
  - Decoding requires and validates signature, expiration (`exp`), algorithm (`HS256`), and subject (`sub` must be a valid `ObjectId` string). Invalid, expired, or malformed tokens always return HTTP `401`.

## 4. Argon2 Password Hashing (`pwdlib` + `argon2-cffi`)
- **Why:** Argon2 is the modern memory-hard password hashing standard recommended by OWASP, resisting GPU/ASIC brute-force attacks better than legacy hashes.
- **Security rules:** Plain-text passwords are never stored or logged, and `password_hash` is excluded from all API projections and response models.

## 5. User-Scoped Carts & Price Snapshots
- **Why:** Scoping every cart query and mutation to `current_user["_id"]` from the validated JWT makes cross-user cart access impossible regardless of client-supplied parameters. No `user_id` is accepted from request bodies.
- **Price snapshot handling:**
  - Client-supplied prices are never accepted.
  - On `POST /api/cart/items` and `PATCH /api/cart/items/{dish_id}`, `unit_price` is read directly from MongoDB `dishes.price` and stored as a snapshot on the cart item.
  - `line_total`, `item_count`, and `subtotal` are always recalculated on the backend from stored snapshots and quantities.
  - `GET /api/cart` returns the stored snapshot; subsequent `POST`/`PATCH` calls refresh the snapshot from MongoDB.

## 6. Mandatory Backend Guardrails
- **Why:** AI prompts or frontend checks can be bypassed or misled (including via prompt injections in restaurant descriptions). Safety and business rules must be enforced deterministically in backend code:
  1. **Allergens:** Case-insensitive normalized intersection between `user.allergens` and `dish.allergens` rejects incompatible dishes on both add and update.
  2. **Dietary preferences:**
     - `veg` allows only `veg_type == "veg"` (`egg` is treated as a separate diet type, never vegetarian).
     - `jain` requires `veg_type == "veg"` **and** `jain_friendly == True`.
     - `eggetarian` allows `veg` and `egg`.
     - `nonveg` allows `veg`, `egg`, and `nonveg`.
  3. **Restaurant availability & single-restaurant cart:** Closed restaurants (`is_open == False`) and cross-restaurant cart additions are rejected with HTTP `409`.
  4. **Profile protection:** `PATCH /api/users/me` uses an explicit field allowlist (`name`, `city`, `diet`, `allergens`, `delivery_address`, `default_budget`) and `extra="forbid"`, preventing updates to `email`, `_id`, `password_hash`, or any unlisted fields.

---

# Architecture & Design Decisions — Commerce API Phase 2 (Orders & Confirmations)

## 7. Confirmation ID Security Design
- **Cryptographic generation & hashed storage:**
  - `POST /api/orders/preview` generates a 192-bit URL-safe random token (`secrets.token_urlsafe(24)`).
  - Only the **SHA-256 hex digest** (`confirmation_hash`) is persisted in MongoDB (`order_confirmations` and `orders`, both with `unique=True` indexes).
  - The raw `confirmation_id` is returned **only once** in the preview response and is never stored in plaintext in the database. Even if database records are inspected, raw confirmation tokens cannot be replayed.
- **Scoping & lifecycle:**
  - Every confirmation record is bound to `user_id`, `cart_snapshot`, `total`, `expires_at` (configurable via `ORDER_CONFIRMATION_TTL_SECONDS`, default 600s), and `status` (`"pending"` → `"processing"` → `"consumed"`).
  - `POST /api/orders/place` verifies ownership, expiry, `"pending"` status, exact `cart_snapshot` match, and re-runs all Phase 1 restaurant/dish/diet/allergen guardrails before consuming the confirmation.

## 8. High-Value Order Confirmation (₹2,000 Threshold)
- When `total > ORDER_HIGH_VALUE_THRESHOLD` (default `₹2,000`), `POST /api/orders/preview` sets `requires_high_value_confirmation: true` and provides a `confirmation_notice`.
- `OrderPlaceRequest.confirm_high_value` defaults to `None` (never `True`), so a missing or default boolean never bypasses confirmation.
- The high-value check executes **before** confirmation consumption; if `confirm_high_value is not True`, the API returns HTTP `400` and leaves the confirmation `"pending"` so the user can explicitly confirm.

## 9. Atomic Order Creation & Standalone Recovery
- **Replica set / mongos:** `place_order` first attempts a MongoDB multi-document transaction (`session.start_transaction()`) to atomically mark the confirmation `"consumed"` and insert the order.
- **Standalone MongoDB fallback:** When the server is standalone (no replica set, raising `OperationFailure`), `place_order` uses a safe recoverable 2-step state machine:
  1. Atomically claim the confirmation via `find_one_and_update` (`status: "pending"` → `"processing"`), preventing concurrent requests from claiming the same confirmation.
  2. Insert the order into `orders` (guarded by a unique index on `confirmation_hash` for idempotency).
  3. If `orders.insert_one` fails with any non-duplicate error, the confirmation is rolled back from `"processing"` to `"pending"` so a failed insert never leaves a consumed confirmation without an order.
  4. On insert success, the confirmation transitions from `"processing"` to `"consumed"`.

## 10. Delivery ETA Estimation
- ETA is computed as `max(dish.prep_minutes) + travel_minutes`.
- `travel_minutes` uses the **Haversine** great-circle distance between the restaurant's `lat`/`lng` and the user's delivery coordinates (falling back to city-center coordinates if coordinates are unavailable), assuming an average urban speed of `25 km/h` plus a `5 min` pickup/handoff buffer.
- Responses explicitly flag `eta_is_estimate: true` and document the speed assumption rather than claiming exact road travel times.

## 11. Managed, Recoverable Order Status Simulator
- Instead of uncontrolled daemon `threading.Timer` threads, `OrderSimulator` runs a single lifecycle-managed `asyncio` task started and cleanly cancelled in FastAPI `lifespan` (and configurable via `ORDER_SIMULATOR_ENABLED` and `ORDER_SIMULATOR_STEP_SECONDS`).
- Each order persists `next_transition_at` in MongoDB, making pending transitions recoverable across restarts and deterministically testable via `step_due_orders(db)`.
- Every transition (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) uses an atomic `find_one_and_update` conditioned on the exact expected non-cancelled status, guaranteeing a `CANCELLED` order can never transition further.
