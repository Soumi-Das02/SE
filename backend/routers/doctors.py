from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.database import generate_prefixed_id, get_db
from backend.models import DoctorMaster, OrderMaster, UserMaster
from backend.schemas import DoctorCreate, DoctorOut, DoctorUpdate
from backend.utils.audit import log_action

router = APIRouter(prefix="/doctors", tags=["Doctors"])


@router.get("", response_model=List[DoctorOut])
def list_doctors(
    q: Optional[str] = Query(default=None, description="Search by doctor name or specialization"),
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician", "Doctor")),
):
    """List all referring doctors."""
    query = db.query(DoctorMaster)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            (DoctorMaster.name.ilike(term))
            | (DoctorMaster.specialization.ilike(term))
            | (DoctorMaster.doctor_id.ilike(term))
        )
    return query.order_by(DoctorMaster.doctor_id.asc()).all()


@router.post("", response_model=DoctorOut, status_code=status.HTTP_201_CREATED)
def create_doctor(
    payload: DoctorCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Register a new referring doctor (Admin only)."""
    existing = (
        db.query(DoctorMaster)
        .filter(func.lower(DoctorMaster.name) == payload.name.lower())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Doctor '{payload.name}' already exists.",
        )

    doctor_id = generate_prefixed_id(db, DoctorMaster, DoctorMaster.doctor_id, "DOC")
    doctor = DoctorMaster(
        doctor_id=doctor_id,
        name=payload.name,
        specialization=payload.specialization,
        phone=payload.phone,
    )
    db.add(doctor)
    log_action(
        db,
        current_user,
        "DOCTOR_CREATED",
        entity_type="Doctor",
        entity_id=doctor_id,
        details=f"Added referring doctor '{doctor.name}' ({doctor.specialization}).",
        success=True,
    )
    db.commit()
    db.refresh(doctor)
    return doctor


@router.put("/{doctor_id}", response_model=DoctorOut)
def update_doctor(
    doctor_id: str,
    payload: DoctorUpdate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Update a referring doctor (Admin only)."""
    doctor = db.query(DoctorMaster).filter(DoctorMaster.doctor_id == doctor_id).first()
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Doctor '{doctor_id}' not found.")

    duplicate = (
        db.query(DoctorMaster)
        .filter(
            func.lower(DoctorMaster.name) == payload.name.lower(),
            DoctorMaster.doctor_id != doctor_id,
        )
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Another doctor named '{payload.name}' already exists.",
        )

    doctor.name = payload.name
    doctor.specialization = payload.specialization
    doctor.phone = payload.phone
    log_action(
        db,
        current_user,
        "DOCTOR_UPDATED",
        entity_type="Doctor",
        entity_id=doctor_id,
        details=f"Updated referring doctor '{doctor.name}' ({doctor.specialization}).",
        success=True,
    )
    db.commit()
    db.refresh(doctor)
    return doctor


@router.delete("/{doctor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_doctor(
    doctor_id: str,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Delete a referring doctor if not linked to any orders (Admin only)."""
    doctor = db.query(DoctorMaster).filter(DoctorMaster.doctor_id == doctor_id).first()
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Doctor '{doctor_id}' not found.")

    linked_order = db.query(OrderMaster).filter(OrderMaster.doctor_id == doctor_id).first()
    if linked_order:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete doctor '{doctor.name}' because they are linked to existing orders.",
        )

    deleted_name = doctor.name
    db.delete(doctor)
    log_action(
        db,
        current_user,
        "DOCTOR_DELETED",
        entity_type="Doctor",
        entity_id=doctor_id,
        details=f"Deleted referring doctor '{deleted_name}'.",
        success=True,
    )
    db.commit()
    return None
