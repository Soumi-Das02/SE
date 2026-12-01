from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.database import get_db
from backend.models import (
    BillingMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    TestCatalog,
    UserMaster,
)
from backend.schemas import DashboardOut, RevenueByDate, StatusCount, TopTestCount

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardOut)
def get_dashboard_metrics(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin")),
):
    """Return KPI metrics and chart datasets filtered by date range."""
    today = date.today()
    if end_date is None:
        end_date = today
    if start_date is None:
        start_date = end_date - timedelta(days=29)

    if start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date range: start date cannot be after end date.",
        )

    range_start = datetime.combine(start_date, time.min)
    range_end = datetime.combine(end_date, time.max)
    today_start = datetime.combine(today, time.min)
    today_end = datetime.combine(today, time.max)

    total_patients = db.query(func.count(PatientMaster.patient_id)).scalar() or 0
    orders_today = (
        db.query(func.count(OrderMaster.order_id))
        .filter(
            OrderMaster.order_date >= today_start,
            OrderMaster.order_date <= today_end,
            OrderMaster.status != "Cancelled",
        )
        .scalar()
        or 0
    )
    pending_results = (
        db.query(func.count(OrderMaster.order_id))
        .filter(OrderMaster.status.in_(["Ordered", "Sample Collected", "Results Entered"]))
        .scalar()
        or 0
    )

    orders_in_range_rows = (
        db.query(OrderMaster)
        .filter(
            OrderMaster.order_date >= range_start,
            OrderMaster.order_date <= range_end,
            OrderMaster.status != "Cancelled",
        )
        .all()
    )
    status_counts = defaultdict(int)
    for o in orders_in_range_rows:
        status_counts[o.status] += 1
    orders_by_status = [StatusCount(status=k, count=v) for k, v in status_counts.items()]

    invoices_in_range = (
        db.query(BillingMaster)
        .join(OrderMaster, BillingMaster.order_id == OrderMaster.order_id)
        .filter(
            BillingMaster.invoice_date >= range_start,
            BillingMaster.invoice_date <= range_end,
            BillingMaster.payment_status != "Cancelled",
            OrderMaster.status != "Cancelled",
        )
        .all()
    )
    revenue_collected = round(sum(inv.amount_paid for inv in invoices_in_range), 2)

    rev_by_day = defaultdict(float)
    for inv in invoices_in_range:
        day_str = inv.invoice_date.strftime("%Y-%m-%d")
        rev_by_day[day_str] = round(rev_by_day[day_str] + inv.amount_paid, 2)
    revenue_by_date = [
        RevenueByDate(date=d, revenue=rev_by_day[d]) for d in sorted(rev_by_day.keys())
    ]

    top_tests_rows = (
        db.query(TestCatalog.test_name, func.count(OrderItems.id).label("cnt"))
        .join(OrderItems, OrderItems.test_id == TestCatalog.test_id)
        .join(OrderMaster, OrderMaster.order_id == OrderItems.order_id)
        .filter(
            OrderMaster.order_date >= range_start,
            OrderMaster.order_date <= range_end,
            OrderMaster.status != "Cancelled",
        )
        .group_by(TestCatalog.test_name)
        .order_by(func.count(OrderItems.id).desc())
        .limit(10)
        .all()
    )
    most_ordered_tests = [TopTestCount(test_name=name, count=cnt) for name, cnt in top_tests_rows]

    return DashboardOut(
        total_patients=total_patients,
        orders_today=orders_today,
        pending_results=pending_results,
        revenue_collected=revenue_collected,
        orders_in_range=len(orders_in_range_rows),
        orders_by_status=orders_by_status,
        revenue_by_date=revenue_by_date,
        most_ordered_tests=most_ordered_tests,
    )
