from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import hash_password, require_roles
from backend.database import get_db
from backend.models import UserMaster
from backend.schemas import (
    StaffUserCreate,
    UserOut,
    UserPasswordReset,
    UserStatusUpdate,
)
from backend.utils.audit import log_action

router = APIRouter(prefix="/users", tags=["User Management"])

STAFF_ROLES = ("Admin", "Lab Technician", "Doctor")


@router.get("", response_model=List[UserOut])
def list_users(
    db: Session = Depends(get_db),
    _admin: UserMaster = Depends(require_roles("Admin")),
):
    """List all user accounts without exposing password hashes (Admin only)."""
    return db.query(UserMaster).order_by(UserMaster.user_id.asc()).all()


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_staff_user(
    payload: StaffUserCreate,
    db: Session = Depends(get_db),
    current_admin: UserMaster = Depends(require_roles("Admin")),
):
    """Create a staff account (Admin, Lab Technician, or Doctor). Patient accounts are disallowed."""
    if payload.role == "Patient":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Creating a 'Patient' account via User Management is not allowed. Patients must self-register.",
        )
    if payload.role not in STAFF_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{payload.role}'. Allowed staff roles: {', '.join(STAFF_ROLES)}.",
        )

    existing = (
        db.query(UserMaster)
        .filter(func.lower(UserMaster.username) == payload.username.lower())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{payload.username}' is already taken.",
        )

    user = UserMaster(
        name=payload.name,
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        status="Active",
        patient_id=None,
    )
    db.add(user)
    db.flush()
    log_action(
        db,
        current_admin,
        "USER_CREATED",
        entity_type="User",
        entity_id=str(user.user_id),
        details=f"Created {user.role} account '{user.username}'.",
        success=True,
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    db: Session = Depends(get_db),
    current_admin: UserMaster = Depends(require_roles("Admin")),
):
    """Activate or deactivate a user account (protects self and last active Admin)."""
    target = db.query(UserMaster).filter(UserMaster.user_id == user_id).first()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found.",
        )

    if payload.status == "Inactive":
        if target.user_id == current_admin.user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot deactivate your own Admin account.",
            )
        if target.role == "Admin" and target.status == "Active":
            other_active_admins = (
                db.query(UserMaster)
                .filter(
                    UserMaster.role == "Admin",
                    UserMaster.status == "Active",
                    UserMaster.user_id != target.user_id,
                )
                .count()
            )
            if other_active_admins == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot deactivate the last remaining active Admin.",
                )

    old_status = target.status
    target.status = payload.status
    log_action(
        db,
        current_admin,
        "USER_STATUS_CHANGED",
        entity_type="User",
        entity_id=str(target.user_id),
        details=f"Changed '{target.username}' status from '{old_status}' to '{target.status}'.",
        success=True,
    )
    db.commit()
    db.refresh(target)
    return target


@router.post("/{user_id}/reset-password", response_model=UserOut)
def reset_user_password(
    user_id: int,
    payload: UserPasswordReset,
    db: Session = Depends(get_db),
    current_admin: UserMaster = Depends(require_roles("Admin")),
):
    """Reset the password for any user account (Admin only)."""
    target = db.query(UserMaster).filter(UserMaster.user_id == user_id).first()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found.",
        )

    target.password_hash = hash_password(payload.new_password)
    log_action(
        db,
        current_admin,
        "USER_PASSWORD_RESET",
        entity_type="User",
        entity_id=str(target.user_id),
        details=f"Reset password for user '{target.username}'.",
        success=True,
    )
    db.commit()
    db.refresh(target)
    return target
