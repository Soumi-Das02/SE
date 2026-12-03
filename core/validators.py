from datetime import date, datetime, timedelta
import math
import re
from typing import List, Literal, Optional, Type, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from core.auth import ServiceError

TModel = TypeVar("TModel", bound=BaseModel)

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


def validate_model(schema_cls: Type[TModel], data: dict) -> TModel:
    """Validate an input dictionary with Pydantic v2, raising ServiceError(422) on failure."""
    try:
        return schema_cls.model_validate(data)
    except ValidationError as exc:
        messages = []
        for item in exc.errors():
            loc = " -> ".join(str(x) for x in item.get("loc", []) if x != "__root__")
            msg = item.get("msg", "Invalid value")
            if msg.startswith("Value error, "):
                msg = msg[len("Value error, "):]
            messages.append(f"{loc}: {msg}" if loc else msg)
        raise ServiceError(422, "; ".join(messages) if messages else "Validation error")


def _clean_non_empty(value: str, field_name: str, max_length: Optional[int] = None) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty.")
    if max_length is not None and len(cleaned) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters.")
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
        return _clean_non_empty(v, "Full name", max_length=100)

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
        return _clean_non_empty(v, "Address", max_length=255)

    @model_validator(mode="after")
    def validate_passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        return self


# ---- Admin User Management ----

class StaffUserCreate(BaseModel):
    name: str
    username: str
    password: str
    role: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Full name", max_length=100)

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
        return _clean_non_empty(v, "Patient name", max_length=100)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return _validate_phone(v)

    @field_validator("address")
    @classmethod
    def validate_address(cls, v: str) -> str:
        return _clean_non_empty(v, "Address", max_length=255)


class PatientCreate(PatientBase):
    pass


class PatientUpdate(PatientBase):
    pass


# ---- Doctors ----

class DoctorBase(BaseModel):
    name: str
    specialization: str
    phone: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _clean_non_empty(v, "Doctor name", max_length=100)

    @field_validator("specialization")
    @classmethod
    def validate_spec(cls, v: str) -> str:
        return _clean_non_empty(v, "Specialization", max_length=100)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return _validate_phone(v)


class DoctorCreate(DoctorBase):
    pass


class DoctorUpdate(DoctorBase):
    pass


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
        return _clean_non_empty(v, "Test name", max_length=120)

    @field_validator("sample_type")
    @classmethod
    def validate_sample_type(cls, v: str) -> str:
        return _clean_non_empty(v, "Sample type", max_length=50)

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, v: str) -> str:
        return _clean_non_empty(v, "Unit", max_length=30)

    @model_validator(mode="after")
    def validate_range(self):
        if self.ref_min >= self.ref_max:
            raise ValueError("Reference minimum (ref_min) must be strictly less than reference maximum (ref_max).")
        return self


class TestCreate(TestBase):
    pass


class TestUpdate(TestBase):
    pass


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
        return list(dict.fromkeys(cleaned))


class OrderStatusUpdate(BaseModel):
    status: Literal["Ordered", "Sample Collected", "Results Entered", "Approved", "Completed", "Cancelled"]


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


class AuditQueryParams(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    limit: int = Field(default=200, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)
