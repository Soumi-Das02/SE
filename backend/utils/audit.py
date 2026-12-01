from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models import AuditLog, UserMaster


def _build_audit_entry(
    user: Optional[UserMaster],
    action: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    details: Optional[str] = None,
    success: bool = True,
    username_override: Optional[str] = None,
) -> AuditLog:
    resolved_username = (
        user.username
        if user is not None
        else ((username_override or "").strip() or "anonymous")
    )
    cleaned_details = details.strip()[:500] if details else None
    return AuditLog(
        timestamp=datetime.now(),
        user_id=user.user_id if user is not None else None,
        username=resolved_username[:50],
        role=user.role if user is not None else None,
        action=action[:60],
        entity_type=entity_type[:50] if entity_type else None,
        entity_id=str(entity_id)[:60] if entity_id is not None else None,
        details=cleaned_details,
        success=bool(success),
    )


def log_action(
    db: Session,
    user: Optional[UserMaster],
    action: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    details: Optional[str] = None,
    success: bool = True,
    username_override: Optional[str] = None,
) -> AuditLog:
    """Add an audit entry to the current database session (commits with caller's transaction)."""
    entry = _build_audit_entry(
        user=user,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        success=success,
        username_override=username_override,
    )
    db.add(entry)
    return entry


def commit_standalone_audit(
    user: Optional[UserMaster],
    action: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    details: Optional[str] = None,
    success: bool = False,
    username_override: Optional[str] = None,
) -> None:
    """Persist an audit entry in its own isolated transaction (for failed/denied events)."""
    standalone_db = SessionLocal()
    try:
        entry = _build_audit_entry(
            user=user,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            success=success,
            username_override=username_override,
        )
        standalone_db.add(entry)
        standalone_db.commit()
    except Exception:
        standalone_db.rollback()
    finally:
        standalone_db.close()
