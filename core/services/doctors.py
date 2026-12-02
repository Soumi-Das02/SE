from typing import Any, Dict, List, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import DoctorMaster, OrderMaster
from core.validators import DoctorCreate, DoctorUpdate, validate_model


def serialize_doctor(d: DoctorMaster) -> Dict[str, Any]:
    return {
        "doctor_id": d.doctor_id,
        "name": d.name,
        "specialization": d.specialization,
        "phone": d.phone,
    }


def list_doctors(
    db: Session,
    current_user: Any,
    q: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List all referring doctors."""
    require_roles(db, current_user, "Admin", "Lab Technician", "Doctor", target="doctors:list")
    query = db.query(DoctorMaster)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            (DoctorMaster.name.ilike(term))
            | (DoctorMaster.specialization.ilike(term))
            | (DoctorMaster.doctor_id.ilike(term))
        )
    return [serialize_doctor(d) for d in query.order_by(DoctorMaster.doctor_id.asc()).all()]


def create_doctor(db: Session, current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Register a new referring doctor (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target="doctors:create")
    validated = validate_model(DoctorCreate, payload)

    existing = (
        db.query(DoctorMaster)
        .filter(func.lower(DoctorMaster.name) == validated.name.lower())
        .first()
    )
    if existing:
        raise ServiceError(409, f"Doctor '{validated.name}' already exists.")

    doctor_id = generate_prefixed_id(db, DoctorMaster, DoctorMaster.doctor_id, "DOC")
    doctor = DoctorMaster(
        doctor_id=doctor_id,
        name=validated.name,
        specialization=validated.specialization,
        phone=validated.phone,
    )
    db.add(doctor)
    log_action(
        db,
        actor,
        "DOCTOR_CREATED",
        entity_type="Doctor",
        entity_id=doctor_id,
        details=f"Added referring doctor '{doctor.name}' ({doctor.specialization}).",
        success=True,
    )
    db.commit()
    db.refresh(doctor)
    return serialize_doctor(doctor)


def update_doctor(
    db: Session,
    current_user: Any,
    doctor_id: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Update a referring doctor (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"doctors:update:{doctor_id}")
    validated = validate_model(DoctorUpdate, payload)

    doctor = db.query(DoctorMaster).filter(DoctorMaster.doctor_id == doctor_id).first()
    if not doctor:
        raise ServiceError(404, f"Doctor '{doctor_id}' not found.")

    duplicate = (
        db.query(DoctorMaster)
        .filter(
            func.lower(DoctorMaster.name) == validated.name.lower(),
            DoctorMaster.doctor_id != doctor_id,
        )
        .first()
    )
    if duplicate:
        raise ServiceError(409, f"Another doctor named '{validated.name}' already exists.")

    doctor.name = validated.name
    doctor.specialization = validated.specialization
    doctor.phone = validated.phone
    log_action(
        db,
        actor,
        "DOCTOR_UPDATED",
        entity_type="Doctor",
        entity_id=doctor_id,
        details=f"Updated referring doctor '{doctor.name}' ({doctor.specialization}).",
        success=True,
    )
    db.commit()
    db.refresh(doctor)
    return serialize_doctor(doctor)


def delete_doctor(db: Session, current_user: Any, doctor_id: str) -> None:
    """Delete a referring doctor if not linked to any orders (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"doctors:delete:{doctor_id}")

    doctor = db.query(DoctorMaster).filter(DoctorMaster.doctor_id == doctor_id).first()
    if not doctor:
        raise ServiceError(404, f"Doctor '{doctor_id}' not found.")

    linked_order = db.query(OrderMaster).filter(OrderMaster.doctor_id == doctor_id).first()
    if linked_order:
        raise ServiceError(
            409,
            f"Cannot delete doctor '{doctor.name}' because they are linked to existing orders.",
        )

    deleted_name = doctor.name
    db.delete(doctor)
    log_action(
        db,
        actor,
        "DOCTOR_DELETED",
        entity_type="Doctor",
        entity_id=doctor_id,
        details=f"Deleted referring doctor '{deleted_name}'.",
        success=True,
    )
    db.commit()
