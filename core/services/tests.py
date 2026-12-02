from typing import Any, Dict, List, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from core.audit import log_action
from core.auth import ServiceError, require_roles
from core.database import generate_prefixed_id
from core.models import OrderItems, ResultMaster, TestCatalog
from core.validators import TestCreate, TestUpdate, validate_model


def serialize_test(t: TestCatalog) -> Dict[str, Any]:
    return {
        "test_id": t.test_id,
        "test_name": t.test_name,
        "price": t.price,
        "sample_type": t.sample_type,
        "ref_min": t.ref_min,
        "ref_max": t.ref_max,
        "unit": t.unit,
    }


def list_tests(
    db: Session,
    current_user: Any,
    q: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List all laboratory tests from the catalog."""
    require_roles(db, current_user, "Admin", "Lab Technician", "Doctor", target="tests:list")
    query = db.query(TestCatalog)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            (TestCatalog.test_name.ilike(term))
            | (TestCatalog.sample_type.ilike(term))
            | (TestCatalog.test_id.ilike(term))
        )
    return [serialize_test(t) for t in query.order_by(TestCatalog.test_id.asc()).all()]


def create_test(db: Session, current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Add a new diagnostic test to the catalog (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target="tests:create")
    validated = validate_model(TestCreate, payload)

    existing = (
        db.query(TestCatalog)
        .filter(func.lower(TestCatalog.test_name) == validated.test_name.lower())
        .first()
    )
    if existing:
        raise ServiceError(409, f"A test named '{validated.test_name}' already exists.")

    test_id = generate_prefixed_id(db, TestCatalog, TestCatalog.test_id, "TST")
    test = TestCatalog(
        test_id=test_id,
        test_name=validated.test_name,
        price=validated.price,
        sample_type=validated.sample_type,
        ref_min=validated.ref_min,
        ref_max=validated.ref_max,
        unit=validated.unit,
    )
    db.add(test)
    log_action(
        db,
        actor,
        "TEST_CREATED",
        entity_type="Test",
        entity_id=test_id,
        details=f"Added test '{test.test_name}' (price {test.price:.2f}).",
        success=True,
    )
    db.commit()
    db.refresh(test)
    return serialize_test(test)


def update_test(
    db: Session,
    current_user: Any,
    test_id: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Update an existing catalog test (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"tests:update:{test_id}")
    validated = validate_model(TestUpdate, payload)

    test = db.query(TestCatalog).filter(TestCatalog.test_id == test_id).first()
    if not test:
        raise ServiceError(404, f"Test '{test_id}' not found.")

    duplicate = (
        db.query(TestCatalog)
        .filter(
            func.lower(TestCatalog.test_name) == validated.test_name.lower(),
            TestCatalog.test_id != test_id,
        )
        .first()
    )
    if duplicate:
        raise ServiceError(409, f"Another test named '{validated.test_name}' already exists.")

    test.test_name = validated.test_name
    test.price = validated.price
    test.sample_type = validated.sample_type
    test.ref_min = validated.ref_min
    test.ref_max = validated.ref_max
    test.unit = validated.unit
    log_action(
        db,
        actor,
        "TEST_UPDATED",
        entity_type="Test",
        entity_id=test_id,
        details=f"Updated test '{test.test_name}' (price {test.price:.2f}).",
        success=True,
    )
    db.commit()
    db.refresh(test)
    return serialize_test(test)


def delete_test(db: Session, current_user: Any, test_id: str) -> None:
    """Delete a test from the catalog if unreferenced by orders/results (Admin only)."""
    actor = require_roles(db, current_user, "Admin", target=f"tests:delete:{test_id}")

    test = db.query(TestCatalog).filter(TestCatalog.test_id == test_id).first()
    if not test:
        raise ServiceError(404, f"Test '{test_id}' not found.")

    in_orders = db.query(OrderItems).filter(OrderItems.test_id == test_id).first()
    in_results = db.query(ResultMaster).filter(ResultMaster.test_id == test_id).first()
    if in_orders or in_results:
        raise ServiceError(
            409,
            f"Cannot delete test '{test.test_name}' because it is referenced by existing orders or results.",
        )

    deleted_name = test.test_name
    db.delete(test)
    log_action(
        db,
        actor,
        "TEST_DELETED",
        entity_type="Test",
        entity_id=test_id,
        details=f"Deleted test '{deleted_name}'.",
        success=True,
    )
    db.commit()
