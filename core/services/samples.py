from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session, joinedload

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import OrderMaster, SampleMaster
from core.order_flow import validate_order_transition
from core.validators import SampleCreate, validate_model


def serialize_sample(sample: SampleMaster) -> Dict[str, Any]:
    order = sample.order
    patient = order.patient if order else None
    return {
        "sample_id": sample.sample_id,
        "order_id": sample.order_id,
        "patient_id": order.patient_id if order else "",
        "patient_name": patient.name if patient else "Unknown",
        "sample_type": sample.sample_type,
        "collection_time": sample.collection_time.isoformat(),
        "status": sample.status,
    }


def list_samples(
    db: Session,
    current_user: Any,
    order_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List collected laboratory samples."""
    require_roles(db, current_user, "Admin", "Lab Technician", target="samples:list")
    query = db.query(SampleMaster).options(
        joinedload(SampleMaster.order).joinedload(OrderMaster.patient)
    )
    if order_id and order_id.strip():
        query = query.filter(SampleMaster.order_id == order_id.strip())
    samples = query.order_by(SampleMaster.collection_time.desc()).all()
    return [serialize_sample(s) for s in samples]


def create_sample(db: Session, current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Record a collected sample against an existing order and advance order status."""
    actor = require_roles(db, current_user, "Admin", "Lab Technician", target="samples:create")
    validated = validate_model(SampleCreate, payload)

    order = (
        db.query(OrderMaster)
        .options(joinedload(OrderMaster.patient))
        .filter(OrderMaster.order_id == validated.order_id)
        .first()
    )
    if not order:
        raise ServiceError(404, f"Order '{validated.order_id}' does not exist.")

    if order.status == "Cancelled":
        raise ServiceError(400, f"Order {order.order_id} is Cancelled and cannot have a sample collected.")

    if order.status in ("Approved", "Completed"):
        raise ServiceError(400, f"Order {order.order_id} is {order.status} and cannot accept new samples.")

    if order.status == "Ordered":
        validate_order_transition(order.order_id, order.status, "Sample Collected")
        order.status = "Sample Collected"

    sample_id = generate_prefixed_id(db, SampleMaster, SampleMaster.sample_id, "SMP")
    sample = SampleMaster(
        sample_id=sample_id,
        order_id=order.order_id,
        sample_type=validated.sample_type,
        collection_time=validated.collection_time or datetime.now(),
        status=validated.status,
    )
    db.add(sample)
    log_action(
        db,
        actor,
        "SAMPLE_COLLECTED",
        entity_type="Sample",
        entity_id=sample_id,
        details=f"Collected {sample.sample_type} sample for order {order.order_id}.",
        success=True,
    )

    db.commit()
    db.refresh(sample)
    return serialize_sample(sample)
