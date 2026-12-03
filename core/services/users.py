from typing import Any, Dict, List
from sqlalchemy import func
from sqlalchemy.orm import Session

from core.audit import log_action
from core.auth import (
    ServiceError,
    hash_password,
    invalidate_user_cache,
    require_roles,
    serialize_user_dict,
)
from core.models import UserMaster
from core.validators import (
    StaffUserCreate,
    UserPasswordReset,
    UserStatusUpdate,
    validate_model,
)

STAFF_ROLES = ("Admin", "Lab Technician", "Doctor")


def list_users(db: Session, current_user: Any) -> List[Dict[str, Any]]:
    """List all user accounts without exposing password hashes (Admin only)."""
    require_roles(db, current_user, "Admin", target="users:list")
    users = db.query(UserMaster).order_by(UserMaster.user_id.asc()).all()
    return [serialize_user_dict(u) for u in users]


def create_staff_user(
    db: Session,
    current_user: Any,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Create a staff account (Admin, Lab Technician, or Doctor). Patient accounts are disallowed."""
    actor = require_roles(db, current_user, "Admin", target="users:create")
    validated = validate_model(StaffUserCreate, payload)

    if validated.role == "Patient":
        raise ServiceError(
            400,
            "Creating a 'Patient' account via User Management is not allowed. Patients must self-register.",
        )
    if validated.role not in STAFF_ROLES:
        raise ServiceError(
            400,
            f"Invalid role '{validated.role}'. Allowed staff roles: {', '.join(STAFF_ROLES)}.",
        )

    existing = (
        db.query(UserMaster)
        .filter(func.lower(UserMaster.username) == validated.username.lower())
        .first()
    )
    if existing:
        raise ServiceError(409, f"Username '{validated.username}' is already taken.")

    user = UserMaster(
        name=validated.name,
        username=validated.username,
        password_hash=hash_password(validated.password),
        role=validated.role,
        status="Active",
        patient_id=None,
    )
    db.add(user)
    db.flush()
    log_action(
        db,
        actor,
        "USER_CREATED",
        entity_type="User",
        entity_id=str(user.user_id),
        details=f"Created {user.role} account '{user.username}'.",
        success=True,
    )
    db.commit()
    db.refresh(user)
    return serialize_user_dict(user)


def update_user_status(
    db: Session,
    current_user: Any,
    user_id: int,
    status_value: str,
) -> Dict[str, Any]:
    """Activate or deactivate a user account (protects self and last active Admin)."""
    actor = require_roles(db, current_user, "Admin", target=f"users:status:{user_id}")
    validated = validate_model(UserStatusUpdate, {"status": status_value})

    target = db.query(UserMaster).filter(UserMaster.user_id == user_id).first()
    if not target:
        raise ServiceError(404, f"User with ID {user_id} not found.")

    if validated.status == "Inactive":
        if target.user_id == actor.user_id:
            raise ServiceError(400, "You cannot deactivate your own Admin account.")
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
                raise ServiceError(400, "Cannot deactivate the last remaining active Admin.")

    old_status = target.status
    target.status = validated.status
    log_action(
        db,
        actor,
        "USER_STATUS_CHANGED",
        entity_type="User",
        entity_id=str(target.user_id),
        details=f"Changed '{target.username}' status from '{old_status}' to '{target.status}'.",
        success=True,
    )
    db.commit()
    db.refresh(target)
    invalidate_user_cache(target.user_id)
    return serialize_user_dict(target)


def reset_user_password(
    db: Session,
    current_user: Any,
    user_id: int,
    new_password: str,
) -> Dict[str, Any]:
    """Reset the password for any user account (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"users:reset_password:{user_id}")
    validated = validate_model(UserPasswordReset, {"new_password": new_password})

    target = db.query(UserMaster).filter(UserMaster.user_id == user_id).first()
    if not target:
        raise ServiceError(404, f"User with ID {user_id} not found.")

    target.password_hash = hash_password(validated.new_password)
    log_action(
        db,
        actor,
        "USER_PASSWORD_RESET",
        entity_type="User",
        entity_id=str(target.user_id),
        details=f"Reset password for user '{target.username}'.",
        success=True,
    )
    db.commit()
    db.refresh(target)
    invalidate_user_cache(target.user_id)
    return serialize_user_dict(target)
