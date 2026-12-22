"""Restaurant search and menu filtering endpoints."""

from fastapi import APIRouter, Depends, Query
from pymongo.database import Database

from app.core.database import get_database
from app.models.restaurant import (
    MenuResponse,
    RestaurantListResponse,
    RestaurantResponse,
    VegType,
)
from app.services.restaurant_service import (
    get_restaurant_by_id,
    get_restaurant_menu,
    search_restaurants,
)

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


@router.get(
    "",
    response_model=RestaurantListResponse,
    summary="Search restaurants",
)
def list_restaurants(
    city: str | None = Query(default=None, description="Filter by city name"),
    cuisine: str | None = Query(default=None, description="Filter by cuisine"),
    veg_only: bool | None = Query(
        default=None,
        description="When true, only return restaurants with vegetarian dishes available",
    ),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    is_open: bool | None = Query(default=None, description="Filter by open/closed status"),
    db: Database = Depends(get_database),
) -> RestaurantListResponse:
    """Search restaurants in MongoDB with optional filters."""
    return search_restaurants(
        db=db,
        city=city,
        cuisine=cuisine,
        veg_only=veg_only,
        min_rating=min_rating,
        max_price_band=max_price_band,
        is_open=is_open,
    )


@router.get(
    "/{restaurant_id}",
    response_model=RestaurantResponse,
    summary="Get restaurant details",
)
def get_restaurant(
    restaurant_id: str,
    db: Database = Depends(get_database),
) -> RestaurantResponse:
    """Return a single restaurant by ID (for example R001)."""
    return get_restaurant_by_id(db, restaurant_id)


@router.get(
    "/{restaurant_id}/menu",
    response_model=MenuResponse,
    summary="Get filtered menu for a restaurant",
)
def get_menu(
    restaurant_id: str,
    veg_type: VegType | None = Query(default=None, description="Filter by veg, egg, or nonveg"),
    jain_friendly: bool | None = Query(default=None, description="Filter by Jain-friendly dishes"),
    max_price: int | None = Query(default=None, ge=1, description="Maximum dish price in rupees"),
    exclude_allergens: list[str] | None = Query(
        default=None,
        description="Allergens to exclude (repeatable or comma-separated)",
    ),
    spice_level: int | None = Query(default=None, ge=1, le=5, description="Exact spice level (1-5)"),
    db: Database = Depends(get_database),
) -> MenuResponse:
    """Return dishes belonging to the selected restaurant with optional filters."""
    flattened_allergens: list[str] = []
    for entry in exclude_allergens or []:
        flattened_allergens.extend(part.strip() for part in entry.split(",") if part.strip())

    return get_restaurant_menu(
        db=db,
        restaurant_id=restaurant_id,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        max_price=max_price,
        exclude_allergens=flattened_allergens or None,
        spice_level=spice_level,
    )
