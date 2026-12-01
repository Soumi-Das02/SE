from datetime import date
import os
from typing import Any, Dict, List, Optional
import requests

BACKEND_URL = os.getenv("LAB_BACKEND_URL", "http://localhost:8000")
_SESSION = requests.Session()


class APIError(Exception):
    """Structured error raised when a backend REST call fails."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _extract_error_message(resp: requests.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text or f"HTTP {resp.status_code} error"

    detail = data.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = []
        for item in detail:
            if isinstance(item, dict):
                loc = " -> ".join(str(x) for x in item.get("loc", []) if x != "body")
                msg = item.get("msg", "Invalid value")
                # Strip Pydantic's "Value error, " prefix for cleaner UX
                if msg.startswith("Value error, "):
                    msg = msg[len("Value error, "):]
                messages.append(f"{loc}: {msg}" if loc else msg)
            else:
                messages.append(str(item))
        return "; ".join(messages) if messages else "Validation error"
    return str(data)


def _request(
    method: str,
    path: str,
    token: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
    json: Optional[Dict[str, Any]] = None,
    expect_bytes: bool = False,
) -> Any:
    headers: Dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = _SESSION.request(
            method=method,
            url=f"{BACKEND_URL}{path}",
            headers=headers,
            params=params,
            json=json,
            timeout=15,
        )
    except requests.ConnectionError:
        raise APIError(
            0,
            f"Unable to reach the backend API at {BACKEND_URL}. Please ensure FastAPI is running.",
        )
    except requests.RequestException as exc:
        raise APIError(0, f"Request failed: {exc}")

    if resp.status_code >= 400:
        raise APIError(resp.status_code, _extract_error_message(resp))

    if expect_bytes:
        return resp.content
    if resp.status_code == 204 or not resp.content:
        return None
    return resp.json()


# ---- Auth ----

def login(username: str, password: str) -> Dict[str, Any]:
    return _request("POST", "/auth/login", json={"username": username, "password": password})


def register(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/auth/register", json=payload)


def get_me(token: str) -> Dict[str, Any]:
    return _request("GET", "/auth/me", token=token)


# ---- Patients ----

def get_patients(token: str, q: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {"q": q} if q else None
    return _request("GET", "/patients", token=token, params=params)


def create_patient(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/patients", token=token, json=payload)


def update_patient(token: str, patient_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("PUT", f"/patients/{patient_id}", token=token, json=payload)


# ---- Test Catalog ----

def get_tests(token: str, q: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {"q": q} if q else None
    return _request("GET", "/tests", token=token, params=params)


def create_test(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/tests", token=token, json=payload)


def update_test(token: str, test_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("PUT", f"/tests/{test_id}", token=token, json=payload)


def delete_test(token: str, test_id: str) -> None:
    _request("DELETE", f"/tests/{test_id}", token=token)


# ---- Doctors ----

def get_doctors(token: str, q: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {"q": q} if q else None
    return _request("GET", "/doctors", token=token, params=params)


def create_doctor(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/doctors", token=token, json=payload)


def update_doctor(token: str, doctor_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("PUT", f"/doctors/{doctor_id}", token=token, json=payload)


def delete_doctor(token: str, doctor_id: str) -> None:
    _request("DELETE", f"/doctors/{doctor_id}", token=token)


# ---- Orders ----

def get_orders(
    token: str,
    status: Optional[str] = None,
    patient_id: Optional[str] = None,
    booked_by: Optional[str] = None,
) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {}
    if status:
        params["status"] = status
    if patient_id:
        params["patient_id"] = patient_id
    if booked_by:
        params["booked_by"] = booked_by
    return _request("GET", "/orders", token=token, params=params or None)


def get_order(token: str, order_id: str) -> Dict[str, Any]:
    return _request("GET", f"/orders/{order_id}", token=token)


def create_order(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/orders", token=token, json=payload)


def update_order_status(token: str, order_id: str, status_value: str) -> Dict[str, Any]:
    return _request("PATCH", f"/orders/{order_id}/status", token=token, json={"status": status_value})


# ---- Samples ----

def get_samples(token: str, order_id: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {"order_id": order_id} if order_id else None
    return _request("GET", "/samples", token=token, params=params)


def create_sample(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/samples", token=token, json=payload)


# ---- Results & Report PDF ----

def get_results(
    token: str,
    order_id: Optional[str] = None,
    approval_status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {}
    if order_id:
        params["order_id"] = order_id
    if approval_status:
        params["approval_status"] = approval_status
    return _request("GET", "/results", token=token, params=params or None)


def enter_results(token: str, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    return _request("POST", "/results", token=token, json=payload)


def review_order_results(token: str, order_id: str, approval_status: str) -> List[Dict[str, Any]]:
    return _request(
        "POST",
        f"/results/order/{order_id}/review",
        token=token,
        json={"approval_status": approval_status},
    )


def review_single_result(token: str, result_id: str, approval_status: str) -> Dict[str, Any]:
    return _request(
        "POST",
        f"/results/{result_id}/review",
        token=token,
        json={"approval_status": approval_status},
    )


def download_report_pdf(token: str, order_id: str) -> bytes:
    return _request("GET", f"/results/order/{order_id}/pdf", token=token, expect_bytes=True)


# ---- Billing ----

def get_invoices(token: str) -> List[Dict[str, Any]]:
    return _request("GET", "/billing", token=token)


def create_invoice(token: str, order_id: str) -> Dict[str, Any]:
    return _request("POST", "/billing/invoices", token=token, json={"order_id": order_id})


def record_payment(token: str, invoice_id: str, amount: float, payment_mode: str) -> Dict[str, Any]:
    return _request(
        "POST",
        f"/billing/invoices/{invoice_id}/pay",
        token=token,
        json={"amount": amount, "payment_mode": payment_mode},
    )


def download_invoice_pdf(token: str, invoice_id: str) -> bytes:
    return _request("GET", f"/billing/invoices/{invoice_id}/pdf", token=token, expect_bytes=True)


# ---- Dashboard ----

def get_dashboard(
    token: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}
    if start_date:
        params["start_date"] = start_date.isoformat()
    if end_date:
        params["end_date"] = end_date.isoformat()
    return _request("GET", "/dashboard", token=token, params=params or None)


# ---- Patient Portal ----

def get_portal_me(token: str) -> Dict[str, Any]:
    return _request("GET", "/portal/me", token=token)


def get_portal_results(token: str) -> List[Dict[str, Any]]:
    return _request("GET", "/portal/results", token=token)


def download_portal_report_pdf(token: str, order_id: str) -> bytes:
    return _request("GET", f"/portal/orders/{order_id}/report.pdf", token=token, expect_bytes=True)


def get_portal_invoices(token: str) -> List[Dict[str, Any]]:
    return _request("GET", "/portal/invoices", token=token)


def pay_portal_invoice(token: str, invoice_id: str, amount: float, payment_mode: str) -> Dict[str, Any]:
    return _request(
        "POST",
        f"/portal/invoices/{invoice_id}/pay",
        token=token,
        json={"amount": amount, "payment_mode": payment_mode},
    )


def download_portal_invoice_pdf(token: str, invoice_id: str) -> bytes:
    return _request("GET", f"/portal/invoices/{invoice_id}/pdf", token=token, expect_bytes=True)


def get_portal_dashboard(token: str) -> Dict[str, Any]:
    return _request("GET", "/portal/dashboard", token=token)


def get_portal_tests(token: str, q: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {"q": q} if q else None
    return _request("GET", "/portal/tests", token=token, params=params)


def create_portal_order(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/portal/orders", token=token, json=payload)


def get_portal_orders(token: str) -> List[Dict[str, Any]]:
    return _request("GET", "/portal/orders", token=token)


def cancel_portal_order(token: str, order_id: str) -> Dict[str, Any]:
    return _request("POST", f"/portal/orders/{order_id}/cancel", token=token)


# ---- Admin User Management ----

def get_users(token: str) -> List[Dict[str, Any]]:
    return _request("GET", "/users", token=token)


def create_user(token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/users", token=token, json=payload)


def update_user_status(token: str, user_id: int, status_value: str) -> Dict[str, Any]:
    return _request(
        "PATCH",
        f"/users/{user_id}/status",
        token=token,
        json={"status": status_value},
    )


def reset_user_password(token: str, user_id: int, new_password: str) -> Dict[str, Any]:
    return _request(
        "POST",
        f"/users/{user_id}/reset-password",
        token=token,
        json={"new_password": new_password},
    )


# ---- Audit Log (Admin Only) ----

def _audit_params(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    success: Optional[bool] = None,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}
    if start_date:
        params["start_date"] = start_date.isoformat()
    if end_date:
        params["end_date"] = end_date.isoformat()
    if username and username.strip():
        params["username"] = username.strip()
    if action and action != "All":
        params["action"] = action
    if entity_type and entity_type != "All":
        params["entity_type"] = entity_type
    if success is not None:
        params["success"] = str(success).lower()
    return params


def get_audit_logs(
    token: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    success: Optional[bool] = None,
    limit: int = 200,
    offset: int = 0,
) -> Dict[str, Any]:
    params = _audit_params(start_date, end_date, username, action, entity_type, success)
    params["limit"] = limit
    params["offset"] = offset
    return _request("GET", "/audit", token=token, params=params)


def export_audit_csv(
    token: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    username: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    success: Optional[bool] = None,
) -> bytes:
    params = _audit_params(start_date, end_date, username, action, entity_type, success)
    return _request("GET", "/audit/export", token=token, params=params or None, expect_bytes=True)
