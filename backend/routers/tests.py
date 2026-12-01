from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.database import generate_prefixed_id, get_db
from backend.models import OrderItems, ResultMaster, TestCatalog, UserMaster
from backend.schemas import TestCreate, TestOut, TestUpdate
from backend.utils.audit import log_action

router = APIRouter(prefix="/tests", tags=["Test Catalog"])


@router.get("", response_model=List[TestOut])
def list_tests(
    q: Optional[str] = Query(default=None, description="Search by test name or sample type"),
    db: Session = Depends(get_db),
    _user: UserMaster = Depends(require_roles("Admin", "Lab Technician", "Doctor")),
):
    """List all laboratory tests from the catalog."""
    query = db.query(TestCatalog)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            (TestCatalog.test_name.ilike(term))
            | (TestCatalog.sample_type.ilike(term))
            | (TestCatalog.test_id.ilike(term))
        )
    return query.order_by(TestCatalog.test_id.asc()).all()


@router.post("", response_model=TestOut, status_code=status.HTTP_201_CREATED)
def create_test(
    payload: TestCreate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Add a new diagnostic test to the catalog (Admin only)."""
    existing = (
        db.query(TestCatalog)
        .filter(func.lower(TestCatalog.test_name) == payload.test_name.lower())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A test named '{payload.test_name}' already exists.",
        )

    test_id = generate_prefixed_id(db, TestCatalog, TestCatalog.test_id, "TST")
    test = TestCatalog(
        test_id=test_id,
        test_name=payload.test_name,
        price=payload.price,
        sample_type=payload.sample_type,
        ref_min=payload.ref_min,
        ref_max=payload.ref_max,
        unit=payload.unit,
    )
    db.add(test)
    log_action(
        db,
        current_user,
        "TEST_CREATED",
        entity_type="Test",
        entity_id=test_id,
        details=f"Added test '{test.test_name}' (price {test.price:.2f}).",
        success=True,
    )
    db.commit()
    db.refresh(test)
    return test


@router.put("/{test_id}", response_model=TestOut)
def update_test(
    test_id: str,
    payload: TestUpdate,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Update an existing catalog test (Admin only)."""
    test = db.query(TestCatalog).filter(TestCatalog.test_id == test_id).first()
    if not test:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Test '{test_id}' not found.")

    duplicate = (
        db.query(TestCatalog)
        .filter(
            func.lower(TestCatalog.test_name) == payload.test_name.lower(),
            TestCatalog.test_id != test_id,
        )
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Another test named '{payload.test_name}' already exists.",
        )

    test.test_name = payload.test_name
    test.price = payload.price
    test.sample_type = payload.sample_type
    test.ref_min = payload.ref_min
    test.ref_max = payload.ref_max
    test.unit = payload.unit
    log_action(
        db,
        current_user,
        "TEST_UPDATED",
        entity_type="Test",
        entity_id=test_id,
        details=f"Updated test '{test.test_name}' (price {test.price:.2f}).",
        success=True,
    )
    db.commit()
    db.refresh(test)
    return test


@router.delete("/{test_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_test(
    test_id: str,
    db: Session = Depends(get_db),
    current_user: UserMaster = Depends(require_roles("Admin")),
):
    """Delete a test from the catalog if it is not referenced by existing orders (Admin only)."""
    test = db.query(TestCatalog).filter(TestCatalog.test_id == test_id).first()
    if not test:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Test '{test_id}' not found.")

    in_orders = db.query(OrderItems).filter(OrderItems.test_id == test_id).first()
    in_results = db.query(ResultMaster).filter(ResultMaster.test_id == test_id).first()
    if in_orders or in_results:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete test '{test.test_name}' because it is referenced by existing orders or results.",
        )

    deleted_name = test.test_name
    db.delete(test)
    log_action(
        db,
        current_user,
        "TEST_DELETED",
        entity_type="Test",
        entity_id=test_id,
        details=f"Deleted test '{deleted_name}'.",
        success=True,
    )
    db.commit()
    return None
