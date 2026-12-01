from datetime import date, datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from backend.auth import require_roles
from backend.database import generate_prefixed_id, get_db
from backend.models import (
    BillingMaster,
    DoctorMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    TestCatalog,
    UserMaster,
)
from backend.schemas import OrderCreate, OrderItemOut, OrderOut, OrderStatusUpdate
from backend.utils.audit import log_action
from backend.utils.order_flow import get_valid_next_statuses, validate_order_transition

router = APIRouter(prefix="/orders", tags=["Orders"])


def serialize_order_items(order: OrderMaster) -> List[OrderItemOut]:
    return [
        OrderItemOut(
            id=item.id,
            test_id=item.test.test_id,
            test_name=item.test.test_name,
            price=item.test.price,
            sample_type=item.test.sample_type,
            ref_min=item.test.ref_min,
            ref_max=item.test.ref_max,
            unit=item.test.unit,
        )
        for item in order.items
        if item.test
    ]


def _serialize_order(order: OrderMaster) -> OrderOut:
    return OrderOut(
        order_id=order.order_id,
        patient_id=order.patient_id,
        patient_name=order.patient.name if order.patient else "Unknown",
        patient_phone=order.patient.phone if order.patient else "",
        doctor_id=order.doctor_id,
        doctor_name=order.doctor.name if order.doctor else None,
        order_date=order.order_date,
        total_cost=order.total_cost,
        status=order.status,
        allowed_next_statuses=get_valid_next_statuses(order.status),
        collection_type=order.collection_type,
        preferred_date=order.preferred_date,
        preferred_slot=order.preferred_slot,
        booked_by=order.booked_by,
        items=serialize_order_items(order),
    )


def _order_query(db: Session):
    return db.query(OrderMaster).options(
        joinedload(OrderMaster.patient),
        joinedload(OrderMaster.doctor),
        joinedload(OrderMaster.items).joinedload(OrderItems.test),
        joinedload(OrderMaster.billing),
    )


def create_order_with_invoice(
    db: Session,
    *,
    patient_id: str,
    doctor_id: Optional[str],
    test_ids: List[str],
    booked_by: str = "Staff",
    collection_type: str = "Lab Visit",
    preferred_date: Optional[date] = None,
    preferred_slot: Optional[str] = None,
    actor_user: Optional[UserMaster] = None,
) -> OrderMaster:
    """Shared transactional helper to create an Order_Master, Order_Items, and auto-created Billing_Master invoice."""
    patient = db.query(PatientMaster).filter(PatientMaster.patient_id == patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found.",
        )

    cleaned_doctor_id = doctor_id.strip() if doctor_id else None
    if cleaned_doctor_id:
        doctor = db.query(DoctorMaster).filter(DoctorMaster.doctor_id == cleaned_doctor_id).first()
        if not doctor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Referring doctor '{cleaned_doctor_id}' not found.",
            )

    tests = db.query(TestCatalog).filter(TestCatalog.test_id.in_(test_ids)).all()
    found_map = {t.test_id: t for t in tests}
    missing = [tid for tid in test_ids if tid not in found_map]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invalid test ID(s): {', '.join(missing)}",
        )

    total_cost = round(sum(found_map[tid].price for tid in test_ids), 2)
    order_id = generate_prefixed_id(db, OrderMaster, OrderMaster.order_id, "ORD")
    now = datetime.now()

    order = OrderMaster(
        order_id=order_id,
        patient_id=patient.patient_id,
        doctor_id=cleaned_doctor_id,
        order_date=now,
        total_cost=total_cost,
        status="Ordered",
        collection_type=collection_type,
        preferred_date=preferred_date,
        preferred_slot=preferred_slot,
        booked_by=booked_by,
    )
    db.add(order)
    db.flush()

    for tid in test_ids:
        db.add(OrderItems(order_id=order_id, test_id=tid))

    # Automatically create an Unpaid invoice for the new order (1 invoice per order).
    invoice_id = generate_prefixed_id(db, BillingMaster, BillingMaster.invoice_id, "INV")
    db.add(
        BillingMaster(
            invoice_id=invoice_id,
            order_id=order_id,
            amount=total_cost,
            amount_paid=0.0,
            payment_mode=None,
            payment_status="Unpaid",
            invoice_date=now,
        )
    )

    log_action(
        db,
        actor_user,
        "ORDER_CREATED",
        entity_type="Order",
        entity_id=order_id,
        details=f"Total {total_cost:.2f}, {len(test_ids)} test(s), booked by {booked_by}.",
        success=True,
    )
    log_action(
        db,
        actor_user,
        "INVOICE_CREATED",
        entity_type="Invoice",
        entity_id=invoice_id,
        details=f"Auto-generated invoice for order {order_id}, amount {total_cost:.2f}.",
        success=True,
    )

    db.commit()
    return _order_query(db).filter(OrderMaster.order_id == order_id).first()


@router.get("", response_model=List[OrderOut])
def list_orders(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    patient_id: Optional[str] = Query(default=None),
    booked_by: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician", "Doctor")),
):
    """List test orders with optional status, patient, or booked_by filter."""
    query = _order_query(db)
    if status_filter and status_filter.strip():
        query = query.filter(OrderMaster.status == status_filter.strip())
    if patient_id and patient_id.strip():
        query = query.filter(OrderMaster.patient_id == patient_id.strip())
    if booked_by and booked_by.strip():
        query = query.filter(OrderMaster.booked_by == booked_by.strip())
    orders = query.order_by(OrderMaster.order_date.desc()).all()
    return [_serialize_order(o) for o in orders]


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: str,
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician", "Doctor")),
):
    """Retrieve full details for a single test order."""
    order = _order_query(db).filter(OrderMaster.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order '{order_id}' not found.")
    return _serialize_order(order)


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """Create a new staff-booked test order and auto-generate its invoice."""
    created = create_order_with_invoice(
        db,
        patient_id=payload.patient_id,
        doctor_id=payload.doctor_id,
        test_ids=payload.test_ids,
        booked_by="Staff",
        collection_type=payload.collection_type,
        preferred_date=payload.preferred_date,
        preferred_slot=payload.preferred_slot,
        actor_user=current_user,
    )
    return _serialize_order(created)


@router.patch("/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: str,
    payload: OrderStatusUpdate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """Update the workflow status of an order using the enforced state transition table."""
    order = _order_query(db).filter(OrderMaster.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order '{order_id}' not found.")

    validate_order_transition(order.order_id, order.status, payload.status)

    if payload.status == "Cancelled" and order.billing:
        if order.billing.amount_paid > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Order {order.order_id} has a recorded payment and cannot be cancelled.",
            )
        order.billing.payment_status = "Cancelled"

    old_status = order.status
    order.status = payload.status
    action_name = "ORDER_CANCELLED" if payload.status == "Cancelled" else "ORDER_STATUS_CHANGED"
    log_action(
        db,
        current_user,
        action_name,
        entity_type="Order",
        entity_id=order.order_id,
        details=f"Status changed from '{old_status}' to '{payload.status}'.",
        success=True,
    )
    db.commit()
    db.refresh(order)
    return _serialize_order(order)
