"""Managed, recoverable background simulator for order lifecycle transitions.

Transitions:
    PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED

Cancelled orders are never transitioned because every database update is
conditioned on the exact expected non-cancelled status.
"""

import asyncio
from datetime import datetime, timedelta, timezone

from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.core.config import (
    get_order_simulator_enabled,
    get_order_simulator_step_seconds,
)
from app.core.database import get_database
from app.models.order import OrderStatus

NEXT_STATUS: dict[str, OrderStatus] = {
    OrderStatus.PLACED.value: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED.value: OrderStatus.PREPARING,
    OrderStatus.PREPARING.value: OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.OUT_FOR_DELIVERY.value: OrderStatus.DELIVERED,
}


def step_due_orders(db: Database, now: datetime | None = None) -> int:
    """Advance all non-cancelled orders whose next_transition_at is due.

    Returns the number of orders transitioned in this tick.
    """
    current_time = now if now is not None else datetime.now(timezone.utc)
    step_seconds = get_order_simulator_step_seconds()

    due_orders = list(
        db.orders.find(
            {
                "status": {"$in": list(NEXT_STATUS.keys())},
                "next_transition_at": {"$lte": current_time},
            },
            {"order_id": 1, "status": 1},
        )
    )

    transitioned = 0
    for order in due_orders:
        current_status = order["status"]
        next_status = NEXT_STATUS.get(current_status)
        if next_status is None:
            continue

        update_fields: dict = {
            "status": next_status.value,
            "updated_at": current_time,
        }
        if next_status == OrderStatus.DELIVERED:
            update_fields["delivered_at"] = current_time
            update_fields["next_transition_at"] = None
        else:
            update_fields["next_transition_at"] = current_time + timedelta(
                seconds=step_seconds
            )

        updated = db.orders.find_one_and_update(
            {
                "order_id": order["order_id"],
                "status": current_status,
            },
            {
                "$set": update_fields,
                "$push": {
                    "status_history": {
                        "status": next_status.value,
                        "at": current_time,
                    }
                },
            },
        )
        if updated is not None:
            transitioned += 1

    return transitioned


class OrderSimulator:
    """Lifecycle-managed asyncio background worker for order status transitions."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_event: asyncio.Event | None = None

    async def _run_loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                db = get_database()
                step_due_orders(db)
            except (PyMongoError, RuntimeError, OSError):
                pass

            poll_interval = min(0.5, max(0.05, get_order_simulator_step_seconds() / 2.0))
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_interval)
            except asyncio.TimeoutError:
                continue

    def start(self) -> None:
        """Start the managed simulator loop if enabled and not already running."""
        if not get_order_simulator_enabled():
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        """Gracefully stop the simulator task on application shutdown."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


order_simulator = OrderSimulator()
