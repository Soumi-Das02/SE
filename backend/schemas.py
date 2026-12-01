from datetime import date, datetime, timedelta
import math
import re
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PHONE_RE = re.compile(r"^\d{10}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{4,30}$")

VALID_ROLES = ("Admin", "Lab Technician", "Doctor", "Patient")
VALID_GENDERS = ("Male", "Female", "Other")
VALID_ORDER_STATUSES = (
    "Ordered",
    "Sample Collected",
    "Results Entered",
    "Approved",
    "Completed",
    "Cancelled",
)
VALID_COLLECTION_TYPES = ("Lab Visit", "Home Collection")
VALID_PREFERRED_SLOTS = ("Morning 7-10", "Midday 10-1", "Afternoon 2-5")
VALID_PAYMENT_MODES = ("Cash", "Card", "UPI")


def _clean_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty.")
    return cleaned


def _validate_phone(value: str) -> str:
    cleaned = value.strip()
    if not PHONE_RE.match(cleaned):
        raise ValueError("Phone number must be exactly 10 digits.")
    return cleaned


def _validate_username(value: str) -> str:
    cleaned = value.strip()
    if not USERNAME_RE.match(cleaned):
        raise ValueError(
            "Username must be 4 to 30 characters and contain only letters, digits, and underscores."
        )
    return cleaned


def _validate_password(value: str) -> str:
    if len(value) < 8 or len(value.encode("utf-8")) > 72:
        raise ValueError("Password must be between 8 and 72 characters.")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("Password must contain at least one letter and one digit.")
    return value


# ---- Auth ----

class LoginRequest(BaseModel):
    username: str
    password: str

    @field_validator("username", "password")
    @classmethod
    def check_not_empty(cls, v: str) -> str:
        return _clean_non_empty(v, "Credentials")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    name: str
    username: str
    role: str
    status: str
    patient_id: Optional[str] = None


class RegisterRequest(BaseModel):
    name: str
    username: str
    password: str
    confirm_password: str
    age: int = Field(..., ge=0, le=120)
    gender: Literal["Male", "Female", "Other"]
    phone: str
    address: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Full name")

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _validate_username(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return _validate_phone(v)

    @field_validator("address")
    @classmethod
    def validate_address(cls, v: str) -> str:
        return _clean_non_empty(v, "Address")

    @model_validator(mode="after")
    def validate_passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        return self


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---- Admin User Management ----

class StaffUserCreate(BaseModel):
    name: str
    username: str
    password: str
    role: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Full name")

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _validate_username(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("role")
    @classmethod
    def validate_role_not_empty(cls, v: str) -> str:
        return _clean_non_empty(v, "Role")


class UserStatusUpdate(BaseModel):
    status: Literal["Active", "Inactive"]


class UserPasswordReset(BaseModel):
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _validate_password(v)


# ---- Patients ----

class PatientBase(BaseModel):
    name: str
    age: int = Field(..., ge=0, le=120)
    gender: Literal["Male", "Female", "Other"]
    phone: str
    address: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Patient name")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return _validate_phone(v)

    @field_validator("address")
    @classmethod
    def validate_address(cls, v: str) -> str:
        return _clean_non_empty(v, "Address")


class PatientCreate(PatientBase):
    pass


class PatientUpdate(PatientBase):
    pass


class PatientOut(PatientBase):
    model_config = ConfigDict(from_attributes=True)

    patient_id: str


# ---- Doctors ----

class DoctorBase(BaseModel):
    name: str
    specialization: str
    phone: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Doctor name")

    @field_validator("specialization")
    @classmethod
    def validate_spec(cls, v: str) -> str:
        return _clean_non_empty(v, "Specialization")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return _validate_phone(v)


class DoctorCreate(DoctorBase):
    pass


class DoctorUpdate(DoctorBase):
    pass


class DoctorOut(DoctorBase):
    model_config = ConfigDict(from_attributes=True)

    doctor_id: str


# ---- Tests ----

class TestBase(BaseModel):
    test_name: str
    price: float = Field(..., gt=0)
    sample_type: str
    ref_min: float
    ref_max: float
    unit: str

    @field_validator("test_name")
    @classmethod
    def validate_test_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Test name")

    @field_validator("sample_type")
    @classmethod
    def validate_sample_type(cls, v: str) -> str:
        return _clean_non_empty(v, "Sample type")

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, v: str) -> str:
        return _clean_non_empty(v, "Unit")

    @model_validator(mode="after")
    def validate_range(self):
        if self.ref_min >= self.ref_max:
            raise ValueError("Reference minimum (ref_min) must be strictly less than reference maximum (ref_max).")
        return self


class TestCreate(TestBase):
    pass


class TestUpdate(TestBase):
    pass


class TestOut(TestBase):
    model_config = ConfigDict(from_attributes=True)

    test_id: str


# ---- Orders ----

class OrderCreate(BaseModel):
    patient_id: str
    doctor_id: Optional[str] = None
    test_ids: List[str] = Field(..., min_length=1)
    collection_type: Literal["Lab Visit", "Home Collection"] = "Lab Visit"
    preferred_date: Optional[date] = None
    preferred_slot: Optional[Literal["Morning 7-10", "Midday 10-1", "Afternoon 2-5"]] = None

    @field_validator("patient_id")
    @classmethod
    def validate_patient(cls, v: str) -> str:
        return _clean_non_empty(v, "Patient ID")

    @field_validator("test_ids")
    @classmethod
    def validate_tests(cls, v: List[str]) -> List[str]:
        cleaned = [t.strip() for t in v if t and t.strip()]
        if not cleaned:
            raise ValueError("At least one test must be selected.")
        # Preserve order while removing duplicates
        return list(dict.fromkeys(cleaned))


class OrderStatusUpdate(BaseModel):
    status: Literal["Ordered", "Sample Collected", "Results Entered", "Approved", "Completed", "Cancelled"]


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    test_id: str
    test_name: str
    price: float
    sample_type: str
    ref_min: float
    ref_max: float
    unit: str


class OrderOut(BaseModel):
    order_id: str
    patient_id: str
    patient_name: str
    patient_phone: str
    doctor_id: Optional[str] = None
    doctor_name: Optional[str] = None
    order_date: datetime
    total_cost: float
    status: str
    allowed_next_statuses: List[str] = []
    collection_type: str = "Lab Visit"
    preferred_date: Optional[date] = None
    preferred_slot: Optional[str] = None
    booked_by: str = "Staff"
    items: List[OrderItemOut] = []


# ---- Samples ----

class SampleCreate(BaseModel):
    order_id: str
    sample_type: str
    collection_time: Optional[datetime] = None
    status: Literal["Collected", "Processing", "Completed"] = "Collected"

    @field_validator("order_id")
    @classmethod
    def validate_order_id(cls, v: str) -> str:
        return _clean_non_empty(v, "Order ID")

    @field_validator("sample_type")
    @classmethod
    def validate_sample_type(cls, v: str) -> str:
        return _clean_non_empty(v, "Sample type")


class SampleOut(BaseModel):
    sample_id: str
    order_id: str
    patient_id: str
    patient_name: str
    sample_type: str
    collection_time: datetime
    status: str


# ---- Results ----

class ResultEntryItem(BaseModel):
    test_id: str
    result_value: float

    @field_validator("test_id")
    @classmethod
    def validate_test_id(cls, v: str) -> str:
        return _clean_non_empty(v, "Test ID")

    @field_validator("result_value")
    @classmethod
    def validate_finite(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError("Result value must be a valid finite number.")
        return v


class ResultBatchCreate(BaseModel):
    order_id: str
    sample_id: Optional[str] = None
    entries: List[ResultEntryItem] = Field(..., min_length=1)

    @field_validator("order_id")
    @classmethod
    def validate_order_id(cls, v: str) -> str:
        return _clean_non_empty(v, "Order ID")


class ResultReviewRequest(BaseModel):
    approval_status: Literal["Approved", "Rejected"]


class ResultOut(BaseModel):
    result_id: str
    sample_id: str
    order_id: str
    patient_id: str
    patient_name: str
    patient_age: int
    patient_gender: str
    test_id: str
    test_name: str
    unit: str
    ref_min: float
    ref_max: float
    result_value: float
    flag: str
    approval_status: str
    approved_by: Optional[int] = None
    approver_name: Optional[str] = None
    approval_date: Optional[datetime] = None


# ---- Billing ----

class InvoiceCreate(BaseModel):
    order_id: str

    @field_validator("order_id")
    @classmethod
    def validate_order_id(cls, v: str) -> str:
        return _clean_non_empty(v, "Order ID")


class PaymentCreate(BaseModel):
    amount: float = Field(..., gt=0)
    payment_mode: Literal["Cash", "Card", "UPI"]

    @field_validator("amount")
    @classmethod
    def validate_finite_amount(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v) or v <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        return round(v, 2)


class BillingOut(BaseModel):
    invoice_id: str
    order_id: str
    patient_id: str
    patient_name: str
    amount: float
    amount_paid: float
    balance_due: float
    payment_mode: Optional[str] = None
    payment_status: str
    invoice_date: datetime


# ---- Dashboard ----

class StatusCount(BaseModel):
    status: str
    count: int


class RevenueByDate(BaseModel):
    date: str
    revenue: float


class TopTestCount(BaseModel):
    test_name: str
    count: int


class DashboardOut(BaseModel):
    total_patients: int
    orders_today: int
    pending_results: int
    revenue_collected: float
    orders_in_range: int
    orders_by_status: List[StatusCount]
    revenue_by_date: List[RevenueByDate]
    most_ordered_tests: List[TopTestCount]


# ---- Patient Portal ----

class PatientPaymentCreate(BaseModel):
    amount: float = Field(..., gt=0)
    payment_mode: Literal["Card", "UPI"]

    @field_validator("amount")
    @classmethod
    def validate_finite_amount(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v) or v <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        return round(v, 2)


class PortalResultItem(BaseModel):
    result_id: str
    sample_id: str
    test_id: str
    test_name: str
    result_value: float
    unit: str
    ref_min: float
    ref_max: float
    flag: str
    approval_date: Optional[datetime] = None
    approver_name: Optional[str] = None


class PortalOrderResultsOut(BaseModel):
    order_id: str
    order_date: datetime
    doctor_name: Optional[str] = None
    approval_date: Optional[datetime] = None
    results: List[PortalResultItem]


class PortalRecentOrder(BaseModel):
    order_id: str
    order_date: datetime
    total_cost: float
    status: str
    test_count: int


class FlagCount(BaseModel):
    flag: str
    count: int


class PortalDashboardOut(BaseModel):
    total_tests_taken: int
    total_billed: float
    total_paid: float
    outstanding_balance: float
    flag_counts: List[FlagCount]
    pending_reports: int
    recent_orders: List[PortalRecentOrder]


class PatientOrderCreate(BaseModel):
    test_ids: List[str] = Field(..., min_length=1)
    collection_type: Literal["Lab Visit", "Home Collection"]
    preferred_date: date
    preferred_slot: Literal["Morning 7-10", "Midday 10-1", "Afternoon 2-5"]

    @field_validator("test_ids")
    @classmethod
    def validate_test_ids(cls, v: List[str]) -> List[str]:
        cleaned = [t.strip() for t in v if isinstance(t, str) and t.strip()]
        if not cleaned or len(cleaned) != len(v):
            raise ValueError("At least one valid test ID must be selected.")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("Duplicate test IDs are not allowed.")
        return cleaned

    @field_validator("preferred_date")
    @classmethod
    def validate_preferred_date(cls, v: date) -> date:
        today = date.today()
        max_date = today + timedelta(days=30)
        if v < today or v > max_date:
            raise ValueError("Preferred date must be between today and 30 days ahead.")
        return v


class PortalOrderOut(BaseModel):
    order_id: str
    order_date: datetime
    status: str
    total_cost: float
    collection_type: str
    preferred_date: Optional[date] = None
    preferred_slot: Optional[str] = None
    booked_by: str
    invoice_id: Optional[str] = None
    payment_status: Optional[str] = None
    amount_paid: float = 0.0
    can_cancel: bool = False
    tests: List[OrderItemOut] = []


# ---- Audit Log ----

class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    log_id: int
    timestamp: datetime
    user_id: Optional[int] = None
    username: str
    role: Optional[str] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    details: Optional[str] = None
    success: bool


class AuditListOut(BaseModel):
    total: int
    items: List[AuditLogOut]
