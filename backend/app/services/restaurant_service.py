"""Service functions for searching restaurants and filtering restaurant menus."""

import re

from fastapi import HTTPException, status
from pymongo.database import Database

from app.models.restaurant import (
    DishResponse,
    MenuResponse,
    RestaurantListResponse,
    RestaurantResponse,
    VegType,
)


def _serialize_restaurant(doc: dict) -> RestaurantResponse:
    """Map a MongoDB restaurant document to RestaurantResponse without mutating it."""
    return RestaurantResponse(
        id=doc["id"],
        name=doc["name"],
        city=doc["city"],
        cuisine=doc["cuisine"],
        description=doc["description"],
        lat=doc["lat"],
        lng=doc["lng"],
        rating=doc["rating"],
        open_hours=doc["open_hours"],
        is_open=doc["is_open"],
        price_band=doc["price_band"],
    )


def _serialize_dish(doc: dict) -> DishResponse:
    """Map a MongoDB dish document to DishResponse without mutating it."""
    return DishResponse(
        id=doc["id"],
        restaurant_id=doc["restaurant_id"],
        name=doc["name"],
        veg_type=VegType(doc["veg_type"]),
        jain_friendly=bool(doc["jain_friendly"]),
        spice_level=int(doc["spice_level"]),
        allergens=list(doc.get("allergens", [])),
        price=int(doc["price"]),
        prep_minutes=int(doc["prep_minutes"]),
        rating=float(doc["rating"]),
    )


def search_restaurants(
    db: Database,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool | None = None,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    is_open: bool | None = None,
) -> RestaurantListResponse:
    """Search restaurants in MongoDB using optional filters."""
    query: dict = {}
    if city:
        query["city"] = {"$regex": f"^{re.escape(city.strip())}$", "$options": "i"}
    if cuisine:
        query["cuisine"] = {"$regex": re.escape(cuisine.strip()), "$options": "i"}
    if min_rating is not None:
        query["rating"] = {"$gte": min_rating}
    if max_price_band is not None:
        query["price_band"] = {"$lte": max_price_band}
    if is_open is not None:
        query["is_open"] = is_open
    if veg_only:
        veg_restaurant_ids = db.dishes.distinct("restaurant_id", {"veg_type": VegType.VEG.value})
        query["id"] = {"$in": veg_restaurant_ids}

    docs = list(db.restaurants.find(query).sort([("rating", -1), ("id", 1)]))
    restaurants = [_serialize_restaurant(doc) for doc in docs]
    return RestaurantListResponse(count=len(restaurants), restaurants=restaurants)


def get_restaurant_by_id(db: Database, restaurant_id: str) -> RestaurantResponse:
    """Fetch a single restaurant by its dataset ID (e.g. R001)."""
    doc = db.restaurants.find_one({"id": restaurant_id})
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )
    return _serialize_restaurant(doc)


def get_restaurant_menu(
    db: Database,
    restaurant_id: str,
    veg_type: VegType | None = None,
    jain_friendly: bool | None = None,
    max_price: int | None = None,
    exclude_allergens: list[str] | None = None,
    spice_level: int | None = None,
) -> MenuResponse:
    """Return filtered dishes belonging to the given restaurant."""
    restaurant = get_restaurant_by_id(db, restaurant_id)

    query: dict = {"restaurant_id": restaurant_id}
    if veg_type is not None:
        query["veg_type"] = veg_type.value
    if jain_friendly is not None:
        query["jain_friendly"] = jain_friendly
    if max_price is not None:
        query["price"] = {"$lte": max_price}
    if spice_level is not None:
        query["spice_level"] = spice_level

    excluded_set = {
        item.strip().lower()
        for item in (exclude_allergens or [])
        if item and item.strip()
    }

    docs = list(db.dishes.find(query).sort("id", 1))
    dishes: list[DishResponse] = []
    for doc in docs:
        if excluded_set:
            dish_allergens = {str(a).strip().lower() for a in doc.get("allergens", [])}
            if dish_allergens & excluded_set:
                continue
        dishes.append(_serialize_dish(doc))

    return MenuResponse(restaurant=restaurant, count=len(dishes), dishes=dishes)
