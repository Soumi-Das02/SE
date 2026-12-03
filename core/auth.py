from dataclasses import dataclass
import threading
import time
from typing import Any, Dict, Optional, Tuple
import bcrypt
from sqlalchemy.orm import Session

from core.audit import commit_standalone_audit
from core.models import UserMaster

ACTIVE_USER_TTL_SECONDS = 60.0
_ACTIVE_USER_LOCK = threading.Lock()
_ACTIVE_USER_CACHE: Dict[Tuple[int, int], Tuple[float, "ActiveUser"]] = {}


@dataclass(frozen=True)
class ActiveUser:
    """Lightweight cached representation of an authenticated active user."""

    user_id: int
    name: str
    username: str
    role: str
    status: str
    patient_id: Optional[str] = None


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


def _db_bind_key(db: Session) -> int:
    """Return an identifier for the session's underlying Engine so test/prod caches stay isolated."""
    bind = db.get_bind() if hasattr(db, "get_bind") else None
    return id(bind) if bind is not None else 0


def _to_active_user(user: Any) -> ActiveUser:
    return ActiveUser(
        user_id=int(user.user_id),
        name=str(user.name),
        username=str(user.username),
        role=str(user.role),
        status=str(user.status),
        patient_id=user.patient_id,
    )


def cache_active_user(db: Session, user: Any) -> Optional[ActiveUser]:
    """Store an active user in both the current Session and the short-lived process cache."""
    if not user or getattr(user, "status", None) != "Active":
        return None
    active = user if isinstance(user, ActiveUser) else _to_active_user(user)
    bind_key = _db_bind_key(db)
    db.info.setdefault("_active_users", {})[active.user_id] = active
    expires_at = time.monotonic() + ACTIVE_USER_TTL_SECONDS
    with _ACTIVE_USER_LOCK:
        _ACTIVE_USER_CACHE[(bind_key, active.user_id)] = (expires_at, active)
    return active


def invalidate_user_cache(user_id: Optional[int] = None) -> None:
    """Evict one or all users from the active-user auth cache (call on status/password updates)."""
    with _ACTIVE_USER_LOCK:
        if user_id is None:
            _ACTIVE_USER_CACHE.clear()
            return
        uid = int(user_id)
        for key in [k for k in _ACTIVE_USER_CACHE if k[1] == uid]:
            _ACTIVE_USER_CACHE.pop(key, None)


def resolve_active_user(db: Session, current_user: Any) -> ActiveUser:
    """Verify session user payload against cache/DB and ensure the account is Active."""
    user_id: Optional[int] = None
    if isinstance(current_user, (UserMaster, ActiveUser)):
        user_id = current_user.user_id
    elif isinstance(current_user, dict):
        raw_id = current_user.get("user_id")
        if raw_id is not None:
            user_id = int(raw_id)

    if not user_id:
        raise ServiceError(401, "Authentication required. Please sign in.")

    session_cache = db.info.setdefault("_active_users", {})
    cached_in_session = session_cache.get(user_id)
    if cached_in_session is not None:
        return cached_in_session

    bind_key = _db_bind_key(db)
    now = time.monotonic()
    with _ACTIVE_USER_LOCK:
        entry = _ACTIVE_USER_CACHE.get((bind_key, user_id))
        if entry is not None:
            expires_at, active = entry
            if now < expires_at and active.status == "Active":
                session_cache[user_id] = active
                return active
            _ACTIVE_USER_CACHE.pop((bind_key, user_id), None)

    row = (
        db.query(
            UserMaster.user_id,
            UserMaster.name,
            UserMaster.username,
            UserMaster.role,
            UserMaster.status,
            UserMaster.patient_id,
        )
        .filter(UserMaster.user_id == user_id)
        .first()
    )
    if not row or row.status != "Active":
        invalidate_user_cache(user_id)
        raise ServiceError(401, "Invalid or inactive authentication session.")

    return cache_active_user(db, row)  # type: ignore[return-value]


def require_roles(
    db: Session,
    current_user: Any,
    *allowed_roles: str,
    target: str = "resource",
) -> ActiveUser:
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
