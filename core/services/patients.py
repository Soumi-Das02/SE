from typing import Any, Dict, List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import PatientMaster
from core.validators import PatientCreate, PatientUpdate, validate_model


def serialize_patient(p: PatientMaster) -> Dict[str, Any]:
    return {
        "patient_id": p.patient_id,
        "name": p.name,
        "age": p.age,
        "gender": p.gender,
        "phone": p.phone,
        "address": p.address,
    }


def list_patients(
    db: Session,
    current_user: Any,
    q: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List patients with optional search by ID, name, or phone."""
    require_roles(db, current_user, "Admin", "Lab Technician", target="patients:list")
    query = db.query(PatientMaster)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                PatientMaster.patient_id.ilike(term),
                PatientMaster.name.ilike(term),
                PatientMaster.phone.ilike(term),
            )
        )
    return [serialize_patient(p) for p in query.order_by(PatientMaster.patient_id.desc()).all()]


def get_patient(db: Session, current_user: Any, patient_id: str) -> Dict[str, Any]:
    """Fetch a single patient by ID."""
    require_roles(db, current_user, "Admin", "Lab Technician", target=f"patients:get:{patient_id}")
    patient = db.query(PatientMaster).filter(PatientMaster.patient_id == patient_id).first()
    if not patient:
        raise ServiceError(404, f"Patient '{patient_id}' not found.")
    return serialize_patient(patient)


def create_patient(db: Session, current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Register a new patient with an auto-generated PAT-XXXX ID."""
    actor = require_roles(db, current_user, "Admin", "Lab Technician", target="patients:create")
    validated = validate_model(PatientCreate, payload)

    try:
        patient_id = generate_prefixed_id(db, PatientMaster, PatientMaster.patient_id, "PAT")
        patient = PatientMaster(
            patient_id=patient_id,
            name=validated.name,
            age=validated.age,
            gender=validated.gender,
            phone=validated.phone,
            address=validated.address,
        )
        db.add(patient)
        log_action(
            db,
            actor,
            "PATIENT_CREATED",
            entity_type="Patient",
            entity_id=patient_id,
            details=f"Created patient '{patient.name}'.",
            success=True,
        )
        db.commit()
        db.refresh(patient)
        return serialize_patient(patient)
    except Exception:
        db.rollback()
        raise


def update_patient(
    db: Session,
    current_user: Any,
    patient_id: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Update an existing patient's demographic details (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"patients:update:{patient_id}")
    validated = validate_model(PatientUpdate, payload)

    patient = db.query(PatientMaster).filter(PatientMaster.patient_id == patient_id).first()
    if not patient:
        raise ServiceError(404, f"Patient '{patient_id}' not found.")

    patient.name = validated.name
    patient.age = validated.age
    patient.gender = validated.gender
    patient.phone = validated.phone
    patient.address = validated.address
    log_action(
        db,
        actor,
        "PATIENT_UPDATED",
        entity_type="Patient",
        entity_id=patient_id,
        details=f"Updated demographic details for '{patient.name}'.",
        success=True,
    )
    db.commit()
    db.refresh(patient)
    return serialize_patient(patient)
