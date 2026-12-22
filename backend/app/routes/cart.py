"""User-scoped shopping cart endpoints."""

from fastapi import APIRouter, Depends
from pymongo.database import Database

from app.core.database import get_database
from app.core.security import get_current_user
from app.models.cart import CartItemAddRequest, CartItemUpdateRequest, CartResponse
from app.services.cart_service import (
    add_cart_item,
    clear_cart,
    get_user_cart,
    remove_cart_item,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["Cart"])


@router.get(
    "",
    response_model=CartResponse,
    summary="Get the authenticated user's cart",
)
def read_cart(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> CartResponse:
    """Return the authenticated user's cart with backend-calculated totals."""
    return get_user_cart(db, current_user)


@router.post(
    "/items",
    response_model=CartResponse,
    summary="Add a dish to the cart",
)
def create_cart_item(
    payload: CartItemAddRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> CartResponse:
    """Add a dish to the cart after enforcing availability, diet, and allergen guardrails."""
    return add_cart_item(db, current_user, payload)


@router.patch(
    "/items/{dish_id}",
    response_model=CartResponse,
    summary="Update dish quantity in the cart",
)
def patch_cart_item(
    dish_id: str,
    payload: CartItemUpdateRequest,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> CartResponse:
    """Update quantity for an item in the cart and revalidate all guardrails."""
    return update_cart_item(db, current_user, dish_id, payload)


@router.delete(
    "/items/{dish_id}",
    response_model=CartResponse,
    summary="Remove a dish from the cart",
)
def delete_cart_item(
    dish_id: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> CartResponse:
    """Remove a single dish from the authenticated user's cart."""
    return remove_cart_item(db, current_user, dish_id)


@router.delete(
    "",
    response_model=CartResponse,
    summary="Clear the authenticated user's cart",
)
def delete_cart(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
) -> CartResponse:
    """Remove all items from the authenticated user's cart."""
    return clear_cart(db, current_user)
