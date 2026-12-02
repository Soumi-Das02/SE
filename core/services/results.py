from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session, joinedload

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import OrderItems, OrderMaster, ResultMaster
from core.order_flow import validate_order_transition
from core.pdf import generate_lab_report_pdf
from core.validators import ResultBatchCreate, ResultReviewRequest, validate_model


def _compute_flag(value: float, ref_min: float, ref_max: float) -> str:
    if value < ref_min:
        return "Low"
    if value > ref_max:
        return "High"
    return "Normal"


def serialize_result(res: ResultMaster) -> Dict[str, Any]:
    order = res.order
    patient = order.patient if order else None
    test = res.test
    return {
        "result_id": res.result_id,
        "sample_id": res.sample_id,
        "order_id": res.order_id,
        "patient_id": patient.patient_id if patient else "",
        "patient_name": patient.name if patient else "Unknown",
        "patient_age": patient.age if patient else 0,
        "patient_gender": patient.gender if patient else "",
        "test_id": res.test_id,
        "test_name": test.test_name if test else "",
        "unit": test.unit if test else "",
        "ref_min": test.ref_min if test else 0.0,
        "ref_max": test.ref_max if test else 0.0,
        "result_value": res.result_value,
        "flag": res.flag,
        "approval_status": res.approval_status,
        "approved_by": res.approved_by,
        "approver_name": res.approver.name if res.approver else None,
        "approval_date": res.approval_date.isoformat() if res.approval_date else None,
    }


def _results_query(db: Session):
    return db.query(ResultMaster).options(
        joinedload(ResultMaster.order).joinedload(OrderMaster.patient),
        joinedload(ResultMaster.test),
        joinedload(ResultMaster.approver),
    )


def _sync_order_after_review(order: OrderMaster, db: Session) -> None:
    ordered_test_ids = {item.test_id for item in order.items}
    results = db.query(ResultMaster).filter(ResultMaster.order_id == order.order_id).all()
    if any(r.approval_status == "Rejected" for r in results):
        return

    approved_test_ids = {r.test_id for r in results if r.approval_status == "Approved"}
    if ordered_test_ids and ordered_test_ids.issubset(approved_test_ids):
        if order.status == "Results Entered":
            validate_order_transition(order.order_id, order.status, "Approved")
            order.status = "Approved"
        if order.status == "Approved" and order.billing and order.billing.payment_status == "Paid":
            validate_order_transition(order.order_id, order.status, "Completed")
            order.status = "Completed"
        for smp in order.samples:
            smp.status = "Completed"


def list_results(
    db: Session,
    current_user: Any,
    order_id: Optional[str] = None,
    approval_status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List test results with optional order or approval status filters."""
    require_roles(db, current_user, "Admin", "Lab Technician", "Doctor", target="results:list")
    query = _results_query(db)
    if order_id and order_id.strip():
        query = query.filter(ResultMaster.order_id == order_id.strip())
    if approval_status and approval_status.strip():
        query = query.filter(ResultMaster.approval_status == approval_status.strip())
    results = query.order_by(ResultMaster.order_id.desc(), ResultMaster.result_id.asc()).all()
    return [serialize_result(r) for r in results]


def enter_results(db: Session, current_user: Any, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Enter or update test result values for an order and auto-flag against reference ranges."""
    actor = require_roles(db, current_user, "Admin", "Lab Technician", target="results:enter")
    validated = validate_model(ResultBatchCreate, payload)

    order = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.items).joinedload(OrderItems.test),
            joinedload(OrderMaster.samples),
        )
        .filter(OrderMaster.order_id == validated.order_id)
        .first()
    )
    if not order:
        raise ServiceError(404, f"Order '{validated.order_id}' not found.")

    if order.status == "Cancelled":
        raise ServiceError(400, f"Order {order.order_id} is Cancelled and cannot accept test results.")

    if order.status in ("Approved", "Completed"):
        raise ServiceError(400, f"Order {order.order_id} is {order.status} and results cannot be modified.")

    if not order.samples:
        raise ServiceError(400, "Cannot enter results before a sample is collected for this order.")

    if validated.sample_id:
        sample = next((s for s in order.samples if s.sample_id == validated.sample_id), None)
        if not sample:
            raise ServiceError(
                400,
                f"Sample '{validated.sample_id}' does not belong to order '{order.order_id}'.",
            )
    else:
        sample = sorted(order.samples, key=lambda s: s.collection_time, reverse=True)[0]

    order_test_map = {item.test_id: item.test for item in order.items if item.test}
    for entry in validated.entries:
        if entry.test_id not in order_test_map:
            raise ServiceError(400, f"Test '{entry.test_id}' is not part of order '{order.order_id}'.")

    saved_ids: List[str] = []
    for entry in validated.entries:
        test = order_test_map[entry.test_id]
        flag = _compute_flag(entry.result_value, test.ref_min, test.ref_max)

        existing = (
            db.query(ResultMaster)
            .filter(
                ResultMaster.order_id == order.order_id,
                ResultMaster.test_id == entry.test_id,
            )
            .first()
        )
        if existing:
            if existing.approval_status == "Approved":
                raise ServiceError(
                    409,
                    f"Result for '{test.test_name}' is already approved and cannot be modified.",
                )
            existing.sample_id = sample.sample_id
            existing.result_value = entry.result_value
            existing.flag = flag
            existing.approval_status = "Pending"
            existing.approved_by = None
            existing.approval_date = None
            saved_ids.append(existing.result_id)
        else:
            result_id = generate_prefixed_id(db, ResultMaster, ResultMaster.result_id, "RES")
            res = ResultMaster(
                result_id=result_id,
                sample_id=sample.sample_id,
                order_id=order.order_id,
                test_id=entry.test_id,
                result_value=entry.result_value,
                flag=flag,
                approval_status="Pending",
            )
            db.add(res)
            db.flush()
            saved_ids.append(result_id)

    if sample.status == "Collected":
        sample.status = "Processing"
    if order.status != "Results Entered":
        validate_order_transition(order.order_id, order.status, "Results Entered")
        order.status = "Results Entered"

    log_action(
        db,
        actor,
        "RESULT_ENTERED",
        entity_type="Order",
        entity_id=order.order_id,
        details=f"Entered {len(saved_ids)} test result(s) for order {order.order_id}.",
        success=True,
    )
    db.commit()
    rows = _results_query(db).filter(ResultMaster.result_id.in_(saved_ids)).all()
    return [serialize_result(r) for r in rows]


def review_order_results(
    db: Session,
    current_user: Any,
    order_id: str,
    approval_status: str,
) -> List[Dict[str, Any]]:
    """Approve or reject all entered results for a specific order (Doctor/Admin only)."""
    actor = require_roles(db, current_user, "Admin", "Doctor", target=f"results:review_order:{order_id}")
    validated = validate_model(ResultReviewRequest, {"approval_status": approval_status})

    order = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.items),
            joinedload(OrderMaster.samples),
            joinedload(OrderMaster.billing),
        )
        .filter(OrderMaster.order_id == order_id)
        .first()
    )
    if not order:
        raise ServiceError(404, f"Order '{order_id}' not found.")

    if order.status == "Cancelled":
        raise ServiceError(400, f"Order {order.order_id} is Cancelled and cannot be reviewed.")

    if order.status in ("Approved", "Completed"):
        raise ServiceError(400, f"Order {order.order_id} is {order.status} and cannot be modified.")

    results = db.query(ResultMaster).filter(ResultMaster.order_id == order_id).all()
    if not results:
        raise ServiceError(400, f"No results have been entered yet for order '{order_id}'.")

    if validated.approval_status == "Approved" and len(results) < len(order.items):
        raise ServiceError(
            400,
            "Cannot approve order until results for all ordered tests have been entered.",
        )

    now = datetime.now()
    for res in results:
        res.approval_status = validated.approval_status
        res.approved_by = actor.user_id
        res.approval_date = now

    _sync_order_after_review(order, db)
    review_action = "RESULT_APPROVED" if validated.approval_status == "Approved" else "RESULT_REJECTED"
    log_action(
        db,
        actor,
        review_action,
        entity_type="Order",
        entity_id=order_id,
        details=f"{validated.approval_status} {len(results)} result(s) for order {order_id}.",
        success=True,
    )
    db.commit()

    refreshed = _results_query(db).filter(ResultMaster.order_id == order_id).all()
    return [serialize_result(r) for r in refreshed]


def review_single_result(
    db: Session,
    current_user: Any,
    result_id: str,
    approval_status: str,
) -> Dict[str, Any]:
    """Approve or reject a single test result (Doctor/Admin only)."""
    actor = require_roles(db, current_user, "Admin", "Doctor", target=f"results:review:{result_id}")
    validated = validate_model(ResultReviewRequest, {"approval_status": approval_status})

    res = _results_query(db).filter(ResultMaster.result_id == result_id).first()
    if not res:
        raise ServiceError(404, f"Result '{result_id}' not found.")

    order = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.items),
            joinedload(OrderMaster.samples),
            joinedload(OrderMaster.billing),
        )
        .filter(OrderMaster.order_id == res.order_id)
        .first()
    )
    if order and order.status == "Cancelled":
        raise ServiceError(400, f"Order {order.order_id} is Cancelled and cannot be reviewed.")
    if order and order.status in ("Approved", "Completed"):
        raise ServiceError(400, f"Order {order.order_id} is {order.status} and cannot be modified.")

    res.approval_status = validated.approval_status
    res.approved_by = actor.user_id
    res.approval_date = datetime.now()

    if order:
        _sync_order_after_review(order, db)

    review_action = "RESULT_APPROVED" if validated.approval_status == "Approved" else "RESULT_REJECTED"
    log_action(
        db,
        actor,
        review_action,
        entity_type="Result",
        entity_id=result_id,
        details=f"{validated.approval_status} result {result_id} for order {res.order_id}.",
        success=True,
    )
    db.commit()
    refreshed = _results_query(db).filter(ResultMaster.result_id == result_id).first()
    return serialize_result(refreshed)


def download_report_pdf(db: Session, current_user: Any, order_id: str) -> bytes:
    """Generate and return the diagnostic PDF report bytes for an approved order."""
    require_roles(db, current_user, "Admin", "Lab Technician", "Doctor", target=f"results:pdf:{order_id}")
    order = (
        db.query(OrderMaster)
        .options(
            joinedload(OrderMaster.patient),
            joinedload(OrderMaster.doctor),
            joinedload(OrderMaster.items),
            joinedload(OrderMaster.samples),
        )
        .filter(OrderMaster.order_id == order_id)
        .first()
    )
    if not order:
        raise ServiceError(404, f"Order '{order_id}' not found.")

    if order.status == "Cancelled":
        raise ServiceError(400, f"Order {order.order_id} is Cancelled; report PDF cannot be generated.")

    results = (
        _results_query(db)
        .filter(ResultMaster.order_id == order_id)
        .order_by(ResultMaster.result_id.asc())
        .all()
    )
    ordered_test_ids = {item.test_id for item in order.items}
    approved_test_ids = {r.test_id for r in results if r.approval_status == "Approved"}

    if not results or not ordered_test_ids.issubset(approved_test_ids) or any(
        r.approval_status != "Approved" for r in results
    ):
        raise ServiceError(
            400,
            "Report PDF cannot be generated until all test results for this order are approved by a doctor.",
        )

    return generate_lab_report_pdf(
        order=order,
        patient=order.patient,
        doctor=order.doctor,
        results=results,
        samples=order.samples,
    )
