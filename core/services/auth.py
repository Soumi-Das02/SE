from typing import Any, Dict
from sqlalchemy import func
from sqlalchemy.orm import Session

from core.audit import commit_standalone_audit, log_action
from core.auth import (
    ActiveUser,
    ServiceError,
    cache_active_user,
    hash_password,
    invalidate_user_cache,
    resolve_active_user,
    serialize_user_dict,
    verify_password,
)
from core.database import generate_prefixed_id
from core.models import PatientMaster, UserMaster
from core.validators import LoginRequest, RegisterRequest, validate_model


def login(db: Session, username: str, password: str) -> Dict[str, Any]:
    """Authenticate a user with bcrypt password verification and record audit log."""
    validated = validate_model(LoginRequest, {"username": username, "password": password})
    cleaned_username = validated.username
    user = (
        db.query(UserMaster)
        .filter(func.lower(UserMaster.username) == cleaned_username.lower())
        .first()
    )
    if not user or not verify_password(validated.password, user.password_hash):
        commit_standalone_audit(
            user=None,
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=None,
            details=f"Invalid credentials for username '{cleaned_username}'.",
            success=False,
            username_override=cleaned_username,
        )
        raise ServiceError(401, "Invalid username or password.")

    if user.status != "Active":
        commit_standalone_audit(
            user=user,
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=str(user.user_id),
            details="Login blocked because user account is inactive.",
            success=False,
        )
        raise ServiceError(403, "User account is inactive.")

    log_action(
        db,
        user,
        "LOGIN_SUCCESS",
        entity_type="User",
        entity_id=str(user.user_id),
        details=f"Signed in as {user.role}.",
        success=True,
    )
    db.commit()
    cache_active_user(db, user)
    return {"user": serialize_user_dict(user)}


def register(db: Session, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Public patient self-registration creating Patient_Master and linked User_Master atomically."""
    validated = validate_model(RegisterRequest, payload)
    existing_user = (
        db.query(UserMaster)
        .filter(func.lower(UserMaster.username) == validated.username.lower())
        .first()
    )
    if existing_user:
        raise ServiceError(409, "This username is already taken. Please choose another.")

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
        db.flush()

        # Server-forced role="Patient" and status="Active".
        user = UserMaster(
            name=validated.name,
            username=validated.username,
            password_hash=hash_password(validated.password),
            role="Patient",
            status="Active",
            patient_id=patient.patient_id,
        )
        db.add(user)
        db.flush()
        log_action(
            db,
            user,
            "PATIENT_REGISTERED",
            entity_type="Patient",
            entity_id=patient.patient_id,
            details=f"Self-registered patient '{patient.name}'.",
            success=True,
        )
        db.commit()
        db.refresh(user)
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    cache_active_user(db, user)
    return {"user": serialize_user_dict(user)}


def logout(db: Session, current_user: Any) -> None:
    """Record a LOGOUT audit entry when a signed-in user signs out."""
    if not current_user:
        return
    user_id = (
        current_user.user_id
        if isinstance(current_user, (UserMaster, ActiveUser))
        else (current_user.get("user_id") if isinstance(current_user, dict) else None)
    )
    if not user_id:
        return
    invalidate_user_cache(int(user_id))
    user = db.query(UserMaster).filter(UserMaster.user_id == int(user_id)).first()
    if user:
        log_action(
            db,
            user,
            "LOGOUT",
            entity_type="User",
            entity_id=str(user.user_id),
            details=f"Signed out ({user.role}).",
            success=True,
        )
        db.commit()


def get_me(db: Session, current_user: Any) -> Dict[str, Any]:
    """Return profile details of the currently authenticated active user."""
    user = resolve_active_user(db, current_user)
    return serialize_user_dict(user)
