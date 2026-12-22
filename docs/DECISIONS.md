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
