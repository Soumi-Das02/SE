import csv
from datetime import date, datetime, time
from io import StringIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.database import get_db
from backend.models import AuditLog, UserMaster
from backend.schemas import AuditListOut, AuditLogOut

router = APIRouter(prefix="/audit", tags=["Audit Log"])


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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date range: start date cannot be after end date.",
        )

    query = db.query(AuditLog)
    if start_date:
        query = query.filter(AuditLog.timestamp >= datetime.combine(start_date, time.min))
    if end_date:
        query = query.filter(AuditLog.timestamp <= datetime.combine(end_date, time.max))
    if username and username.strip():
        query = query.filter(AuditLog.username.ilike(f"%{username.strip()}%"))
    if action and action.strip():
        query = query.filter(AuditLog.action == action.strip())
    if entity_type and entity_type.strip():
        query = query.filter(AuditLog.entity_type == entity_type.strip())
    if success is not None:
        query = query.filter(AuditLog.success == success)

    return query.order_by(AuditLog.timestamp.desc(), AuditLog.log_id.desc())


@router.get("", response_model=AuditListOut)
def list_audit_logs(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    username: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    entity_type: Optional[str] = Query(default=None),
    success: Optional[bool] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _admin: UserMaster = Depends(require_roles("Admin")),
):
    """Return paginated audit log entries (newest first) with total count (Admin only)."""
    query = _build_audit_query(db, start_date, end_date, username, action, entity_type, success)
    total = query.count()
    items = query.offset(offset).limit(limit).all()
    return AuditListOut(
        total=total,
        items=[AuditLogOut.model_validate(item) for item in items],
    )


@router.get("/export")
def export_audit_logs_csv(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    username: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    entity_type: Optional[str] = Query(default=None),
    success: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
    _admin: UserMaster = Depends(require_roles("Admin")),
):
    """Export filtered audit log entries as a downloadable CSV file (Admin only)."""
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

    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_log.csv"},
    )
