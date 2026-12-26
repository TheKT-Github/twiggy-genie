"""Service functions for order preview, atomic placement, retrieval, and cancellation.

Confirmation ID security:
- A cryptographically random confirmation_id is generated via secrets.token_urlsafe(24).
- Only its SHA-256 hex digest (confirmation_hash) is persisted in MongoDB.
- The raw confirmation_id is returned only once in the POST /api/orders/preview response.
"""

import asyncio
import hashlib
import json
import math
import secrets
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, OperationFailure

from app.core.config import (
    get_high_value_threshold,
    get_order_confirmation_ttl_seconds,
    get_order_simulator_step_seconds,
)
from app.models.cart import CartItemResponse
from app.models.order import (
    OrderCancelRequest,
    OrderListResponse,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatus,
)
from app.services.cart_service import (
    _get_or_create_cart,
    _validate_dish_for_user,
    clear_cart,
)

AVERAGE_DELIVERY_SPEED_KMH = 25.0
HANDOFF_BUFFER_MINUTES = 5
CANCELLABLE_STATUSES = (
    OrderStatus.PLACED.value,
    OrderStatus.ACCEPTED.value,
    OrderStatus.PREPARING.value,
)

CITY_FALLBACK_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


def hash_confirmation_id(confirmation_id: str) -> str:
    """Return the SHA-256 hex digest of a raw confirmation ID."""
    return hashlib.sha256(confirmation_id.encode("utf-8")).hexdigest()


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two coordinates."""
    radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _resolve_delivery_coords(
    user: dict,
    restaurant: dict,
    payload: OrderPreviewRequest | None,
) -> tuple[float, float]:
    """Use request/saved delivery coordinates, falling back to city-center coordinates."""
    if payload is not None and payload.delivery_lat is not None and payload.delivery_lng is not None:
        return payload.delivery_lat, payload.delivery_lng
    if user.get("delivery_lat") is not None and user.get("delivery_lng") is not None:
        return float(user["delivery_lat"]), float(user["delivery_lng"])

    city_key = str(restaurant.get("city", "")).strip().lower()
    if city_key in CITY_FALLBACK_COORDS:
        return CITY_FALLBACK_COORDS[city_key]
    return float(restaurant["lat"]), float(restaurant["lng"])


def _estimate_eta_and_fee(
    restaurant: dict,
    dishes: list[dict],
    subtotal: int,
    delivery_coords: tuple[float, float],
) -> tuple[int, int, int, int]:
    """Return (prep_minutes, travel_minutes, eta_minutes, delivery_fee)."""
    prep_minutes = max(int(dish["prep_minutes"]) for dish in dishes)
    distance_km = _haversine_km(
        float(restaurant["lat"]),
        float(restaurant["lng"]),
        delivery_coords[0],
        delivery_coords[1],
    )
    travel_minutes = max(
        HANDOFF_BUFFER_MINUTES,
        round((distance_km / AVERAGE_DELIVERY_SPEED_KMH) * 60) + HANDOFF_BUFFER_MINUTES,
    )
    eta_minutes = prep_minutes + travel_minutes
    delivery_fee = 0 if subtotal >= 500 else min(80, 20 + round(distance_km * 5))
    return prep_minutes, travel_minutes, eta_minutes, delivery_fee


def _build_cart_snapshot(cart: dict) -> dict:
    """Create a canonical snapshot of the cart for preview-to-place integrity checks."""
    return {
        "restaurant_id": cart.get("restaurant_id"),
        "items": [
            {
                "dish_id": item["dish_id"],
                "quantity": int(item["quantity"]),
                "unit_price": int(item["unit_price"]),
            }
            for item in cart.get("items", [])
        ],
    }


def _validate_cart_for_order(db: Database, user: dict) -> tuple[dict, dict, list[dict], list[CartItemResponse], int, int]:
    """Validate the user's complete cart against MongoDB dishes, restaurant, diet, and allergens."""
    user_id = str(user["_id"])
    cart = _get_or_create_cart(db, user_id)
    raw_items = list(cart.get("items", []))
    if not raw_items or not cart.get("restaurant_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty.",
        )

    validated_dishes: list[dict] = []
    response_items: list[CartItemResponse] = []
    restaurant_doc: dict | None = None
    subtotal = 0
    item_count = 0

    for item in raw_items:
        quantity = int(item["quantity"])
        if quantity <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid quantity for dish '{item['dish_id']}'.",
            )
        dish, restaurant = _validate_dish_for_user(db, user, item["dish_id"])
        if restaurant["id"] != cart["restaurant_id"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cart contains items from multiple restaurants.",
            )
        restaurant_doc = restaurant
        unit_price = int(dish["price"])
        line_total = unit_price * quantity
        subtotal += line_total
        item_count += quantity
        validated_dishes.append(dish)
        response_items.append(
            CartItemResponse(
                dish_id=dish["id"],
                name=dish["name"],
                veg_type=dish["veg_type"],
                jain_friendly=bool(dish["jain_friendly"]),
                allergens=list(dish.get("allergens", [])),
                unit_price=unit_price,
                quantity=quantity,
                line_total=line_total,
            )
        )

    assert restaurant_doc is not None
    return cart, restaurant_doc, validated_dishes, response_items, subtotal, item_count


def preview_order(
    db: Database,
    user: dict,
    payload: OrderPreviewRequest | None = None,
) -> OrderPreviewResponse:
    """Validate cart, calculate totals/ETA, and store a hashed single-use confirmation."""
    cart, restaurant, validated_dishes, items, subtotal, item_count = _validate_cart_for_order(
        db, user
    )
    delivery_coords = _resolve_delivery_coords(user, restaurant, payload)
    prep_minutes, travel_minutes, eta_minutes, delivery_fee = _estimate_eta_and_fee(
        restaurant, validated_dishes, subtotal, delivery_coords
    )
    total = subtotal + delivery_fee
    max_total = payload.max_total if payload is not None else None
    if max_total is not None and total > max_total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Order total (₹{total}, including ₹{subtotal} subtotal and ₹{delivery_fee} "
                f"delivery fee) exceeds your explicit maximum budget of ₹{max_total}."
            ),
        )

    threshold = get_high_value_threshold()
    requires_high_value = total > threshold
    notice = (
        f"Order total (₹{total}) exceeds ₹{threshold}. Explicit confirm_high_value=true "
        "is required when placing this order."
        if requires_high_value
        else None
    )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=get_order_confirmation_ttl_seconds())
    raw_confirmation_id = secrets.token_urlsafe(24)
    confirmation_hash = hash_confirmation_id(raw_confirmation_id)
    delivery_address = user.get("delivery_address") or f"{restaurant['city']} (saved default)"

    confirmation_doc = {
        "confirmation_hash": confirmation_hash,
        "user_id": str(user["_id"]),
        "restaurant_id": restaurant["id"],
        "restaurant_name": restaurant["name"],
        "delivery_address": delivery_address,
        "cart_snapshot": _build_cart_snapshot(cart),
        "items": [item.model_dump() for item in items],
        "item_count": item_count,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "prep_minutes": prep_minutes,
        "travel_minutes": travel_minutes,
        "eta_minutes": eta_minutes,
        "requires_high_value_confirmation": requires_high_value,
        "max_total": max_total,
        "status": "pending",
        "created_at": now,
        "expires_at": expires_at,
    }
    db.order_confirmations.insert_one(confirmation_doc)

    return OrderPreviewResponse(
        confirmation_id=raw_confirmation_id,
        status="pending",
        restaurant_id=restaurant["id"],
        restaurant_name=restaurant["name"],
        delivery_address=delivery_address,
        items=items,
        item_count=item_count,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=total,
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        eta_minutes=eta_minutes,
        eta_is_estimate=True,
        eta_note=(
            f"Estimated using preparation time ({prep_minutes} min) plus Haversine "
            f"travel time at {int(AVERAGE_DELIVERY_SPEED_KMH)} km/h; not exact road travel time."
        ),
        requires_high_value_confirmation=requires_high_value,
        high_value_threshold=threshold,
        max_total=max_total,
        confirmation_notice=notice,
        expires_at=expires_at,
    )


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize naive PyMongo datetimes to UTC and convert aware datetimes to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_optional_utc(value: object) -> object:
    """Return a UTC-aware datetime when value is a datetime; preserve other values."""
    if isinstance(value, datetime):
        return _ensure_utc(value)
    return value


def _serialize_order(doc: dict) -> OrderResponse:
    """Map a MongoDB order document to OrderResponse."""
    normalized_history = [
        {
            **entry,
            "at": _normalize_optional_utc(entry.get("at")),
        }
        if isinstance(entry, dict) and "at" in entry
        else dict(entry) if isinstance(entry, dict) else entry
        for entry in doc.get("status_history", [])
    ]
    return OrderResponse(
        order_id=doc["order_id"],
        user_id=doc["user_id"],
        restaurant_id=doc["restaurant_id"],
        restaurant_name=doc["restaurant_name"],
        delivery_address=doc["delivery_address"],
        items=[CartItemResponse(**item) for item in doc["items"]],
        item_count=int(doc["item_count"]),
        subtotal=int(doc["subtotal"]),
        delivery_fee=int(doc["delivery_fee"]),
        total=int(doc["total"]),
        eta_minutes=int(doc["eta_minutes"]),
        eta_is_estimate=bool(doc.get("eta_is_estimate", True)),
        status=OrderStatus(doc["status"]),
        status_history=normalized_history,
        cancellation_reason=doc.get("cancellation_reason"),
        created_at=_normalize_optional_utc(doc["created_at"]),
        updated_at=_normalize_optional_utc(doc["updated_at"]),
        cancelled_at=_normalize_optional_utc(doc.get("cancelled_at")),
        delivered_at=_normalize_optional_utc(doc.get("delivered_at")),
    )


def _build_order_document(confirmation: dict, user_id: str, now: datetime) -> dict:
    """Construct the order document to insert into MongoDB."""
    step_seconds = get_order_simulator_step_seconds()
    return {
        "order_id": f"ORD-{secrets.token_hex(6).upper()}",
        "confirmation_hash": confirmation["confirmation_hash"],
        "user_id": user_id,
        "restaurant_id": confirmation["restaurant_id"],
        "restaurant_name": confirmation["restaurant_name"],
        "delivery_address": confirmation["delivery_address"],
        "items": confirmation["items"],
        "item_count": int(confirmation["item_count"]),
        "subtotal": int(confirmation["subtotal"]),
        "delivery_fee": int(confirmation["delivery_fee"]),
        "total": int(confirmation["total"]),
        "eta_minutes": int(confirmation["eta_minutes"]),
        "eta_is_estimate": True,
        "status": OrderStatus.PLACED.value,
        "status_history": [{"status": OrderStatus.PLACED.value, "at": now}],
        "cancellation_reason": None,
        "created_at": now,
        "updated_at": now,
        "next_transition_at": now + timedelta(seconds=step_seconds),
        "cancelled_at": None,
        "delivered_at": None,
    }


def _place_with_transaction(
    db: Database,
    confirmation_hash: str,
    user_id: str,
    now: datetime,
) -> dict | None:
    """Attempt atomic confirmation consumption + order insertion in a MongoDB transaction.

    Returns the created order document, or None if the MongoDB deployment does not
    support multi-document transactions (standalone server).
    """
    try:
        with db.client.start_session() as session:
            with session.start_transaction():
                claimed = db.order_confirmations.find_one_and_update(
                    {
                        "confirmation_hash": confirmation_hash,
                        "user_id": user_id,
                        "status": "pending",
                        "expires_at": {"$gt": now},
                    },
                    {"$set": {"status": "consumed", "consumed_at": now}},
                    session=session,
                )
                if claimed is None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Confirmation ID is already used, expired, or invalid.",
                    )
                order_doc = _build_order_document(claimed, user_id, now)
                db.orders.insert_one(order_doc, session=session)
                return order_doc
    except OperationFailure as error:
        message = str(error).lower()
        if error.code in (20, 263) or "replica set" in message or "transaction" in message:
            return None
        raise


def _place_with_recoverable_claim(
    db: Database,
    confirmation_hash: str,
    user_id: str,
    now: datetime,
) -> dict:
    """Standalone-safe atomic confirmation claim with rollback recovery on insert failure."""
    claimed = db.order_confirmations.find_one_and_update(
        {
            "confirmation_hash": confirmation_hash,
            "user_id": user_id,
            "status": "pending",
            "expires_at": {"$gt": now},
        },
        {"$set": {"status": "processing", "processing_at": now}},
    )
    if claimed is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Confirmation ID is already used, in progress, or expired.",
        )

    order_doc = _build_order_document(claimed, user_id, now)
    try:
        db.orders.insert_one(order_doc)
    except DuplicateKeyError as error:
        db.order_confirmations.update_one(
            {"confirmation_hash": confirmation_hash, "status": "processing"},
            {"$set": {"status": "consumed", "consumed_at": now}},
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An order has already been placed for this confirmation ID.",
        ) from error
    except Exception:
        # Roll back to pending so a failed insert never leaves a consumed confirmation without an order.
        db.order_confirmations.update_one(
            {"confirmation_hash": confirmation_hash, "status": "processing"},
            {"$set": {"status": "pending"}, "$unset": {"processing_at": ""}},
        )
        raise

    db.order_confirmations.update_one(
        {"confirmation_hash": confirmation_hash, "status": "processing"},
        {"$set": {"status": "consumed", "consumed_at": now}},
    )
    return order_doc


def place_order(db: Database, user: dict, payload: OrderPlaceRequest) -> OrderResponse:
    """Validate confirmation, guardrails, and high-value consent, then atomically place order."""
    user_id = str(user["_id"])
    confirmation_hash = hash_confirmation_id(payload.confirmation_id)
    now = datetime.now(timezone.utc)

    confirmation = db.order_confirmations.find_one({"confirmation_hash": confirmation_hash})
    if confirmation is None or confirmation.get("user_id") != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order confirmation not found.",
        )

    if confirmation.get("status") != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order confirmation has already been used or is being processed.",
        )

    if _ensure_utc(confirmation["expires_at"]) <= now:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Order confirmation has expired. Please request a new preview.",
        )

    # Re-validate current cart, restaurant availability, and Phase 1 guardrails.
    cart, _restaurant, _dishes, _items, _subtotal, _count = _validate_cart_for_order(db, user)
    if _build_cart_snapshot(cart) != confirmation["cart_snapshot"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cart has been modified since preview. Please request a new order preview.",
        )

    # Revalidate explicit maximum budget BEFORE consuming confirmation ID.
    # Omitting max_total at placement cannot weaken a max_total bound at preview.
    bound_max_total = confirmation.get("max_total")
    request_max_total = payload.max_total
    effective_max_total: int | None = None
    if bound_max_total is not None and request_max_total is not None:
        effective_max_total = min(int(bound_max_total), int(request_max_total))
    elif bound_max_total is not None:
        effective_max_total = int(bound_max_total)
    elif request_max_total is not None:
        effective_max_total = int(request_max_total)

    if effective_max_total is not None and int(confirmation["total"]) > effective_max_total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Order total (₹{confirmation['total']}) exceeds your explicit maximum "
                f"budget of ₹{effective_max_total}."
            ),
        )

    # High-value check BEFORE consuming confirmation ID.
    threshold = get_high_value_threshold()
    if int(confirmation["total"]) > threshold and payload.confirm_high_value is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Order total (₹{confirmation['total']}) exceeds ₹{threshold}. "
                "Explicitly pass confirm_high_value=true to place this order."
            ),
        )

    order_doc = _place_with_transaction(db, confirmation_hash, user_id, now)
    if order_doc is None:
        order_doc = _place_with_recoverable_claim(db, confirmation_hash, user_id, now)

    clear_cart(db, user)
    return _serialize_order(order_doc)


def list_orders(db: Database, user: dict) -> OrderListResponse:
    """Return all orders belonging to the authenticated user, newest first."""
    user_id = str(user["_id"])
    docs = list(db.orders.find({"user_id": user_id}).sort("created_at", -1))
    orders = [_serialize_order(doc) for doc in docs]
    return OrderListResponse(count=len(orders), orders=orders)


def get_order(db: Database, user: dict, order_id: str) -> OrderResponse:
    """Return a single order if it belongs to the authenticated user."""
    user_id = str(user["_id"])
    doc = db.orders.find_one({"order_id": order_id, "user_id": user_id})
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )
    return _serialize_order(doc)


def cancel_order(
    db: Database,
    user: dict,
    order_id: str,
    payload: OrderCancelRequest | None = None,
) -> OrderResponse:
    """Cancel an order owned by the user if it has not yet gone out for delivery."""
    user_id = str(user["_id"])
    existing = db.orders.find_one({"order_id": order_id, "user_id": user_id})
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )

    now = datetime.now(timezone.utc)
    reason = payload.reason.strip() if payload and payload.reason else None

    updated = db.orders.find_one_and_update(
        {
            "order_id": order_id,
            "user_id": user_id,
            "status": {"$in": list(CANCELLABLE_STATUSES)},
        },
        {
            "$set": {
                "status": OrderStatus.CANCELLED.value,
                "cancellation_reason": reason,
                "cancelled_at": now,
                "updated_at": now,
                "next_transition_at": None,
            },
            "$push": {
                "status_history": {
                    "status": OrderStatus.CANCELLED.value,
                    "at": now,
                }
            },
        },
        return_document=True,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order '{order_id}' cannot be cancelled in status '{existing['status']}'.",
        )
    return _serialize_order(updated)


TERMINAL_ORDER_STATUSES = frozenset(
    {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value}
)


async def stream_order_status(
    db: Database,
    user: dict,
    order_id: str,
    *,
    poll_interval_seconds: float = 0.5,
    heartbeat_seconds: float = 15.0,
    max_events: int | None = None,
) -> AsyncGenerator[str, None]:
    """Stream authenticated SSE status updates for a single user-owned order."""
    initial_order = get_order(db, user, order_id)
    user_id = str(user["_id"])

    def format_sse(event_name: str, payload: dict) -> str:
        return f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"

    last_signature: tuple[str, int] | None = None
    last_emit_monotonic = asyncio.get_running_loop().time()
    emitted_count = 0

    def _within_limit() -> bool:
        return max_events is None or emitted_count < max_events

    try:
        current = initial_order
        while _within_limit():
            sig = (current.status.value, len(current.status_history))
            now_mono = asyncio.get_running_loop().time()

            if sig != last_signature:
                last_signature = sig
                last_emit_monotonic = now_mono
                emitted_count += 1
                yield format_sse("status", current.model_dump(mode="json"))

                if current.status.value in TERMINAL_ORDER_STATUSES:
                    if _within_limit():
                        emitted_count += 1
                        yield format_sse(
                            "done",
                            {
                                "order_id": current.order_id,
                                "status": current.status.value,
                            },
                        )
                    break
            elif now_mono - last_emit_monotonic >= heartbeat_seconds:
                last_emit_monotonic = now_mono
                emitted_count += 1
                yield format_sse(
                    "heartbeat",
                    {
                        "order_id": current.order_id,
                        "status": current.status.value,
                        "ts": datetime.now(timezone.utc).isoformat(),
                    },
                )

            if not _within_limit():
                break

            await asyncio.sleep(poll_interval_seconds)
            doc = db.orders.find_one({"order_id": order_id, "user_id": user_id})
            if doc is None:
                yield format_sse(
                    "error",
                    {"order_id": order_id, "detail": f"Order '{order_id}' not found."},
                )
                break
            current = _serialize_order(doc)
    except asyncio.CancelledError:
        return
