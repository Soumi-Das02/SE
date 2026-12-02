from datetime import datetime
from typing import Any, Dict, List
from sqlalchemy.orm import Session, joinedload

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import BillingMaster, OrderItems, OrderMaster
from core.order_flow import validate_order_transition
from core.pdf import generate_invoice_pdf
from core.validators import InvoiceCreate, PaymentCreate, validate_model


def serialize_invoice(inv: BillingMaster) -> Dict[str, Any]:
    order = inv.order
    patient = order.patient if order else None
    is_cancelled = inv.payment_status == "Cancelled" or (order is not None and order.status == "Cancelled")
    balance_due = 0.0 if is_cancelled else max(0.0, round(inv.amount - inv.amount_paid, 2))
    return {
        "invoice_id": inv.invoice_id,
        "order_id": inv.order_id,
        "patient_id": patient.patient_id if patient else "",
        "patient_name": patient.name if patient else "Unknown",
        "amount": inv.amount,
        "amount_paid": inv.amount_paid,
        "balance_due": balance_due,
        "payment_mode": inv.payment_mode,
        "payment_status": inv.payment_status,
        "invoice_date": inv.invoice_date.isoformat(),
    }


def apply_invoice_payment(
    invoice: BillingMaster,
    amount: float,
    payment_mode: str,
) -> BillingMaster:
    """Validate and apply a full or partial payment to an invoice."""
    if invoice.payment_status == "Cancelled" or (invoice.order and invoice.order.status == "Cancelled"):
        raise ServiceError(400, f"Cannot record payment on cancelled invoice '{invoice.invoice_id}'.")

    due = round(invoice.amount - invoice.amount_paid, 2)
    if due <= 0:
        raise ServiceError(400, f"Invoice '{invoice.invoice_id}' is already fully paid.")

    if amount <= 0 or amount > due + 0.001:
        raise ServiceError(
            400,
            f"Invalid payment amount. Must be > 0 and <= balance due (Rs. {due:.2f}).",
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


def list_invoices(db: Session, current_user: Any) -> List[Dict[str, Any]]:
    """List all billing invoices (Admin only)."""
    require_roles(db, current_user, "Admin", target="billing:list")
    invoices = _billing_query(db).order_by(BillingMaster.invoice_date.desc()).all()
    return [serialize_invoice(inv) for inv in invoices]


def create_invoice(db: Session, current_user: Any, order_id: str) -> Dict[str, Any]:
    """Generate a billing invoice for a test order (prevents duplicate invoices, Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"billing:create:{order_id}")
    validated = validate_model(InvoiceCreate, {"order_id": order_id})

    order = (
        db.query(OrderMaster)
        .options(joinedload(OrderMaster.patient))
        .filter(OrderMaster.order_id == validated.order_id)
        .first()
    )
    if not order:
        raise ServiceError(404, f"Order '{validated.order_id}' not found.")

    if order.status == "Cancelled":
        raise ServiceError(400, f"Cannot generate an invoice for cancelled order '{validated.order_id}'.")

    existing = db.query(BillingMaster).filter(BillingMaster.order_id == validated.order_id).first()
    if existing:
        raise ServiceError(409, f"Invoice '{existing.invoice_id}' already exists for order '{validated.order_id}'.")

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
        actor,
        "INVOICE_CREATED",
        entity_type="Invoice",
        entity_id=invoice_id,
        details=f"Created invoice for order {order.order_id}, amount {invoice.amount:.2f}.",
        success=True,
    )
    db.commit()
    created = _billing_query(db).filter(BillingMaster.invoice_id == invoice_id).first()
    return serialize_invoice(created)


def record_payment(
    db: Session,
    current_user: Any,
    invoice_id: str,
    amount: float,
    payment_mode: str,
) -> Dict[str, Any]:
    """Record a full or partial payment against an invoice (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"billing:pay:{invoice_id}")
    validated = validate_model(PaymentCreate, {"amount": amount, "payment_mode": payment_mode})

    invoice = _billing_query(db).filter(BillingMaster.invoice_id == invoice_id).first()
    if not invoice:
        raise ServiceError(404, f"Invoice '{invoice_id}' not found.")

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
    refreshed = _billing_query(db).filter(BillingMaster.invoice_id == invoice_id).first()
    return serialize_invoice(refreshed)


def download_invoice_pdf(db: Session, current_user: Any, invoice_id: str) -> bytes:
    """Download a printable PDF invoice as bytes (Admin only)."""
    require_roles(db, current_user, "Admin", target=f"billing:pdf:{invoice_id}")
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
        raise ServiceError(404, f"Invoice '{invoice_id}' not found.")

    return generate_invoice_pdf(
        invoice=invoice,
        order=invoice.order,
        patient=invoice.order.patient,
        items=invoice.order.items,
    )
