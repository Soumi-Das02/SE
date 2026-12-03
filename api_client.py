from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.exc import SQLAlchemyError
import streamlit as st

from core.auth import ServiceError
from core.database import (
    DatabaseConnectionError,
    get_active_page_session,
    open_session,
    page_session,
)
from core.services import (
    audit as audit_svc,
    auth as auth_svc,
    billing as billing_svc,
    dashboard as dashboard_svc,
    doctors as doctors_svc,
    orders as orders_svc,
    patients as patients_svc,
    portal as portal_svc,
    results as results_svc,
    samples as samples_svc,
    tests as tests_svc,
    users as users_svc,
)


class APIError(Exception):
    """Structured error raised when a backend service call fails."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _call_service(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Execute a service function inside a managed SQLAlchemy session with rollback on error."""
    holder = get_active_page_session()
    owns_session = holder is None
    try:
        db = open_session() if owns_session else holder.get_or_open()
    except DatabaseConnectionError as exc:
        raise APIError(503, str(exc)) from None
    except SQLAlchemyError:
        raise APIError(503, "Database connection failed. Please try again.") from None

    try:
        return fn(db, *args, **kwargs)
    except ServiceError as exc:
        db.rollback()
        raise APIError(exc.status_code, exc.message) from exc
    except SQLAlchemyError:
        db.rollback()
        raise APIError(500, "A database error occurred while processing the request.") from None
    except Exception:
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def _auth_cache_key(current_user: Any) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """Extract stable scalar cache key parts (user_id, role, patient_id) without caching raw secrets."""
    if isinstance(current_user, dict):
        raw_id = current_user.get("user_id")
        uid = int(raw_id) if raw_id is not None else None
        return (uid, current_user.get("role"), current_user.get("patient_id"))
    if current_user is not None and hasattr(current_user, "user_id"):
        return (
            int(current_user.user_id),
            getattr(current_user, "role", None),
            getattr(current_user, "patient_id", None),
        )
    return (None, None, None)


def _clear_read_caches(*caches: Any) -> None:
    """Clear selected st.cache_data caches (preserving function availability outside full runtime)."""
    for fn in caches:
        clear = getattr(fn, "clear", None)
        if callable(clear):
            clear()


# ---- Auth ----

def login(username: str, password: str) -> Dict[str, Any]:
    result = _call_service(auth_svc.login, username, password)
    _clear_read_caches(_cached_audit_logs)
    return result


def register(payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(auth_svc.register, payload)
    _clear_read_caches(_cached_patients, _cached_users, _cached_dashboard, _cached_audit_logs)
    return result


def logout(current_user: Any) -> None:
    _call_service(auth_svc.logout, current_user)
    _clear_read_caches(_cached_audit_logs)


def get_me(current_user: Any) -> Dict[str, Any]:
    return _call_service(auth_svc.get_me, current_user)


# ---- Patients ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_patients(
    user_id: Optional[int],
    role: Optional[str],
    q: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(patients_svc.list_patients, _current_user, q=q)


def get_patients(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_patients(user_id, role, q, current_user)


def create_patient(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(patients_svc.create_patient, current_user, payload)
    _clear_read_caches(
        _cached_patients,
        _cached_dashboard,
        _cached_portal_me,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def update_patient(current_user: Any, patient_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(patients_svc.update_patient, current_user, patient_id, payload)
    _clear_read_caches(
        _cached_patients,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_me,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


# ---- Test Catalog ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_tests(
    user_id: Optional[int],
    role: Optional[str],
    q: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(tests_svc.list_tests, _current_user, q=q)


def get_tests(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_tests(user_id, role, q, current_user)


def create_test(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(tests_svc.create_test, current_user, payload)
    _clear_read_caches(_cached_tests, _cached_portal_tests, _cached_dashboard, _cached_audit_logs)
    return result


def update_test(current_user: Any, test_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(tests_svc.update_test, current_user, test_id, payload)
    _clear_read_caches(_cached_tests, _cached_portal_tests, _cached_dashboard, _cached_audit_logs)
    return result


def delete_test(current_user: Any, test_id: str) -> None:
    _call_service(tests_svc.delete_test, current_user, test_id)
    _clear_read_caches(_cached_tests, _cached_portal_tests, _cached_dashboard, _cached_audit_logs)


# ---- Doctors ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_doctors(
    user_id: Optional[int],
    role: Optional[str],
    q: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(doctors_svc.list_doctors, _current_user, q=q)


def get_doctors(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_doctors(user_id, role, q, current_user)


def create_doctor(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(doctors_svc.create_doctor, current_user, payload)
    _clear_read_caches(_cached_doctors, _cached_orders, _cached_order, _cached_audit_logs)
    return result


def update_doctor(current_user: Any, doctor_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(doctors_svc.update_doctor, current_user, doctor_id, payload)
    _clear_read_caches(_cached_doctors, _cached_orders, _cached_order, _cached_audit_logs)
    return result


def delete_doctor(current_user: Any, doctor_id: str) -> None:
    _call_service(doctors_svc.delete_doctor, current_user, doctor_id)
    _clear_read_caches(_cached_doctors, _cached_orders, _cached_order, _cached_audit_logs)


# ---- Orders ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_orders(
    user_id: Optional[int],
    role: Optional[str],
    status: Optional[str],
    patient_id: Optional[str],
    booked_by: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(
        orders_svc.list_orders,
        _current_user,
        status=status,
        patient_id=patient_id,
        booked_by=booked_by,
    )


def get_orders(
    current_user: Any,
    status: Optional[str] = None,
    patient_id: Optional[str] = None,
    booked_by: Optional[str] = None,
) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_orders(user_id, role, status, patient_id, booked_by, current_user)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_order(
    user_id: Optional[int],
    role: Optional[str],
    order_id: str,
    _current_user: Any,
) -> Dict[str, Any]:
    return _call_service(orders_svc.get_order, _current_user, order_id)


def get_order(current_user: Any, order_id: str) -> Dict[str, Any]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_order(user_id, role, order_id, current_user)


def create_order(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(orders_svc.create_order, current_user, payload)
    _clear_read_caches(
        _cached_orders,
        _cached_order,
        _cached_samples,
        _cached_results,
        _cached_invoices,
        _cached_dashboard,
        _cached_portal_orders,
        _cached_portal_results,
        _cached_portal_invoices,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def update_order_status(current_user: Any, order_id: str, status_value: str) -> Dict[str, Any]:
    result = _call_service(orders_svc.update_order_status, current_user, order_id, status_value)
    _clear_read_caches(
        _cached_orders,
        _cached_order,
        _cached_samples,
        _cached_results,
        _cached_invoices,
        _cached_dashboard,
        _cached_portal_orders,
        _cached_portal_results,
        _cached_portal_invoices,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


# ---- Samples ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_samples(
    user_id: Optional[int],
    role: Optional[str],
    order_id: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(samples_svc.list_samples, _current_user, order_id=order_id)


def get_samples(current_user: Any, order_id: Optional[str] = None) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_samples(user_id, role, order_id, current_user)


def create_sample(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(samples_svc.create_sample, current_user, payload)
    _clear_read_caches(
        _cached_samples,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


# ---- Results & Report PDF ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_results(
    user_id: Optional[int],
    role: Optional[str],
    order_id: Optional[str],
    approval_status: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(
        results_svc.list_results,
        _current_user,
        order_id=order_id,
        approval_status=approval_status,
    )


def get_results(
    current_user: Any,
    order_id: Optional[str] = None,
    approval_status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_results(user_id, role, order_id, approval_status, current_user)


def enter_results(current_user: Any, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    result = _call_service(results_svc.enter_results, current_user, payload)
    _clear_read_caches(
        _cached_results,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_results,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def review_order_results(
    current_user: Any,
    order_id: str,
    approval_status: str,
) -> List[Dict[str, Any]]:
    result = _call_service(
        results_svc.review_order_results,
        current_user,
        order_id,
        approval_status,
    )
    _clear_read_caches(
        _cached_results,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_results,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def review_single_result(
    current_user: Any,
    result_id: str,
    approval_status: str,
) -> Dict[str, Any]:
    result = _call_service(
        results_svc.review_single_result,
        current_user,
        result_id,
        approval_status,
    )
    _clear_read_caches(
        _cached_results,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_results,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def download_report_pdf(current_user: Any, order_id: str) -> bytes:
    return _call_service(results_svc.download_report_pdf, current_user, order_id)


# ---- Billing ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_invoices(
    user_id: Optional[int],
    role: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(billing_svc.list_invoices, _current_user)


def get_invoices(current_user: Any) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_invoices(user_id, role, current_user)


def create_invoice(current_user: Any, order_id: str) -> Dict[str, Any]:
    result = _call_service(billing_svc.create_invoice, current_user, order_id)
    _clear_read_caches(
        _cached_invoices,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_invoices,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def record_payment(
    current_user: Any,
    invoice_id: str,
    amount: float,
    payment_mode: str,
) -> Dict[str, Any]:
    result = _call_service(billing_svc.record_payment, current_user, invoice_id, amount, payment_mode)
    _clear_read_caches(
        _cached_invoices,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_portal_invoices,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_audit_logs,
    )
    return result


def download_invoice_pdf(current_user: Any, invoice_id: str) -> bytes:
    return _call_service(billing_svc.download_invoice_pdf, current_user, invoice_id)


# ---- Dashboard ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_dashboard(
    user_id: Optional[int],
    role: Optional[str],
    start_date: Optional[date],
    end_date: Optional[date],
    _current_user: Any,
) -> Dict[str, Any]:
    return _call_service(
        dashboard_svc.get_dashboard_metrics,
        _current_user,
        start_date=start_date,
        end_date=end_date,
    )


def get_dashboard(
    current_user: Any,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_dashboard(user_id, role, start_date, end_date, current_user)


# ---- Patient Portal ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_portal_me(
    user_id: Optional[int],
    role: Optional[str],
    patient_id: Optional[str],
    _current_user: Any,
) -> Dict[str, Any]:
    return _call_service(portal_svc.get_my_profile, _current_user)


def get_portal_me(current_user: Any) -> Dict[str, Any]:
    user_id, role, patient_id = _auth_cache_key(current_user)
    return _cached_portal_me(user_id, role, patient_id, current_user)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_portal_results(
    user_id: Optional[int],
    role: Optional[str],
    patient_id: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.get_my_approved_results, _current_user)


def get_portal_results(current_user: Any) -> List[Dict[str, Any]]:
    user_id, role, patient_id = _auth_cache_key(current_user)
    return _cached_portal_results(user_id, role, patient_id, current_user)


def download_portal_report_pdf(current_user: Any, order_id: str) -> bytes:
    return _call_service(portal_svc.download_my_report_pdf, current_user, order_id)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_portal_invoices(
    user_id: Optional[int],
    role: Optional[str],
    patient_id: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.list_my_invoices, _current_user)


def get_portal_invoices(current_user: Any) -> List[Dict[str, Any]]:
    user_id, role, patient_id = _auth_cache_key(current_user)
    return _cached_portal_invoices(user_id, role, patient_id, current_user)


def pay_portal_invoice(
    current_user: Any,
    invoice_id: str,
    amount: float,
    payment_mode: str,
) -> Dict[str, Any]:
    result = _call_service(
        portal_svc.pay_my_invoice,
        current_user,
        invoice_id,
        amount,
        payment_mode,
    )
    _clear_read_caches(
        _cached_portal_invoices,
        _cached_portal_orders,
        _cached_portal_dashboard,
        _cached_invoices,
        _cached_orders,
        _cached_order,
        _cached_dashboard,
        _cached_audit_logs,
    )
    return result


def download_portal_invoice_pdf(current_user: Any, invoice_id: str) -> bytes:
    return _call_service(portal_svc.download_my_invoice_pdf, current_user, invoice_id)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_portal_dashboard(
    user_id: Optional[int],
    role: Optional[str],
    patient_id: Optional[str],
    _current_user: Any,
) -> Dict[str, Any]:
    return _call_service(portal_svc.get_my_dashboard, _current_user)


def get_portal_dashboard(current_user: Any) -> Dict[str, Any]:
    user_id, role, patient_id = _auth_cache_key(current_user)
    return _cached_portal_dashboard(user_id, role, patient_id, current_user)


@st.cache_data(ttl=30, show_spinner=False)
def _cached_portal_tests(
    user_id: Optional[int],
    role: Optional[str],
    patient_id: Optional[str],
    q: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.list_portal_tests, _current_user, q=q)


def get_portal_tests(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    user_id, role, patient_id = _auth_cache_key(current_user)
    return _cached_portal_tests(user_id, role, patient_id, q, current_user)


def create_portal_order(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(portal_svc.book_my_tests, current_user, payload)
    _clear_read_caches(
        _cached_portal_orders,
        _cached_portal_invoices,
        _cached_portal_dashboard,
        _cached_orders,
        _cached_order,
        _cached_invoices,
        _cached_dashboard,
        _cached_audit_logs,
    )
    return result


@st.cache_data(ttl=30, show_spinner=False)
def _cached_portal_orders(
    user_id: Optional[int],
    role: Optional[str],
    patient_id: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.list_my_orders, _current_user)


def get_portal_orders(current_user: Any) -> List[Dict[str, Any]]:
    user_id, role, patient_id = _auth_cache_key(current_user)
    return _cached_portal_orders(user_id, role, patient_id, current_user)


def cancel_portal_order(current_user: Any, order_id: str) -> Dict[str, Any]:
    result = _call_service(portal_svc.cancel_my_order, current_user, order_id)
    _clear_read_caches(
        _cached_portal_orders,
        _cached_portal_invoices,
        _cached_portal_dashboard,
        _cached_orders,
        _cached_order,
        _cached_invoices,
        _cached_dashboard,
        _cached_audit_logs,
    )
    return result


# ---- Admin User Management ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_users(
    user_id: Optional[int],
    role: Optional[str],
    _current_user: Any,
) -> List[Dict[str, Any]]:
    return _call_service(users_svc.list_users, _current_user)


def get_users(current_user: Any) -> List[Dict[str, Any]]:
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_users(user_id, role, current_user)


def create_user(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    result = _call_service(users_svc.create_staff_user, current_user, payload)
    _clear_read_caches(_cached_users, _cached_audit_logs)
    return result


def update_user_status(current_user: Any, user_id: int, status_value: str) -> Dict[str, Any]:
    result = _call_service(users_svc.update_user_status, current_user, user_id, status_value)
    _clear_all_read_caches()
    return result


def reset_user_password(current_user: Any, user_id: int, new_password: str) -> Dict[str, Any]:
    result = _call_service(users_svc.reset_user_password, current_user, user_id, new_password)
    _clear_all_read_caches()
    return result


# ---- Audit Log (Admin Only) ----

@st.cache_data(ttl=30, show_spinner=False)
def _cached_audit_logs(
    user_id: Optional[int],
    role: Optional[str],
    start_date: Optional[date],
    end_date: Optional[date],
    username: Optional[str],
    action: Optional[str],
    entity_type: Optional[str],
    success: Optional[bool],
    limit: int,
    offset: int,
    _current_user: Any,
) -> Dict[str, Any]:
    return _call_service(
        audit_svc.list_audit_logs,
        _current_user,
        start_date=start_date,
        end_date=end_date,
        username=username,
        action=action,
        entity_type=entity_type,
        success=success,
        limit=limit,
        offset=offset,
    )


def get_audit_logs(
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
    user_id, role, _ = _auth_cache_key(current_user)
    return _cached_audit_logs(
        user_id,
        role,
        start_date,
        end_date,
        username,
        action,
        entity_type,
        success,
        limit,
        offset,
        current_user,
    )


def export_audit_csv(
    current_user: Any,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    success: Optional[bool] = None,
) -> bytes:
    return _call_service(
        audit_svc.export_audit_logs_csv,
        current_user,
        start_date=start_date,
        end_date=end_date,
        username=username,
        action=action,
        entity_type=entity_type,
        success=success,
    )


def _clear_all_read_caches() -> None:
    """Clear all cached read functions (used when user status or credentials change)."""
    _clear_read_caches(
        _cached_patients,
        _cached_tests,
        _cached_doctors,
        _cached_orders,
        _cached_order,
        _cached_samples,
        _cached_results,
        _cached_invoices,
        _cached_dashboard,
        _cached_portal_me,
        _cached_portal_results,
        _cached_portal_invoices,
        _cached_portal_dashboard,
        _cached_portal_tests,
        _cached_portal_orders,
        _cached_users,
        _cached_audit_logs,
    )
