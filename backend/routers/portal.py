from datetime import datetime, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload

from backend.auth import require_roles
from backend.database import get_db
from backend.models import (
    BillingMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    ResultMaster,
    TestCatalog,
    UserMaster,
)
from backend.routers.billing import apply_invoice_payment, serialize_invoice
from backend.routers.orders import create_order_with_invoice, serialize_order_items
from backend.schemas import (
    BillingOut,
    FlagCount,
    PatientOrderCreate,
    PatientOut,
    PatientPaymentCreate,
    PortalDashboardOut,
    PortalOrderOut,
    PortalOrderResultsOut,
    PortalRecentOrder,
    PortalResultItem,
    TestOut,
)
from backend.utils.audit import log_action
from backend.utils.order_flow import validate_order_transition
from backend.utils.pdf import generate_invoice_pdf, generate_lab_report_pdf

router = APIRouter(prefix="/portal", tags=["Patient Portal"])

MAX_ACTIVE_PATIENT_BOOKINGS = 3
DUPLICATE_BOOKING_WINDOW_MINUTES = 10


def _get_portal_patient(
    current_user: UserMaster = Depends(require_roles("Patient")),
    db: Session = Depends(get_db),
) -> PatientMaster:
    """Resolve the PatientMaster record linked to the authenticated Patient user."""
    if not current_user.patient_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found.",
        )
    patient = (
        db.query(PatientMaster)
        .filter(PatientMaster.patient_id == current_user.patient_id)
        .first()
    )
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found.",
        )
    return patient


def _serialize_portal_order(order: OrderMaster) -> PortalOrderOut:
    billing = order.billing
    amount_paid = billing.amount_paid if billing else 0.0
    can_cancel = order.status == "Ordered" and amount_paid <= 0
    return PortalOrderOut(
        order_id=order.order_id,
        order_date=order.order_date,
        status=order.status,
        total_cost=order.total_cost,
        collection_type=order.collection_type,
        preferred_date=order.preferred_date,
        preferred_slot=order.preferred_slot,
        booked_by=order.booked_by,
        invoice_id=billing.invoice_id if billing else None,
        payment_status=billing.payment_status if billing else None,
        amount_paid=amount_paid,
        can_cancel=can_cancel,
        tests=serialize_order_items(order),
    )


@router.get("/me", response_model=PatientOut)
def get_my_profile(patient: PatientMaster = Depends(_get_portal_patient)):
    """Return the signed-in patient's own demographic profile."""
    return patient


@router.get("/tests", response_model=List[TestOut])
def list_portal_tests(
    q: Optional[str] = Query(default=None, description="Search by test name or sample type"),
    _patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """List available diagnostic tests from the catalog for patient self-booking."""
    query = db.query(TestCatalog)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            (TestCatalog.test_name.ilike(term))
            | (TestCatalog.sample_type.ilike(term))
            | (TestCatalog.test_id.ilike(term))
        )
    return query.order_by(TestCatalog.test_id.asc()).all()


@router.get("/orders", response_model=List[PortalOrderOut])
def list_my_orders(
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """List all orders belonging to the signed-in patient."""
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


@router.post("/orders", response_model=PortalOrderOut, status_code=status.HTTP_201_CREATED)
def book_my_tests(
    payload: PatientOrderCreate,
    current_user: UserMaster = Depends(require_roles("Patient")),
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Self-book diagnostic tests for the signed-in patient (max 3 active, deduplicated within 10 min)."""
    requested_test_ids = set(payload.test_ids)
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
            and existing.preferred_date == payload.preferred_date
            and existing.preferred_slot == payload.preferred_slot
            and existing_test_ids == requested_test_ids
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An identical booking was just created. Please check My Orders before booking again.",
            )

    if len(active_orders) >= MAX_ACTIVE_PATIENT_BOOKINGS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Maximum of {MAX_ACTIVE_PATIENT_BOOKINGS} active patient-booked orders reached. "
                "Please complete or cancel an existing booking before placing another."
            ),
        )

    created = create_order_with_invoice(
        db,
        patient_id=patient.patient_id,
        doctor_id=None,
        test_ids=payload.test_ids,
        booked_by="Patient",
        collection_type=payload.collection_type,
        preferred_date=payload.preferred_date,
        preferred_slot=payload.preferred_slot,
        actor_user=current_user,
    )
    return _serialize_portal_order(created)


@router.post("/orders/{order_id}/cancel", response_model=PortalOrderOut)
def cancel_my_order(
    order_id: str,
    current_user: UserMaster = Depends(require_roles("Patient")),
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Cancel a patient's own order if still in 'Ordered' status and no payment has been recorded."""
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
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )

    if order.status != "Ordered" or order.samples:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This order cannot be cancelled because sample collection or processing has already started.",
        )

    if order.billing and order.billing.amount_paid > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A payment has already been recorded for this order. Please contact the lab for cancellation and refund.",
        )

    validate_order_transition(order.order_id, order.status, "Cancelled")

    try:
        order.status = "Cancelled"
        if order.billing:
            order.billing.payment_status = "Cancelled"
        log_action(
            db,
            current_user,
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


@router.get("/results", response_model=List[PortalOrderResultsOut])
def get_my_approved_results(
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Return the signed-in patient's approved test results grouped by order."""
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

    grouped: List[PortalOrderResultsOut] = []
    for order in orders:
        # Strictly expose ONLY results where approval_status == "Approved"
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
            PortalOrderResultsOut(
                order_id=order.order_id,
                order_date=order.order_date,
                doctor_name=order.doctor.name if order.doctor else None,
                approval_date=latest_approval,
                results=[
                    PortalResultItem(
                        result_id=r.result_id,
                        sample_id=r.sample_id,
                        test_id=r.test_id,
                        test_name=r.test.test_name if r.test else "",
                        result_value=r.result_value,
                        unit=r.test.unit if r.test else "",
                        ref_min=r.test.ref_min if r.test else 0.0,
                        ref_max=r.test.ref_max if r.test else 0.0,
                        flag=r.flag,
                        approval_date=r.approval_date,
                        approver_name=r.approver.name if r.approver else None,
                    )
                    for r in approved_results
                ],
            )
        )
    return grouped


@router.get("/orders/{order_id}/report.pdf")
def download_my_report_pdf(
    order_id: str,
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Download the lab report PDF if the order belongs to the patient and is approved."""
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
    # Return 404 (not 403) when record belongs to another patient to prevent ID enumeration
    if not order or order.patient_id != patient.patient_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )

    if order.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order {order.order_id} is Cancelled; report PDF cannot be generated.",
        )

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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lab report PDF is not available until all results for this order are approved.",
        )

    pdf_bytes = generate_lab_report_pdf(
        order=order,
        patient=order.patient,
        doctor=order.doctor,
        results=results,
        samples=order.samples,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=LabReport_{order_id}.pdf"},
    )


@router.get("/invoices", response_model=List[BillingOut])
def list_my_invoices(
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """List all invoices belonging to the signed-in patient."""
    invoices = (
        db.query(BillingMaster)
        .join(OrderMaster, BillingMaster.order_id == OrderMaster.order_id)
        .options(joinedload(BillingMaster.order).joinedload(OrderMaster.patient))
        .filter(OrderMaster.patient_id == patient.patient_id)
        .order_by(BillingMaster.invoice_date.desc())
        .all()
    )
    return [serialize_invoice(inv) for inv in invoices]


@router.get("/invoices/{invoice_id}/pdf")
def download_my_invoice_pdf(
    invoice_id: str,
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Download an invoice PDF if it belongs to the signed-in patient."""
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
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice '{invoice_id}' not found.",
        )

    pdf_bytes = generate_invoice_pdf(
        invoice=invoice,
        order=invoice.order,
        patient=invoice.order.patient,
        items=invoice.order.items,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=Invoice_{invoice_id}.pdf"},
    )


@router.post("/invoices/{invoice_id}/pay", response_model=BillingOut)
def pay_my_invoice(
    invoice_id: str,
    payload: PatientPaymentCreate,
    current_user: UserMaster = Depends(require_roles("Patient")),
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Record a simulated Card/UPI payment on an invoice owned by the signed-in patient."""
    # SIMULATED PAYMENT: No real payment gateway is called.
    # A real payment gateway integration (e.g., Razorpay/Stripe signature verification) would go here.
    invoice = (
        db.query(BillingMaster)
        .options(joinedload(BillingMaster.order).joinedload(OrderMaster.patient))
        .filter(BillingMaster.invoice_id == invoice_id)
        .first()
    )
    if not invoice or not invoice.order or invoice.order.patient_id != patient.patient_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice '{invoice_id}' not found.",
        )

    try:
        apply_invoice_payment(invoice, payload.amount, payload.payment_mode)
        log_action(
            db,
            current_user,
            "PAYMENT_MADE",
            entity_type="Invoice",
            entity_id=invoice.invoice_id,
            details=f"Paid {payload.amount:.2f} via {payload.payment_mode} on invoice {invoice.invoice_id} (status: {invoice.payment_status}).",
            success=True,
        )
        db.commit()
        db.refresh(invoice)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return serialize_invoice(invoice)


@router.get("/dashboard", response_model=PortalDashboardOut)
def get_my_dashboard(
    patient: PatientMaster = Depends(_get_portal_patient),
    db: Session = Depends(get_db),
):
    """Return patient-scoped health and billing analytics (excluding cancelled orders)."""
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

    flag_counts = [FlagCount(flag=k, count=v) for k, v in flag_tally.items()]
    pending_reports = sum(1 for o in orders if o.status not in ("Approved", "Completed"))

    recent_orders = [
        PortalRecentOrder(
            order_id=o.order_id,
            order_date=o.order_date,
            total_cost=o.total_cost,
            status=o.status,
            test_count=len(o.items),
        )
        for o in orders[:5]
    ]

    return PortalDashboardOut(
        total_tests_taken=total_tests_taken,
        total_billed=total_billed,
        total_paid=total_paid,
        outstanding_balance=outstanding_balance,
        flag_counts=flag_counts,
        pending_reports=pending_reports,
        recent_orders=recent_orders,
    )
