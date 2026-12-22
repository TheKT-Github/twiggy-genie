"""Order preview, placement, retrieval, and cancellation endpoints."""

from fastapi import APIRouter, Body, Depends, status
from pymongo.database import Database

from app.core.database import get_database
from app.core.security import get_current_user
from app.models.order import (
    OrderCancelRequest,
    OrderListResponse,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderResponse,
)
from app.services.order_service import (
    cancel_order,
    get_order,
    list_orders,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["Orders"])


@router.post(
    "/preview",
    response_model=OrderPreviewResponse,
    summary="Preview order totals, ETA estimate, and issue a single-use confirmation ID",
)
def post_order_preview(
    payload: OrderPreviewRequest | None = Body(default=None),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> OrderPreviewResponse:
    """Validate cart and guardrails, compute ETA/fees, and issue a confirmation ID."""
    return preview_order(db, current_user, payload)


@router.post(
    "/place",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Place an order using a valid confirmation ID",
)
def post_order_place(
    payload: OrderPlaceRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> OrderResponse:
    """Atomically consume confirmation ID, recheck availability, and create the order."""
    return place_order(db, current_user, payload)


@router.get(
    "",
    response_model=OrderListResponse,
    summary="List the authenticated user's orders",
)
def get_my_orders(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> OrderListResponse:
    """Return all orders owned by the authenticated user."""
    return list_orders(db, current_user)


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Get a single order by ID",
)
def get_my_order(
    order_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> OrderResponse:
    """Return an order owned by the authenticated user."""
    return get_order(db, current_user, order_id)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel an order if it is still in a cancellable state",
)
def post_order_cancel(
    order_id: str,
    payload: OrderCancelRequest | None = Body(default=None),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> OrderResponse:
    """Cancel an order owned by the authenticated user."""
    return cancel_order(db, current_user, order_id, payload)
