from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.database import generate_prefixed_id, get_db
from backend.models import PatientMaster, UserMaster
from backend.schemas import PatientCreate, PatientOut, PatientUpdate
from backend.utils.audit import log_action

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.get("", response_model=List[PatientOut])
def list_patients(
    q: Optional[str] = Query(default=None, description="Search by patient ID, name, or phone"),
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """List patients with optional search by ID, name, or phone."""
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
    return query.order_by(PatientMaster.patient_id.desc()).all()


@router.get("/{patient_id}", response_model=PatientOut)
def get_patient(
    patient_id: str,
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """Fetch a single patient by ID."""
    patient = db.query(PatientMaster).filter(PatientMaster.patient_id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient '{patient_id}' not found.")
    return patient


@router.post("", response_model=PatientOut, status_code=status.HTTP_201_CREATED)
def create_patient(
    payload: PatientCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin", "Lab Technician")),
):
    """Register a new patient with an auto-generated PAT-XXXX ID."""
    patient_id = generate_prefixed_id(db, PatientMaster, PatientMaster.patient_id, "PAT")
    patient = PatientMaster(
        patient_id=patient_id,
        name=payload.name,
        age=payload.age,
        gender=payload.gender,
        phone=payload.phone,
        address=payload.address,
    )
    db.add(patient)
    log_action(
        db,
        current_user,
        "PATIENT_CREATED",
        entity_type="Patient",
        entity_id=patient_id,
        details=f"Created patient '{patient.name}'.",
        success=True,
    )
    db.commit()
    db.refresh(patient)
    return patient


@router.put("/{patient_id}", response_model=PatientOut)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Update an existing patient's demographic details."""
    patient = db.query(PatientMaster).filter(PatientMaster.patient_id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient '{patient_id}' not found.")

    patient.name = payload.name
    patient.age = payload.age
    patient.gender = payload.gender
    patient.phone = payload.phone
    patient.address = payload.address
    log_action(
        db,
        current_user,
        "PATIENT_UPDATED",
        entity_type="Patient",
        entity_id=patient_id,
        details=f"Updated demographic details for '{patient.name}'.",
        success=True,
    )
    db.commit()
    db.refresh(patient)
    return patient
