from typing import Dict, List
from fastapi import HTTPException, status

ORDER_TRANSITIONS: Dict[str, List[str]] = {
    "Ordered": ["Sample Collected", "Cancelled"],
    "Sample Collected": ["Results Entered"],
    "Results Entered": ["Approved"],
    "Approved": ["Completed"],
    "Completed": [],
    "Cancelled": [],
}

TERMINAL_ORDER_STATUSES = ("Completed", "Cancelled")


def get_valid_next_statuses(current_status: str) -> List[str]:
    """Return the list of valid next statuses for a given order status."""
    return list(ORDER_TRANSITIONS.get(current_status, []))


def validate_order_transition(order_id: str, current_status: str, target_status: str) -> None:
    """Validate an order status transition or raise HTTP 400 with a clear message."""
    allowed = ORDER_TRANSITIONS.get(current_status, [])
    if target_status in allowed:
        return

    if current_status in TERMINAL_ORDER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order {order_id} is {current_status} and cannot be changed to {target_status}.",
        )

    if target_status == current_status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order {order_id} is already in '{current_status}' status.",
        )

    allowed_str = ", ".join(allowed) if allowed else "none"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"Order {order_id} cannot transition from '{current_status}' to '{target_status}'. "
            f"Allowed next status(es): {allowed_str}."
        ),
    )
