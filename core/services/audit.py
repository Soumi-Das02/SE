import csv
from datetime import date, datetime, time
from io import StringIO
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from core.auth import ServiceError, require_roles
from core.models import AuditLog
from core.validators import AuditQueryParams, validate_model


def _serialize_audit(item: AuditLog) -> Dict[str, Any]:
    return {
        "log_id": item.log_id,
        "timestamp": item.timestamp.isoformat(),
        "user_id": item.user_id,
        "username": item.username,
        "role": item.role,
        "action": item.action,
        "entity_type": item.entity_type,
        "entity_id": item.entity_id,
        "details": item.details,
        "success": item.success,
    }


def _build_audit_query(
    db: Session,
    start_date: Optional[date],
    end_date: Optional[date],
    username: Optional[str],
    action: Optional[str],
    entity_type: Optional[str],
    success: Optional[bool],
):
    if start_date and end_date and start_date > end_date:
        raise ServiceError(400, "Invalid date range: start date cannot be after end date.")

    query = db.query(AuditLog)
    if start_date:
        query = query.filter(AuditLog.timestamp >= datetime.combine(start_date, time.min))
    if end_date:
        query = query.filter(AuditLog.timestamp <= datetime.combine(end_date, time.max))
    if username and username.strip():
        query = query.filter(AuditLog.username.ilike(f"%{username.strip()}%"))
    if action and action.strip() and action != "All":
        query = query.filter(AuditLog.action == action.strip())
    if entity_type and entity_type.strip() and entity_type != "All":
        query = query.filter(AuditLog.entity_type == entity_type.strip())
    if success is not None:
        query = query.filter(AuditLog.success == success)

    return query.order_by(AuditLog.timestamp.desc(), AuditLog.log_id.desc())


def list_audit_logs(
    db: Session,
    current_user: Any,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    success: Optional[bool] = None,
    limit: int = 200,
    offset: int = 0,
) -> Dict[str, Any]:
    """Return paginated audit log entries (newest first) with total count (Admin only)."""
    require_roles(db, current_user, "Admin", target="audit:list")
    paging = validate_model(AuditQueryParams, {"limit": limit, "offset": offset})

    query = _build_audit_query(db, start_date, end_date, username, action, entity_type, success)
    total = query.count()
    items = query.offset(paging.offset).limit(paging.limit).all()
    return {
        "total": total,
        "items": [_serialize_audit(item) for item in items],
    }


def export_audit_logs_csv(
    db: Session,
    current_user: Any,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    success: Optional[bool] = None,
) -> bytes:
    """Export filtered audit log entries as UTF-8 CSV bytes (Admin only)."""
    require_roles(db, current_user, "Admin", target="audit:export")
    rows = _build_audit_query(db, start_date, end_date, username, action, entity_type, success).all()

    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Log ID", "Time", "User", "Role", "Action", "Entity", "Entity ID", "Details", "Result"])
    for r in rows:
        writer.writerow(
            [
                r.log_id,
                r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                r.username,
                r.role or "",
                r.action,
                r.entity_type or "",
                r.entity_id or "",
                r.details or "",
                "Success" if r.success else "Failed",
            ]
        )

    return buf.getvalue().encode("utf-8")
