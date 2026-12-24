"""Twiggy Genie MCP Server exposing exactly eight Commerce API tools."""

from fastapi import FastAPI, HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError

from app.core.config import get_mcp_allowed_hosts, get_mcp_path
from app.mcp.auth import MCPBearerAuthMiddleware, get_mcp_db, get_mcp_user
from app.models.cart import CartItemAddRequest
from app.models.order import OrderCancelRequest, OrderPlaceRequest, OrderPreviewRequest
from app.models.restaurant import VegType
from app.services import cart_service, order_service, restaurant_service

BASELINE_PREP_MINUTES = 15


def _estimate_restaurant_eta_minutes(user: dict, restaurant: dict) -> int:
    """Estimate restaurant ETA using Phase 2 Haversine distance and baseline prep time."""
    coords = order_service._resolve_delivery_coords(user, restaurant, None)
    distance_km = order_service._haversine_km(
        float(restaurant["lat"]),
        float(restaurant["lng"]),
        coords[0],
        coords[1],
    )
    travel_minutes = max(
        order_service.HANDOFF_BUFFER_MINUTES,
        round((distance_km / order_service.AVERAGE_DELIVERY_SPEED_KMH) * 60)
        + order_service.HANDOFF_BUFFER_MINUTES,
    )
    return BASELINE_PREP_MINUTES + travel_minutes


def _register_tools(server: MCPServer) -> None:
    """Register exactly the eight required Twiggy Genie tools on an MCPServer."""

    @server.tool()
    def search_restaurants(
        city: str,
        cuisine: str | None = None,
        veg_only: bool | None = None,
        max_price_band: int | None = None,
        min_rating: float | None = None,
        max_eta_minutes: int | None = None,
        is_open: bool | None = True,
    ) -> dict:
        """Search restaurants by city and optional cuisine, veg preference, price band, rating, and ETA."""
        db = get_mcp_db()
        user = get_mcp_user()
        result = restaurant_service.search_restaurants(
            db=db,
            city=city,
            cuisine=cuisine,
            veg_only=veg_only,
            min_rating=min_rating,
            max_price_band=max_price_band,
            is_open=is_open,
        )

        enriched: list[dict] = []
        for item in result.restaurants:
            item_dict = item.model_dump()
            eta = _estimate_restaurant_eta_minutes(user, item_dict)
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            item_dict["estimated_eta_minutes"] = eta
            item_dict["eta_is_estimate"] = True
            item_dict["eta_note"] = (
                f"Estimated using a {BASELINE_PREP_MINUTES}-minute baseline preparation time "
                f"plus Haversine travel time at {int(order_service.AVERAGE_DELIVERY_SPEED_KMH)} km/h; "
                "actual dish preparation and road travel times may vary."
            )
            enriched.append(item_dict)

        return {"count": len(enriched), "restaurants": enriched}

    @server.tool()
    def get_menu(
        restaurant_id: str,
        veg_type: VegType | None = None,
        jain_friendly: bool | None = None,
        max_price: int | None = None,
        exclude_allergens: list[str] | None = None,
        spice_level: int | None = None,
    ) -> dict:
        """Get dishes for a restaurant with optional dietary, allergen, spice, and price filters."""
        db = get_mcp_db()
        try:
            menu = restaurant_service.get_restaurant_menu(
                db=db,
                restaurant_id=restaurant_id,
                veg_type=veg_type,
                jain_friendly=jain_friendly,
                max_price=max_price,
                exclude_allergens=exclude_allergens,
                spice_level=spice_level,
            )
            return menu.model_dump()
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error

    @server.tool()
    def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
        """Add a dish to the authenticated user's cart, enforcing all diet and allergen guardrails."""
        db = get_mcp_db()
        user = get_mcp_user()
        try:
            payload = CartItemAddRequest(dish_id=dish_id, quantity=quantity)
            cart = cart_service.add_cart_item(db, user, payload)
            return cart.model_dump(mode="json")
        except ValidationError as error:
            raise ToolError(str(error)) from error
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error

    @server.tool()
    def view_cart() -> dict:
        """View the authenticated user's current cart, quantities, prices, and total."""
        db = get_mcp_db()
        user = get_mcp_user()
        cart = cart_service.get_user_cart(db, user)
        return cart.model_dump(mode="json")

    @server.tool()
    def preview_order(
        delivery_lat: float | None = None,
        delivery_lng: float | None = None,
        max_total: int | None = None,
    ) -> dict:
        """Preview order totals, ETA estimate, and receive a single-use confirmation ID without placing an order."""
        db = get_mcp_db()
        user = get_mcp_user()
        try:
            payload = OrderPreviewRequest(
                delivery_lat=delivery_lat,
                delivery_lng=delivery_lng,
                max_total=max_total,
            )
            preview = order_service.preview_order(db, user, payload)
            return preview.model_dump(mode="json")
        except ValidationError as error:
            raise ToolError(str(error)) from error
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error

    @server.tool()
    def place_order(
        confirmation_id: str,
        confirm_high_value: bool | None = None,
        max_total: int | None = None,
    ) -> dict:
        """Place an order using a valid confirmation ID. Orders above ₹2,000 require confirm_high_value=true."""
        db = get_mcp_db()
        user = get_mcp_user()
        try:
            payload = OrderPlaceRequest(
                confirmation_id=confirmation_id,
                confirm_high_value=confirm_high_value,
                max_total=max_total,
            )
            order = order_service.place_order(db, user, payload)
            return order.model_dump(mode="json")
        except ValidationError as error:
            raise ToolError(str(error)) from error
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error

    @server.tool()
    def track_order(order_id: str | None = None) -> dict:
        """Track a specific order by ID or list all orders belonging to the authenticated user."""
        db = get_mcp_db()
        user = get_mcp_user()
        try:
            if order_id:
                order = order_service.get_order(db, user, order_id)
                return order.model_dump(mode="json")
            orders = order_service.list_orders(db, user)
            return orders.model_dump(mode="json")
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error

    @server.tool()
    def cancel_order(order_id: str, reason: str | None = None) -> dict:
        """Cancel an order owned by the authenticated user if it is still in a cancellable state."""
        db = get_mcp_db()
        user = get_mcp_user()
        try:
            payload = OrderCancelRequest(reason=reason) if reason is not None else None
            order = order_service.cancel_order(db, user, order_id, payload)
            return order.model_dump(mode="json")
        except ValidationError as error:
            raise ToolError(str(error)) from error
        except HTTPException as error:
            raise ToolError(str(error.detail)) from error


def build_mcp_server() -> MCPServer:
    """Create a fresh MCPServer instance with the eight Twiggy Genie tools registered."""
    server = MCPServer(
        name="Twiggy Genie MCP",
        instructions=(
            "Remote MCP server for Twiggy Genie. All tools operate on the "
            "authenticated user's profile, cart, and orders."
        ),
    )
    _register_tools(server)
    return server


def build_transport_security() -> TransportSecuritySettings:
    """Build TransportSecuritySettings from MCP_ALLOWED_HOSTS env configuration."""
    allowed_hosts = get_mcp_allowed_hosts()
    if "*" in allowed_hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
    )


def create_mcp_asgi_app(
    fastapi_app: FastAPI | None = None,
    server: MCPServer | None = None,
) -> tuple[MCPServer, MCPBearerAuthMiddleware]:
    """Create an MCPServer and its authenticated Streamable HTTP ASGI app."""
    mcp_instance = server if server is not None else build_mcp_server()
    mcp_path = get_mcp_path()
    starlette_app = mcp_instance.streamable_http_app(
        streamable_http_path=mcp_path,
        stateless_http=True,
        json_response=True,
        transport_security=build_transport_security(),
    )
    asgi_app = MCPBearerAuthMiddleware(
        starlette_app,
        mcp_path=mcp_path,
        fastapi_app=fastapi_app,
    )
    return mcp_instance, asgi_app
