"""Pydantic schemas for order preview, placement, retrieval, and cancellation."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.models.cart import CartItemResponse


class OrderStatus(str, Enum):
    """Lifecycle states for a placed order."""

    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class OrderPreviewRequest(BaseModel):
    """Optional delivery coordinates and explicit hard budget for order preview."""

    model_config = ConfigDict(extra="forbid")

    delivery_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    max_total: int | None = Field(
        default=None,
        gt=0,
        description="Optional explicit maximum payable order total in INR (including delivery fee and taxes).",
    )


class OrderPreviewResponse(BaseModel):
    """Order preview with backend-calculated totals, ETA estimate, and confirmation ID."""

    confirmation_id: str
    status: str = "pending"
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[CartItemResponse]
    item_count: int
    subtotal: int
    delivery_fee: int
    total: int
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    eta_is_estimate: bool = True
    eta_note: str
    requires_high_value_confirmation: bool
    high_value_threshold: int
    max_total: int | None = None
    confirmation_notice: str | None = None
    expires_at: datetime


class OrderPlaceRequest(BaseModel):
    """Payload to place an order using an unexpired confirmation ID."""

    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(..., min_length=1, max_length=128)
    confirm_high_value: bool | None = Field(
        default=None,
        description="Must be explicitly true when the order total exceeds the high-value threshold.",
    )
    max_total: int | None = Field(
        default=None,
        gt=0,
        description="Optional explicit maximum payable order total in INR; cannot weaken a preview-bound max_total.",
    )


class OrderCancelRequest(BaseModel):
    """Optional reason when cancelling an order."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)


class OrderResponse(BaseModel):
    """Persisted order record returned to the owning user."""

    order_id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[CartItemResponse]
    item_count: int
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int
    eta_is_estimate: bool = True
    status: OrderStatus
    status_history: list[dict]
    cancellation_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None = None
    delivered_at: datetime | None = None


class OrderListResponse(BaseModel):
    """List of orders belonging to the authenticated user."""

    count: int
    orders: list[OrderResponse]
