from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.models import (
    BillingMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    ResultMaster,
    TestCatalog,
    UserMaster,
)
from core.order_flow import validate_order_transition
from core.pdf import generate_invoice_pdf, generate_lab_report_pdf
from core.services.billing import apply_invoice_payment, serialize_invoice
from core.services.orders import create_order_with_invoice, serialize_order_items
from core.services.patients import serialize_patient
from core.services.tests import serialize_test
from core.validators import PatientOrderCreate, PatientPaymentCreate, validate_model

MAX_ACTIVE_PATIENT_BOOKINGS = 3
DUPLICATE_BOOKING_WINDOW_MINUTES = 10


def _resolve_portal_context(
    db: Session,
    current_user: Any,
    target: str,
) -> Tuple[UserMaster, PatientMaster]:
    actor = require_roles(db, current_user, "Patient", target=target)
    if not actor.patient_id:
        raise ServiceError(404, "Patient profile not found.")
    patient = (
        db.query(PatientMaster)
        .filter(PatientMaster.patient_id == actor.patient_id)
        .first()
    )
    if not patient:
        raise ServiceError(404, "Patient profile not found.")
    return actor, patient


def _serialize_portal_order(order: OrderMaster) -> Dict[str, Any]:
    billing = order.billing
    amount_paid = billing.amount_paid if billing else 0.0
    can_cancel = order.status == "Ordered" and amount_paid <= 0
    return {
        "order_id": order.order_id,
        "order_date": order.order_date.isoformat(),
        "status": order.status,
        "total_cost": order.total_cost,
        "collection_type": order.collection_type,
        "preferred_date": order.preferred_date.isoformat() if order.preferred_date else None,
        "preferred_slot": order.preferred_slot,
        "booked_by": order.booked_by,
        "invoice_id": billing.invoice_id if billing else None,
        "payment_status": billing.payment_status if billing else None,
        "amount_paid": amount_paid,
        "can_cancel": can_cancel,
        "tests": serialize_order_items(order),
    }


def get_my_profile(db: Session, current_user: Any) -> Dict[str, Any]:
    """Return the signed-in patient's own demographic profile."""
    _, patient = _resolve_portal_context(db, current_user, "portal:me")
    return serialize_patient(patient)


def list_portal_tests(
    db: Session,
    current_user: Any,
    q: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List available diagnostic tests from the catalog for patient self-booking."""
    _resolve_portal_context(db, current_user, "portal:tests")
    query = db.query(TestCatalog)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            (TestCatalog.test_name.ilike(term))
            | (TestCatalog.sample_type.ilike(term))
            | (TestCatalog.test_id.ilike(term))
        )
    return [serialize_test(t) for t in query.order_by(TestCatalog.test_id.asc()).all()]


def list_my_orders(db: Session, current_user: Any) -> List[Dict[str, Any]]:
    """List all orders belonging to the signed-in patient."""
    _, patient = _resolve_portal_context(db, current_user, "portal:orders:list")
    orders = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.items).joinedload(OrderItems.test),
            joinedload(OrderMaster.billing),
        )
        .filter(OrderMaster.patient_id == patient.patient_id)
        .order_by(OrderMaster.order_date.desc())
        .all()
    )
    return [_serialize_portal_order(o) for o in orders]


def book_my_tests(
    db: Session,
    current_user: Any,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Self-book diagnostic tests for the signed-in patient (max 3 active, deduplicated within 10 min)."""
    actor, patient = _resolve_portal_context(db, current_user, "portal:orders:create")
    validated = validate_model(PatientOrderCreate, payload)

    requested_test_ids = set(validated.test_ids)
    recent_cutoff = datetime.now() - timedelta(minutes=DUPLICATE_BOOKING_WINDOW_MINUTES)

    active_orders = (
        db.query(OrderMaster)
        .options(joinedload(OrderMaster.items))
        .filter(
            OrderMaster.patient_id == patient.patient_id,
            OrderMaster.booked_by == "Patient",
            OrderMaster.status.notin_(["Completed", "Cancelled"]),
        )
        .all()
    )

    for existing in active_orders:
        existing_test_ids = {item.test_id for item in existing.items}
        if (
            existing.order_date is not None
            and existing.order_date >= recent_cutoff
            and existing.preferred_date == validated.preferred_date
            and existing.preferred_slot == validated.preferred_slot
            and existing_test_ids == requested_test_ids
        ):
            raise ServiceError(
                409,
                "An identical booking was just created. Please check My Orders before booking again.",
            )

    if len(active_orders) >= MAX_ACTIVE_PATIENT_BOOKINGS:
        raise ServiceError(
            400,
            (
                f"Maximum of {MAX_ACTIVE_PATIENT_BOOKINGS} active patient-booked orders reached. "
                "Please complete or cancel an existing booking before placing another."
            ),
        )

    created = create_order_with_invoice(
        db,
        patient_id=patient.patient_id,
        doctor_id=None,
        test_ids=validated.test_ids,
        booked_by="Patient",
        collection_type=validated.collection_type,
        preferred_date=validated.preferred_date,
        preferred_slot=validated.preferred_slot,
        actor_user=actor,
    )
    return _serialize_portal_order(created)


def cancel_my_order(
    db: Session,
    current_user: Any,
    order_id: str,
) -> Dict[str, Any]:
    """Cancel a patient's own order if still in 'Ordered' status and unpaid."""
    actor, patient = _resolve_portal_context(db, current_user, f"portal:orders:cancel:{order_id}")
    order = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.items).joinedload(OrderItems.test),
            joinedload(OrderMaster.billing),
            joinedload(OrderMaster.samples),
        )
        .filter(OrderMaster.order_id == order_id)
        .first()
    )
    if not order or order.patient_id != patient.patient_id:
        raise ServiceError(404, f"Order '{order_id}' not found.")

    if order.status != "Ordered" or order.samples:
        raise ServiceError(
            400,
            "This order cannot be cancelled because sample collection or processing has already started.",
        )

    if order.billing and order.billing.amount_paid > 0:
        raise ServiceError(
            400,
            "A payment has already been recorded for this order. Please contact the lab for cancellation and refund.",
        )

    validate_order_transition(order.order_id, order.status, "Cancelled")

    try:
        order.status = "Cancelled"
        if order.billing:
            order.billing.payment_status = "Cancelled"
        log_action(
            db,
            actor,
            "ORDER_CANCELLED",
            entity_type="Order",
            entity_id=order.order_id,
            details="Cancelled unpaid order via Patient Portal.",
            success=True,
        )
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise

    return _serialize_portal_order(order)


def get_my_approved_results(db: Session, current_user: Any) -> List[Dict[str, Any]]:
    """Return the signed-in patient's approved test results grouped by order."""
    _, patient = _resolve_portal_context(db, current_user, "portal:results")
    orders = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.doctor),
            joinedload(OrderMaster.results).joinedload(ResultMaster.test),
            joinedload(OrderMaster.results).joinedload(ResultMaster.approver),
        )
        .filter(
            OrderMaster.patient_id == patient.patient_id,
            OrderMaster.status != "Cancelled",
        )
        .order_by(OrderMaster.order_date.desc())
        .all()
    )

    grouped: List[Dict[str, Any]] = []
    for order in orders:
        approved_results = sorted(
            (r for r in order.results if r.approval_status == "Approved"),
            key=lambda r: r.result_id,
        )
        if not approved_results:
            continue

        latest_approval = max(
            (r.approval_date for r in approved_results if r.approval_date is not None),
            default=None,
        )
        grouped.append(
            {
                "order_id": order.order_id,
                "order_date": order.order_date.isoformat(),
                "doctor_name": order.doctor.name if order.doctor else None,
                "approval_date": latest_approval.isoformat() if latest_approval else None,
                "results": [
                    {
                        "result_id": r.result_id,
                        "sample_id": r.sample_id,
                        "test_id": r.test_id,
                        "test_name": r.test.test_name if r.test else "",
                        "result_value": r.result_value,
                        "unit": r.test.unit if r.test else "",
                        "ref_min": r.test.ref_min if r.test else 0.0,
                        "ref_max": r.test.ref_max if r.test else 0.0,
                        "flag": r.flag,
                        "approval_date": r.approval_date.isoformat() if r.approval_date else None,
                        "approver_name": r.approver.name if r.approver else None,
                    }
                    for r in approved_results
                ],
            }
        )
    return grouped


def download_my_report_pdf(db: Session, current_user: Any, order_id: str) -> bytes:
    """Download the lab report PDF if the order belongs to the patient and is approved."""
    _, patient = _resolve_portal_context(db, current_user, f"portal:report_pdf:{order_id}")
    order = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.patient),
            joinedload(OrderMaster.doctor),
            joinedload(OrderMaster.items),
            joinedload(OrderMaster.samples),
        )
        .filter(OrderMaster.order_id == order_id)
        .first()
    )
    if not order or order.patient_id != patient.patient_id:
        raise ServiceError(404, f"Order '{order_id}' not found.")

    if order.status == "Cancelled":
        raise ServiceError(400, f"Order {order.order_id} is Cancelled; report PDF cannot be generated.")

    results = (
        db.query(ResultMaster)
        .options(joinedload(ResultMaster.test), joinedload(ResultMaster.approver))
        .filter(ResultMaster.order_id == order_id)
        .order_by(ResultMaster.result_id.asc())
        .all()
    )
    ordered_test_ids = {item.test_id for item in order.items}
    approved_test_ids = {r.test_id for r in results if r.approval_status == "Approved"}

    if (
        not results
        or not ordered_test_ids.issubset(approved_test_ids)
        or any(r.approval_status != "Approved" for r in results)
    ):
        raise ServiceError(
            400,
            "Lab report PDF is not available until all results for this order are approved.",
        )

    return generate_lab_report_pdf(
        order=order,
        patient=order.patient,
        doctor=order.doctor,
        results=results,
        samples=order.samples,
    )


def list_my_invoices(db: Session, current_user: Any) -> List[Dict[str, Any]]:
    """List all invoices belonging to the signed-in patient."""
    _, patient = _resolve_portal_context(db, current_user, "portal:invoices:list")
    invoices = (
        db.query(BillingMaster)
        .join(OrderMaster, BillingMaster.order_id == OrderMaster.order_id)
        .options(joinedload(BillingMaster.order).joinedload(OrderMaster.patient))
        .filter(OrderMaster.patient_id == patient.patient_id)
        .order_by(BillingMaster.invoice_date.desc())
        .all()
    )
    return [serialize_invoice(inv) for inv in invoices]


def download_my_invoice_pdf(db: Session, current_user: Any, invoice_id: str) -> bytes:
    """Download an invoice PDF if it belongs to the signed-in patient."""
    _, patient = _resolve_portal_context(db, current_user, f"portal:invoice_pdf:{invoice_id}")
    invoice = (
        db.query(BillingMaster)
        .options(
            joinedload(BillingMaster.order).joinedload(OrderMaster.patient),
            joinedload(BillingMaster.order).joinedload(OrderMaster.items).joinedload(OrderItems.test),
        )
        .filter(BillingMaster.invoice_id == invoice_id)
        .first()
    )
    if not invoice or not invoice.order or invoice.order.patient_id != patient.patient_id:
        raise ServiceError(404, f"Invoice '{invoice_id}' not found.")

    return generate_invoice_pdf(
        invoice=invoice,
        order=invoice.order,
        patient=invoice.order.patient,
        items=invoice.order.items,
    )


def pay_my_invoice(
    db: Session,
    current_user: Any,
    invoice_id: str,
    amount: float,
    payment_mode: str,
) -> Dict[str, Any]:
    """Record a simulated Card/UPI payment on an invoice owned by the signed-in patient."""
    actor, patient = _resolve_portal_context(db, current_user, f"portal:invoices:pay:{invoice_id}")
    validated = validate_model(PatientPaymentCreate, {"amount": amount, "payment_mode": payment_mode})

    invoice = (
        db.query(BillingMaster)
        .options(joinedload(BillingMaster.order).joinedload(OrderMaster.patient))
        .filter(BillingMaster.invoice_id == invoice_id)
        .first()
    )
    if not invoice or not invoice.order or invoice.order.patient_id != patient.patient_id:
        raise ServiceError(404, f"Invoice '{invoice_id}' not found.")

    try:
        apply_invoice_payment(invoice, validated.amount, validated.payment_mode)
        log_action(
            db,
            actor,
            "PAYMENT_MADE",
            entity_type="Invoice",
            entity_id=invoice.invoice_id,
            details=f"Paid {validated.amount:.2f} via {validated.payment_mode} on invoice {invoice.invoice_id} (status: {invoice.payment_status}).",
            success=True,
        )
        db.commit()
        db.refresh(invoice)
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return serialize_invoice(invoice)


def get_my_dashboard(db: Session, current_user: Any) -> Dict[str, Any]:
    """Return patient-scoped health and billing analytics (excluding cancelled orders)."""
    _, patient = _resolve_portal_context(db, current_user, "portal:dashboard")
    orders = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.items),
            joinedload(OrderMaster.results),
            joinedload(OrderMaster.billing),
        )
        .filter(
            OrderMaster.patient_id == patient.patient_id,
            OrderMaster.status != "Cancelled",
        )
        .order_by(OrderMaster.order_date.desc())
        .all()
    )

    total_tests_taken = sum(len(o.items) for o in orders)
    invoices = [
        o.billing
        for o in orders
        if o.billing is not None and o.billing.payment_status != "Cancelled"
    ]
    total_billed = round(sum(inv.amount for inv in invoices), 2)
    total_paid = round(sum(inv.amount_paid for inv in invoices), 2)
    outstanding_balance = round(max(0.0, total_billed - total_paid), 2)

    flag_tally = {"Low": 0, "Normal": 0, "High": 0}
    for o in orders:
        for res in o.results:
            if res.approval_status == "Approved" and res.flag in flag_tally:
                flag_tally[res.flag] += 1

    flag_counts = [{"flag": k, "count": v} for k, v in flag_tally.items()]
    pending_reports = sum(1 for o in orders if o.status not in ("Approved", "Completed"))

    recent_orders = [
        {
            "order_id": o.order_id,
            "order_date": o.order_date.isoformat(),
            "total_cost": o.total_cost,
            "status": o.status,
            "test_count": len(o.items),
        }
        for o in orders[:5]
    ]

    return {
        "total_tests_taken": total_tests_taken,
        "total_billed": total_billed,
        "total_paid": total_paid,
        "outstanding_balance": outstanding_balance,
        "flag_counts": flag_counts,
        "pending_reports": pending_reports,
        "recent_orders": recent_orders,
    }
