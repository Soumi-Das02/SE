from datetime import date, datetime
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session, joinedload

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import (
    BillingMaster,
    DoctorMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    TestCatalog,
    UserMaster,
)
from core.order_flow import get_valid_next_statuses, validate_order_transition
from core.validators import OrderCreate, OrderStatusUpdate, validate_model


def serialize_order_items(order: OrderMaster) -> List[Dict[str, Any]]:
    return [
        {
            "id": item.id,
            "test_id": item.test.test_id,
            "test_name": item.test.test_name,
            "price": item.test.price,
            "sample_type": item.test.sample_type,
            "ref_min": item.test.ref_min,
            "ref_max": item.test.ref_max,
            "unit": item.test.unit,
        }
        for item in order.items
        if item.test
    ]


def serialize_order(order: OrderMaster) -> Dict[str, Any]:
    return {
        "order_id": order.order_id,
        "patient_id": order.patient_id,
        "patient_name": order.patient.name if order.patient else "Unknown",
        "patient_phone": order.patient.phone if order.patient else "",
        "doctor_id": order.doctor_id,
        "doctor_name": order.doctor.name if order.doctor else None,
        "order_date": order.order_date.isoformat(),
        "total_cost": order.total_cost,
        "status": order.status,
        "allowed_next_statuses": get_valid_next_statuses(order.status),
        "collection_type": order.collection_type,
        "preferred_date": order.preferred_date.isoformat() if order.preferred_date else None,
        "preferred_slot": order.preferred_slot,
        "booked_by": order.booked_by,
        "items": serialize_order_items(order),
    }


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
    """Shared transactional helper to create Order_Master, Order_Items, and auto-created Billing_Master invoice."""
    patient = db.query(PatientMaster).filter(PatientMaster.patient_id == patient_id).first()
    if not patient:
        raise ServiceError(404, f"Patient '{patient_id}' not found.")

    cleaned_doctor_id = doctor_id.strip() if doctor_id else None
    if cleaned_doctor_id:
        doctor = db.query(DoctorMaster).filter(DoctorMaster.doctor_id == cleaned_doctor_id).first()
        if not doctor:
            raise ServiceError(404, f"Referring doctor '{cleaned_doctor_id}' not found.")

    tests = db.query(TestCatalog).filter(TestCatalog.test_id.in_(test_ids)).all()
    found_map = {t.test_id: t for t in tests}
    missing = [tid for tid in test_ids if tid not in found_map]
    if missing:
        raise ServiceError(404, f"Invalid test ID(s): {', '.join(missing)}")

    total_cost = round(sum(found_map[tid].price for tid in test_ids), 2)
    try:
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
    except Exception:
        db.rollback()
        raise


def list_orders(
    db: Session,
    current_user: Any,
    status: Optional[str] = None,
    patient_id: Optional[str] = None,
    booked_by: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List test orders with optional status, patient, or booked_by filter."""
    require_roles(db, current_user, "Admin", "Lab Technician", "Doctor", target="orders:list")
    query = _order_query(db)
    if status and status.strip():
        query = query.filter(OrderMaster.status == status.strip())
    if patient_id and patient_id.strip():
        query = query.filter(OrderMaster.patient_id == patient_id.strip())
    if booked_by and booked_by.strip():
        query = query.filter(OrderMaster.booked_by == booked_by.strip())
    orders = query.order_by(OrderMaster.order_date.desc()).all()
    return [serialize_order(o) for o in orders]


def get_order(db: Session, current_user: Any, order_id: str) -> Dict[str, Any]:
    """Retrieve full details for a single test order."""
    require_roles(db, current_user, "Admin", "Lab Technician", "Doctor", target=f"orders:get:{order_id}")
    order = _order_query(db).filter(OrderMaster.order_id == order_id).first()
    if not order:
        raise ServiceError(404, f"Order '{order_id}' not found.")
    return serialize_order(order)


def create_order(db: Session, current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new staff-booked test order and auto-generate its invoice."""
    actor = require_roles(db, current_user, "Admin", "Lab Technician", target="orders:create")
    validated = validate_model(OrderCreate, payload)

    created = create_order_with_invoice(
        db,
        patient_id=validated.patient_id,
        doctor_id=validated.doctor_id,
        test_ids=validated.test_ids,
        booked_by="Staff",
        collection_type=validated.collection_type,
        preferred_date=validated.preferred_date,
        preferred_slot=validated.preferred_slot,
        actor_user=actor,
    )
    return serialize_order(created)


def update_order_status(
    db: Session,
    current_user: Any,
    order_id: str,
    status_value: str,
) -> Dict[str, Any]:
    """Update the workflow status of an order using the enforced transition table."""
    actor = require_roles(db, current_user, "Admin", "Lab Technician", target=f"orders:status:{order_id}")
    validated = validate_model(OrderStatusUpdate, {"status": status_value})

    order = _order_query(db).filter(OrderMaster.order_id == order_id).first()
    if not order:
        raise ServiceError(404, f"Order '{order_id}' not found.")

    validate_order_transition(order.order_id, order.status, validated.status)

    if validated.status == "Cancelled" and order.billing:
        if order.billing.amount_paid > 0:
            raise ServiceError(
                400,
                f"Order {order.order_id} has a recorded payment and cannot be cancelled.",
            )
        order.billing.payment_status = "Cancelled"

    old_status = order.status
    order.status = validated.status
    action_name = "ORDER_CANCELLED" if validated.status == "Cancelled" else "ORDER_STATUS_CHANGED"
    log_action(
        db,
        actor,
        action_name,
        entity_type="Order",
        entity_id=order.order_id,
        details=f"Status changed from '{old_status}' to '{validated.status}'.",
        success=True,
    )
    db.commit()
    db.refresh(order)
    return serialize_order(order)
