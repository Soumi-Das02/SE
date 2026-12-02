from typing import Any, Optional
import bcrypt
from sqlalchemy.orm import Session

from core.audit import commit_standalone_audit
from core.models import UserMaster


class ServiceError(Exception):
    """Domain/service error carrying an HTTP-equivalent status code and clear message."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against a bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def serialize_user_dict(user: UserMaster) -> dict:
    """Serialize a UserMaster ORM object to the session/UI user dictionary (never exposes hashes)."""
    return {
        "user_id": user.user_id,
        "name": user.name,
        "username": user.username,
        "role": user.role,
        "status": user.status,
        "patient_id": user.patient_id,
    }


def resolve_active_user(db: Session, current_user: Any) -> UserMaster:
    """Verify session user payload against the database and ensure the account is Active."""
    user_id: Optional[int] = None
    if isinstance(current_user, UserMaster):
        user_id = current_user.user_id
    elif isinstance(current_user, dict):
        raw_id = current_user.get("user_id")
        if raw_id is not None:
            user_id = int(raw_id)

    if not user_id:
        raise ServiceError(401, "Authentication required. Please sign in.")

    user = db.query(UserMaster).filter(UserMaster.user_id == user_id).first()
    if not user or user.status != "Active":
        raise ServiceError(401, "Invalid or inactive authentication session.")
    return user


def require_roles(
    db: Session,
    current_user: Any,
    *allowed_roles: str,
    target: str = "resource",
) -> UserMaster:
    """Enforce server-side role-based access control and audit denied access attempts."""
    user = resolve_active_user(db, current_user)
    if user.role not in allowed_roles:
        commit_standalone_audit(
            user=user,
            action="ACCESS_DENIED",
            entity_type="Service",
            entity_id=target,
            details=f"Role '{user.role}' denied access to {target}.",
            success=False,
        )
        raise ServiceError(
            403,
            f"Access denied. Role '{user.role}' is not authorized for this resource.",
        )
    return user
