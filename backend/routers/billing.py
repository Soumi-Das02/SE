from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session, joinedload

from backend.auth import require_roles
from backend.database import generate_prefixed_id, get_db
from backend.models import BillingMaster, OrderItems, OrderMaster, UserMaster
from backend.schemas import BillingOut, InvoiceCreate, PaymentCreate
from backend.utils.audit import log_action
from backend.utils.order_flow import validate_order_transition
from backend.utils.pdf import generate_invoice_pdf

router = APIRouter(prefix="/billing", tags=["Billing & Payments"])


def serialize_invoice(inv: BillingMaster) -> BillingOut:
    order = inv.order
    patient = order.patient if order else None
    is_cancelled = inv.payment_status == "Cancelled" or (order is not None and order.status == "Cancelled")
    balance_due = 0.0 if is_cancelled else max(0.0, round(inv.amount - inv.amount_paid, 2))
    return BillingOut(
        invoice_id=inv.invoice_id,
        order_id=inv.order_id,
        patient_id=patient.patient_id if patient else "",
        patient_name=patient.name if patient else "Unknown",
        amount=inv.amount,
        amount_paid=inv.amount_paid,
        balance_due=balance_due,
        payment_mode=inv.payment_mode,
        payment_status=inv.payment_status,
        invoice_date=inv.invoice_date,
    )


def apply_invoice_payment(
    invoice: BillingMaster,
    amount: float,
    payment_mode: str,
) -> BillingMaster:
    """Validate and apply a full or partial payment to an invoice."""
    if invoice.payment_status == "Cancelled" or (invoice.order and invoice.order.status == "Cancelled"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot record payment on cancelled invoice '{invoice.invoice_id}'.",
        )

    due = round(invoice.amount - invoice.amount_paid, 2)
    if due <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invoice '{invoice.invoice_id}' is already fully paid.",
        )

    if amount <= 0 or amount > due + 0.001:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid payment amount. Must be > 0 and <= balance due (Rs. {due:.2f}).",
        )

    new_paid = round(invoice.amount_paid + amount, 2)
    invoice.payment_mode = payment_mode
    if new_paid >= invoice.amount - 0.001:
        invoice.amount_paid = invoice.amount
        invoice.payment_status = "Paid"
        if invoice.order and invoice.order.status == "Approved":
            validate_order_transition(invoice.order.order_id, invoice.order.status, "Completed")
            invoice.order.status = "Completed"
    else:
        invoice.amount_paid = new_paid
        invoice.payment_status = "Partial"
    return invoice


def _billing_query(db: Session):
    return db.query(BillingMaster).options(
        joinedload(BillingMaster.order).joinedload(OrderMaster.patient)
    )


@router.get("", response_model=List[BillingOut])
def list_invoices(
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin")),
):
    """List all billing invoices (Admin only)."""
    invoices = _billing_query(db).order_by(BillingMaster.invoice_date.desc()).all()
    return [serialize_invoice(inv) for inv in invoices]


@router.post("/invoices", response_model=BillingOut, status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Generate a billing invoice for a test order (prevents duplicate invoices, Admin only)."""
    order = (
        db.query(OrderMaster)
        .options(joinedload(OrderMaster.patient))
        .filter(OrderMaster.order_id == payload.order_id)
        .first()
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{payload.order_id}' not found.",
        )

    if order.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot generate an invoice for cancelled order '{payload.order_id}'.",
        )

    existing = db.query(BillingMaster).filter(BillingMaster.order_id == payload.order_id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invoice '{existing.invoice_id}' already exists for order '{payload.order_id}'.",
        )

    invoice_id = generate_prefixed_id(db, BillingMaster, BillingMaster.invoice_id, "INV")
    invoice = BillingMaster(
        invoice_id=invoice_id,
        order_id=order.order_id,
        amount=round(order.total_cost, 2),
        amount_paid=0.0,
        payment_mode=None,
        payment_status="Unpaid",
        invoice_date=datetime.now(),
    )
    db.add(invoice)
    log_action(
        db,
        current_user,
        "INVOICE_CREATED",
        entity_type="Invoice",
        entity_id=invoice_id,
        details=f"Created invoice for order {order.order_id}, amount {invoice.amount:.2f}.",
        success=True,
    )
    db.commit()
    created = _billing_query(db).filter(BillingMaster.invoice_id == invoice_id).first()
    return serialize_invoice(created)


@router.post("/invoices/{invoice_id}/pay", response_model=BillingOut)
def record_payment(
    invoice_id: str,
    payload: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Record a full or partial payment against an invoice (Admin only)."""
    invoice = _billing_query(db).filter(BillingMaster.invoice_id == invoice_id).first()
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice '{invoice_id}' not found.",
        )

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
    refreshed = _billing_query(db).filter(BillingMaster.invoice_id == invoice_id).first()
    return serialize_invoice(refreshed)


@router.get("/invoices/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: str,
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin")),
):
    """Download a printable PDF invoice (Admin only)."""
    invoice = (
        db.query(BillingMaster)
        .options(
            joinedload(BillingMaster.order).joinedload(OrderMaster.patient),
            joinedload(BillingMaster.order).joinedload(OrderMaster.items).joinedload(OrderItems.test),
        )
        .filter(BillingMaster.invoice_id == invoice_id)
        .first()
    )
    if not invoice:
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
