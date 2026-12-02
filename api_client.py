from datetime import date
from typing import Any, Callable, Dict, List, Optional

from core.auth import ServiceError
from core.database import open_session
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
    """Execute a service function inside a managed SQLAlchemy session and map ServiceError."""
    db = open_session()
    try:
        return fn(db, *args, **kwargs)
    except ServiceError as exc:
        raise APIError(exc.status_code, exc.message) from exc
    finally:
        db.close()


# ---- Auth ----

def login(username: str, password: str) -> Dict[str, Any]:
    return _call_service(auth_svc.login, username, password)


def register(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(auth_svc.register, payload)


def logout(current_user: Any) -> None:
    _call_service(auth_svc.logout, current_user)


def get_me(current_user: Any) -> Dict[str, Any]:
    return _call_service(auth_svc.get_me, current_user)


# ---- Patients ----

def get_patients(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    return _call_service(patients_svc.list_patients, current_user, q=q)


def create_patient(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(patients_svc.create_patient, current_user, payload)


def update_patient(current_user: Any, patient_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(patients_svc.update_patient, current_user, patient_id, payload)


# ---- Test Catalog ----

def get_tests(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    return _call_service(tests_svc.list_tests, current_user, q=q)


def create_test(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(tests_svc.create_test, current_user, payload)


def update_test(current_user: Any, test_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(tests_svc.update_test, current_user, test_id, payload)


def delete_test(current_user: Any, test_id: str) -> None:
    _call_service(tests_svc.delete_test, current_user, test_id)


# ---- Doctors ----

def get_doctors(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    return _call_service(doctors_svc.list_doctors, current_user, q=q)


def create_doctor(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(doctors_svc.create_doctor, current_user, payload)


def update_doctor(current_user: Any, doctor_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(doctors_svc.update_doctor, current_user, doctor_id, payload)


def delete_doctor(current_user: Any, doctor_id: str) -> None:
    _call_service(doctors_svc.delete_doctor, current_user, doctor_id)


# ---- Orders ----

def get_orders(
    current_user: Any,
    status: Optional[str] = None,
    patient_id: Optional[str] = None,
    booked_by: Optional[str] = None,
) -> List[Dict[str, Any]]:
    return _call_service(
        orders_svc.list_orders,
        current_user,
        status=status,
        patient_id=patient_id,
        booked_by=booked_by,
    )


def get_order(current_user: Any, order_id: str) -> Dict[str, Any]:
    return _call_service(orders_svc.get_order, current_user, order_id)


def create_order(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(orders_svc.create_order, current_user, payload)


def update_order_status(current_user: Any, order_id: str, status_value: str) -> Dict[str, Any]:
    return _call_service(orders_svc.update_order_status, current_user, order_id, status_value)


# ---- Samples ----

def get_samples(current_user: Any, order_id: Optional[str] = None) -> List[Dict[str, Any]]:
    return _call_service(samples_svc.list_samples, current_user, order_id=order_id)


def create_sample(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(samples_svc.create_sample, current_user, payload)


# ---- Results & Report PDF ----

def get_results(
    current_user: Any,
    order_id: Optional[str] = None,
    approval_status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    return _call_service(
        results_svc.list_results,
        current_user,
        order_id=order_id,
        approval_status=approval_status,
    )


def enter_results(current_user: Any, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    return _call_service(results_svc.enter_results, current_user, payload)


def review_order_results(
    current_user: Any,
    order_id: str,
    approval_status: str,
) -> List[Dict[str, Any]]:
    return _call_service(
        results_svc.review_order_results,
        current_user,
        order_id,
        approval_status,
    )


def review_single_result(
    current_user: Any,
    result_id: str,
    approval_status: str,
) -> Dict[str, Any]:
    return _call_service(
        results_svc.review_single_result,
        current_user,
        result_id,
        approval_status,
    )


def download_report_pdf(current_user: Any, order_id: str) -> bytes:
    return _call_service(results_svc.download_report_pdf, current_user, order_id)


# ---- Billing ----

def get_invoices(current_user: Any) -> List[Dict[str, Any]]:
    return _call_service(billing_svc.list_invoices, current_user)


def create_invoice(current_user: Any, order_id: str) -> Dict[str, Any]:
    return _call_service(billing_svc.create_invoice, current_user, order_id)


def record_payment(
    current_user: Any,
    invoice_id: str,
    amount: float,
    payment_mode: str,
) -> Dict[str, Any]:
    return _call_service(billing_svc.record_payment, current_user, invoice_id, amount, payment_mode)


def download_invoice_pdf(current_user: Any, invoice_id: str) -> bytes:
    return _call_service(billing_svc.download_invoice_pdf, current_user, invoice_id)


# ---- Dashboard ----

def get_dashboard(
    current_user: Any,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    return _call_service(
        dashboard_svc.get_dashboard_metrics,
        current_user,
        start_date=start_date,
        end_date=end_date,
    )


# ---- Patient Portal ----

def get_portal_me(current_user: Any) -> Dict[str, Any]:
    return _call_service(portal_svc.get_my_profile, current_user)


def get_portal_results(current_user: Any) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.get_my_approved_results, current_user)


def download_portal_report_pdf(current_user: Any, order_id: str) -> bytes:
    return _call_service(portal_svc.download_my_report_pdf, current_user, order_id)


def get_portal_invoices(current_user: Any) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.list_my_invoices, current_user)


def pay_portal_invoice(
    current_user: Any,
    invoice_id: str,
    amount: float,
    payment_mode: str,
) -> Dict[str, Any]:
    return _call_service(
        portal_svc.pay_my_invoice,
        current_user,
        invoice_id,
        amount,
        payment_mode,
    )


def download_portal_invoice_pdf(current_user: Any, invoice_id: str) -> bytes:
    return _call_service(portal_svc.download_my_invoice_pdf, current_user, invoice_id)


def get_portal_dashboard(current_user: Any) -> Dict[str, Any]:
    return _call_service(portal_svc.get_my_dashboard, current_user)


def get_portal_tests(current_user: Any, q: Optional[str] = None) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.list_portal_tests, current_user, q=q)


def create_portal_order(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(portal_svc.book_my_tests, current_user, payload)


def get_portal_orders(current_user: Any) -> List[Dict[str, Any]]:
    return _call_service(portal_svc.list_my_orders, current_user)


def cancel_portal_order(current_user: Any, order_id: str) -> Dict[str, Any]:
    return _call_service(portal_svc.cancel_my_order, current_user, order_id)


# ---- Admin User Management ----

def get_users(current_user: Any) -> List[Dict[str, Any]]:
    return _call_service(users_svc.list_users, current_user)


def create_user(current_user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _call_service(users_svc.create_staff_user, current_user, payload)


def update_user_status(current_user: Any, user_id: int, status_value: str) -> Dict[str, Any]:
    return _call_service(users_svc.update_user_status, current_user, user_id, status_value)


def reset_user_password(current_user: Any, user_id: int, new_password: str) -> Dict[str, Any]:
    return _call_service(users_svc.reset_user_password, current_user, user_id, new_password)


# ---- Audit Log (Admin Only) ----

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
    return _call_service(
        audit_svc.list_audit_logs,
        current_user,
        start_date=start_date,
        end_date=end_date,
        username=username,
        action=action,
        entity_type=entity_type,
        success=success,
        limit=limit,
        offset=offset,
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
