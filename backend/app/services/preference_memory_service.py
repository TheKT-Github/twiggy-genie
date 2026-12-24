"""Read-only cross-order preference memory for Genie.

Retrieves a bounded, user-scoped summary of recent non-cancelled orders from
MongoDB without extra Gemini calls, while enforcing current diet/allergen
guardrails and sanitizing untrusted restaurant/dish text.
"""

from collections import Counter
import os
import re
from typing import Any

from pymongo.database import Database

from app.core.allergens import canonicalize_allergen_set
from app.models.order import OrderStatus
from app.models.user import DietType

DEFAULT_PREFERENCE_MEMORY_LIMIT = 5
_WHITESPACE_RE = re.compile(r"\s+")


def get_preference_memory_limit() -> int:
    """Return configured max recent orders included in preference memory."""
    raw = os.getenv("PREFERENCE_MEMORY_MAX_ORDERS", str(DEFAULT_PREFERENCE_MEMORY_LIMIT)).strip()
    try:
        value = int(raw)
        return value if value > 0 else DEFAULT_PREFERENCE_MEMORY_LIMIT
    except ValueError:
        return DEFAULT_PREFERENCE_MEMORY_LIMIT


def _sanitize_label(value: Any, max_len: int = 80) -> str:
    """Collapse newlines/control whitespace and bound length for untrusted labels."""
    text = _WHITESPACE_RE.sub(" ", str(value or "")).strip()
    return text[:max_len]


def _is_dish_compatible_with_user(user: dict, dish: dict) -> bool:
    """Check current user diet and canonicalized allergens against a dish record."""
    user_allergens = canonicalize_allergen_set(user.get("allergens", []))
    dish_allergens = canonicalize_allergen_set(dish.get("allergens", []))
    if user_allergens & dish_allergens:
        return False

    diet = str(user.get("diet", DietType.VEG.value)).strip().lower()
    veg_type = str(dish.get("veg_type", "")).strip().lower()
    jain_friendly = bool(dish.get("jain_friendly", False))

    if diet == DietType.VEG.value:
        return veg_type == "veg"
    if diet == DietType.JAIN.value:
        return veg_type == "veg" and jain_friendly
    if diet == DietType.EGGETARIAN.value:
        return veg_type in {"veg", "egg"}
    return veg_type in {"veg", "egg", "nonveg"}


def build_user_preference_memory(
    db: Database,
    user: dict,
    limit: int | None = None,
) -> dict[str, Any]:
    """Build a bounded, user-scoped order history & preference summary."""
    user_id = str(user["_id"])
    max_orders = limit if limit is not None and limit > 0 else get_preference_memory_limit()

    projection = {
        "_id": 0,
        "order_id": 1,
        "restaurant_id": 1,
        "restaurant_name": 1,
        "items": 1,
        "total": 1,
        "status": 1,
        "created_at": 1,
    }
    orders = list(
        db.orders.find(
            {
                "user_id": user_id,
                "status": {"$ne": OrderStatus.CANCELLED.value},
            },
            projection,
        )
        .sort("created_at", -1)
        .limit(max_orders)
    )

    if not orders:
        return {
            "order_count": 0,
            "recent_orders": [],
            "inferred_preferences": {
                "preferred_cuisines": [],
                "favorite_compatible_dishes": [],
                "average_order_total": None,
            },
        }

    dish_ids = {
        item["dish_id"]
        for order in orders
        for item in order.get("items", [])
        if item.get("dish_id")
    }
    rest_ids = {order.get("restaurant_id") for order in orders if order.get("restaurant_id")}

    dishes_by_id = (
        {d["id"]: d for d in db.dishes.find({"id": {"$in": list(dish_ids)}})}
        if dish_ids
        else {}
    )
    restaurants_by_id = (
        {r["id"]: r for r in db.restaurants.find({"id": {"$in": list(rest_ids)}})}
        if rest_ids
        else {}
    )

    cuisine_counts: Counter[str] = Counter()
    dish_counts: Counter[str] = Counter()
    dish_meta: dict[str, dict[str, Any]] = {}
    recent_orders: list[dict[str, Any]] = []
    totals: list[int] = []

    for order in orders:
        rest_id = order.get("restaurant_id", "")
        rest_doc = restaurants_by_id.get(rest_id)
        cuisine = _sanitize_label(rest_doc.get("cuisine"), 40) if rest_doc else None
        order_total = int(order.get("total", 0))
        totals.append(order_total)

        safe_items: list[dict[str, Any]] = []
        has_compatible_item = False
        for item in order.get("items", []):
            d_id = item.get("dish_id", "")
            live_dish = dishes_by_id.get(d_id)
            if live_dish is None:
                compatible = False
                available = False
            else:
                available = bool(rest_doc and rest_doc.get("is_open", False))
                compatible = _is_dish_compatible_with_user(user, live_dish)

            if compatible and available:
                has_compatible_item = True
                dish_counts[d_id] += int(item.get("quantity", 1))
                dish_meta[d_id] = {
                    "dish_id": d_id,
                    "name": _sanitize_label(live_dish["name"], 60),
                    "restaurant_id": rest_id,
                    "restaurant_name": _sanitize_label(order.get("restaurant_name"), 60),
                    "price": int(live_dish["price"]),
                }

            safe_items.append(
                {
                    "dish_id": d_id,
                    "name": _sanitize_label(item.get("name"), 60),
                    "quantity": int(item.get("quantity", 1)),
                    "veg_type": str(item.get("veg_type", "")),
                    "available_now": available,
                    "compatible_with_current_profile": compatible,
                }
            )

        if has_compatible_item and cuisine:
            cuisine_counts[cuisine] += 1

        recent_orders.append(
            {
                "order_id": order["order_id"],
                "restaurant_id": rest_id,
                "restaurant_name": _sanitize_label(order.get("restaurant_name"), 60),
                "status": order.get("status"),
                "total": order_total,
                "items": safe_items,
            }
        )

    favorite_dishes = [
        dish_meta[d_id] for d_id, _count in dish_counts.most_common(5) if d_id in dish_meta
    ]
    avg_total = round(sum(totals) / len(totals)) if totals else None

    return {
        "order_count": len(recent_orders),
        "recent_orders": recent_orders,
        "inferred_preferences": {
            "preferred_cuisines": [c for c, _ in cuisine_counts.most_common(3)],
            "favorite_compatible_dishes": favorite_dishes,
            "average_order_total": avg_total,
        },
    }
