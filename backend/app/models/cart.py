"""Pydantic schemas for user-scoped shopping cart operations."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CartItemAddRequest(BaseModel):
    """Payload to add a dish to the authenticated user's cart."""

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(..., min_length=1, max_length=32)
    quantity: int = Field(default=1, gt=0, le=50)


class CartItemUpdateRequest(BaseModel):
    """Payload to update the quantity of an item in the authenticated user's cart."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(..., gt=0, le=50)


class CartItemResponse(BaseModel):
    """Single item stored in a user's cart with its backend-snapshotted price."""

    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int


class CartResponse(BaseModel):
    """Full cart state for the authenticated user."""

    user_id: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartItemResponse] = Field(default_factory=list)
    item_count: int = 0
    subtotal: int = 0
    updated_at: datetime | None = None
