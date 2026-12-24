"""Service functions for user-scoped cart operations and mandatory backend guardrails.

Price snapshots:
- When a dish is added (`POST /api/cart/items`) or updated (`PATCH /api/cart/items/{dish_id}`),
  `unit_price` is snapshotted directly from MongoDB `dishes.price`.
- Client-supplied prices are never accepted.
- `line_total`, `item_count`, and `subtotal` are always recalculated on the backend from
  the stored item snapshots and quantities.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.allergens import canonicalize_allergen_set
from app.models.cart import (
    CartItemAddRequest,
    CartItemResponse,
    CartItemUpdateRequest,
    CartResponse,
)
from app.models.user import DietType


def _normalize_allergens(values: list[str]) -> set[str]:
    """Canonicalize allergen names for consistent comparison across profile and dish data."""
    return canonicalize_allergen_set(values)


def _validate_diet_compatibility(user_diet: str, dish: dict) -> None:
    """Enforce dietary rules in backend code; egg dishes are never vegetarian."""
    veg_type = str(dish.get("veg_type", "")).strip().lower()
    jain_friendly = bool(dish.get("jain_friendly", False))

    if user_diet == DietType.VEG.value:
        if veg_type != "veg":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Dish '{dish['id']}' ({dish['name']}) is '{veg_type}' and cannot be "
                    "ordered with a 'veg' dietary preference."
                ),
            )
    elif user_diet == DietType.JAIN.value:
        if veg_type != "veg" or not jain_friendly:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Dish '{dish['id']}' ({dish['name']}) is not Jain-friendly and cannot "
                    "be ordered with a 'jain' dietary preference."
                ),
            )
    elif user_diet == DietType.EGGETARIAN.value:
        if veg_type not in {"veg", "egg"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Dish '{dish['id']}' ({dish['name']}) is '{veg_type}' and cannot be "
                    "ordered with an 'eggetarian' dietary preference."
                ),
            )
    elif user_diet == DietType.NONVEG.value:
        if veg_type not in {"veg", "egg", "nonveg"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Dish '{dish['id']}' has an unsupported veg_type '{veg_type}'.",
            )


def _validate_dish_for_user(db: Database, user: dict, dish_id: str) -> tuple[dict, dict]:
    """Verify dish existence, restaurant availability, allergens, and diet rules."""
    dish = db.dishes.find_one({"id": dish_id})
    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' not found.",
        )

    restaurant = db.restaurants.find_one({"id": dish["restaurant_id"]})
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{dish['restaurant_id']}' not found.",
        )

    if not restaurant.get("is_open", False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Restaurant '{restaurant['name']}' ({restaurant['id']}) is currently closed.",
        )

    user_allergens = _normalize_allergens(user.get("allergens", []))
    dish_allergens = _normalize_allergens(dish.get("allergens", []))
    conflicting = sorted(user_allergens & dish_allergens)
    if conflicting:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Dish '{dish['id']}' ({dish['name']}) contains allergen(s) from your "
                f"profile: {', '.join(conflicting)}."
            ),
        )

    _validate_diet_compatibility(user.get("diet", DietType.VEG.value), dish)
    return dish, restaurant


def _serialize_cart(cart_doc: dict) -> CartResponse:
    """Build CartResponse and recalculate all line totals and subtotal on the backend."""
    raw_items = cart_doc.get("items", [])
    items: list[CartItemResponse] = []
    subtotal = 0
    item_count = 0

    for item in raw_items:
        unit_price = int(item["unit_price"])
        quantity = int(item["quantity"])
        line_total = unit_price * quantity
        subtotal += line_total
        item_count += quantity
        items.append(
            CartItemResponse(
                dish_id=item["dish_id"],
                name=item["name"],
                veg_type=item["veg_type"],
                jain_friendly=bool(item["jain_friendly"]),
                allergens=list(item.get("allergens", [])),
                unit_price=unit_price,
                quantity=quantity,
                line_total=line_total,
            )
        )

    return CartResponse(
        user_id=cart_doc["user_id"],
        restaurant_id=cart_doc.get("restaurant_id"),
        restaurant_name=cart_doc.get("restaurant_name"),
        items=items,
        item_count=item_count,
        subtotal=subtotal,
        updated_at=cart_doc.get("updated_at"),
    )


def _get_or_create_cart(db: Database, user_id: str) -> dict:
    """Fetch the user's cart or create it safely under concurrent requests."""
    cart = db.carts.find_one({"user_id": user_id})
    if cart is not None:
        return cart

    new_cart = {
        "user_id": user_id,
        "restaurant_id": None,
        "restaurant_name": None,
        "items": [],
        "updated_at": datetime.now(timezone.utc),
    }
    try:
        db.carts.insert_one(new_cart)
        return new_cart
    except DuplicateKeyError:
        existing = db.carts.find_one({"user_id": user_id})
        if existing is None:
            raise
        return existing


def get_user_cart(db: Database, user: dict) -> CartResponse:
    """Return the authenticated user's cart."""
    user_id = str(user["_id"])
    cart = _get_or_create_cart(db, user_id)
    return _serialize_cart(cart)


def add_cart_item(db: Database, user: dict, payload: CartItemAddRequest) -> CartResponse:
    """Add a dish to the authenticated user's cart after running all guardrails."""
    if payload.quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity must be greater than zero.",
        )

    dish, restaurant = _validate_dish_for_user(db, user, payload.dish_id)
    user_id = str(user["_id"])
    cart = _get_or_create_cart(db, user_id)

    items = list(cart.get("items", []))
    current_restaurant_id = cart.get("restaurant_id")
    if items and current_restaurant_id and current_restaurant_id != restaurant["id"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cart already contains items from restaurant '{current_restaurant_id}'. "
                "Clear your cart before adding dishes from a different restaurant."
            ),
        )

    unit_price = int(dish["price"])
    updated = False
    for item in items:
        if item["dish_id"] == dish["id"]:
            item["quantity"] = int(item["quantity"]) + payload.quantity
            item["unit_price"] = unit_price
            item["name"] = dish["name"]
            item["veg_type"] = dish["veg_type"]
            item["jain_friendly"] = bool(dish["jain_friendly"])
            item["allergens"] = list(dish.get("allergens", []))
            updated = True
            break

    if not updated:
        items.append(
            {
                "dish_id": dish["id"],
                "name": dish["name"],
                "veg_type": dish["veg_type"],
                "jain_friendly": bool(dish["jain_friendly"]),
                "allergens": list(dish.get("allergens", [])),
                "unit_price": unit_price,
                "quantity": payload.quantity,
            }
        )

    now = datetime.now(timezone.utc)
    db.carts.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "restaurant_id": restaurant["id"],
                "restaurant_name": restaurant["name"],
                "items": items,
                "updated_at": now,
            }
        },
    )
    saved = db.carts.find_one({"user_id": user_id})
    return _serialize_cart(saved)


def update_cart_item(
    db: Database,
    user: dict,
    dish_id: str,
    payload: CartItemUpdateRequest,
) -> CartResponse:
    """Update an item's quantity after revalidating dish, restaurant, diet, and allergens."""
    if payload.quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity must be greater than zero.",
        )

    dish, restaurant = _validate_dish_for_user(db, user, dish_id)
    user_id = str(user["_id"])
    cart = _get_or_create_cart(db, user_id)

    items = list(cart.get("items", []))
    unit_price = int(dish["price"])
    found = False
    for item in items:
        if item["dish_id"] == dish_id:
            item["quantity"] = payload.quantity
            item["unit_price"] = unit_price
            item["name"] = dish["name"]
            item["veg_type"] = dish["veg_type"]
            item["jain_friendly"] = bool(dish["jain_friendly"])
            item["allergens"] = list(dish.get("allergens", []))
            found = True
            break

    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' is not in your cart.",
        )

    now = datetime.now(timezone.utc)
    db.carts.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "restaurant_id": restaurant["id"],
                "restaurant_name": restaurant["name"],
                "items": items,
                "updated_at": now,
            }
        },
    )
    saved = db.carts.find_one({"user_id": user_id})
    return _serialize_cart(saved)


def remove_cart_item(db: Database, user: dict, dish_id: str) -> CartResponse:
    """Remove a single dish from the authenticated user's cart."""
    user_id = str(user["_id"])
    cart = _get_or_create_cart(db, user_id)
    items = list(cart.get("items", []))
    remaining = [item for item in items if item["dish_id"] != dish_id]

    if len(remaining) == len(items):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' is not in your cart.",
        )

    now = datetime.now(timezone.utc)
    restaurant_id = cart.get("restaurant_id") if remaining else None
    restaurant_name = cart.get("restaurant_name") if remaining else None

    db.carts.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "restaurant_id": restaurant_id,
                "restaurant_name": restaurant_name,
                "items": remaining,
                "updated_at": now,
            }
        },
    )
    saved = db.carts.find_one({"user_id": user_id})
    return _serialize_cart(saved)


def clear_cart(db: Database, user: dict) -> CartResponse:
    """Remove all items from the authenticated user's cart."""
    user_id = str(user["_id"])
    _get_or_create_cart(db, user_id)
    now = datetime.now(timezone.utc)
    db.carts.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "restaurant_id": None,
                "restaurant_name": None,
                "items": [],
                "updated_at": now,
            }
        },
    )
    saved = db.carts.find_one({"user_id": user_id})
    return _serialize_cart(saved)
