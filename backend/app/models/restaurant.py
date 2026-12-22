"""Pydantic schemas for restaurant search and menu retrieval."""

from enum import Enum

from pydantic import BaseModel, Field


class VegType(str, Enum):
    """Dish dietary classification from the Twiggy Genie dataset."""

    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class RestaurantResponse(BaseModel):
    """Restaurant document returned by search and detail endpoints."""

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class RestaurantListResponse(BaseModel):
    """List wrapper for restaurant search results."""

    count: int
    restaurants: list[RestaurantResponse]


class DishResponse(BaseModel):
    """Dish document returned by restaurant menu endpoints."""

    id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str] = Field(default_factory=list)
    price: int
    prep_minutes: int
    rating: float


class MenuResponse(BaseModel):
    """Filtered menu response for a single restaurant."""

    restaurant: RestaurantResponse
    count: int
    dishes: list[DishResponse]
