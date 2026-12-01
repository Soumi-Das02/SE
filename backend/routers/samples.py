from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from backend.auth import require_roles
from backend.database import generate_prefixed_id, get_db
from backend.models import OrderMaster, SampleMaster, UserMaster
from backend.schemas import SampleCreate, SampleOut
from backend.utils.audit import log_action
from backend.utils.order_flow import validate_order_transition

router = APIRouter(prefix="/samples", tags=["Samples"])


def _serialize_sample(sample: SampleMaster) -> SampleOut:
    order = sample.order
    patient = order.patient if order else None
    return SampleOut(
        sample_id=sample.sample_id,
        order_id=sample.order_id,
        patient_id=order.patient_id if order else "",
        patient_name=patient.name if patient else "Unknown",
        sample_type=sample.sample_type,
        collection_time=sample.collection_time,
        status=sample.status,
    )


@router.get("", response_model=List[SampleOut])
def list_samples(
    order_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """List collected laboratory samples."""
    query = db.query(SampleMaster).options(
        joinedload(SampleMaster.order).joinedload(OrderMaster.patient)
    )
    if order_id and order_id.strip():
        query = query.filter(SampleMaster.order_id == order_id.strip())
    samples = query.order_by(SampleMaster.collection_time.desc()).all()
    return [_serialize_sample(s) for s in samples]


@router.post("", response_model=SampleOut, status_code=status.HTTP_201_CREATED)
def record_sample(
    payload: SampleCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """Record a collected sample against an existing order and update order status."""
    order = (
        db.query(OrderMaster)
        .options(joinedload(OrderMaster.patient))
        .filter(OrderMaster.order_id == payload.order_id)
        .first()
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{payload.order_id}' does not exist.",
        )

    if order.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order {order.order_id} is Cancelled and cannot have a sample collected.",
        )

    if order.status in ("Approved", "Completed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order {order.order_id} is {order.status} and cannot accept new samples.",
        )

    if order.status == "Ordered":
        validate_order_transition(order.order_id, order.status, "Sample Collected")
        order.status = "Sample Collected"

    sample_id = generate_prefixed_id(db, SampleMaster, SampleMaster.sample_id, "SMP")
    sample = SampleMaster(
        sample_id=sample_id,
        order_id=order.order_id,
        sample_type=payload.sample_type,
        collection_time=payload.collection_time or datetime.now(),
        status=payload.status,
    )
    db.add(sample)
    log_action(
        db,
        current_user,
        "SAMPLE_COLLECTED",
        entity_type="Sample",
        entity_id=sample_id,
        details=f"Collected {sample.sample_type} sample for order {order.order_id}.",
        success=True,
    )

    db.commit()
    db.refresh(sample)
    return _serialize_sample(sample)
