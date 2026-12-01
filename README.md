# Medical Laboratory Management System

A full-stack prototype web application built for a college Software Engineering project using **FastAPI**, **SQLAlchemy (SQLite)**, **JWT + bcrypt RBAC**, **ReportLab PDF generation**, **Plotly**, and a **Streamlit** multipage front-end.

---

## Architecture Overview

- **Back-end (`backend/`)**: REST API powered by FastAPI + Uvicorn, SQLite via SQLAlchemy ORM, Pydantic v2 validation, bcrypt password hashing, JWT authentication (`python-jose`), and ReportLab PDF generation.
- **Front-end (`frontend/`)**: Multipage Streamlit application communicating exclusively with the FastAPI REST API via the `requests` library (`frontend/api_client.py`). The front-end never accesses SQLite directly.
- **Role-Based Access Control (RBAC)**:

| Role | Access Scope |
| :--- | :--- |
| **Admin** | Full access to all modules, billing & payment management, analytics dashboard, test catalog, and doctors |
| **Lab Technician** | View/search/register patients, create/track orders (with auto-created invoices), collect samples, enter results, download approved report PDFs |
| **Doctor** | View entered results, approve/reject diagnostic reports, download approved report PDFs |
| **Patient** | Self-service Patient Portal only (`/portal/*`): My Dashboard, Book a Test, My Orders (view & cancel), My Test Results (approved only + PDF), My Invoices & Payments (simulated Card/UPI + PDF) |

---

## Project Structure

```text
lab-management/
├── backend/
│   ├── main.py            # FastAPI app, CORS, router registration, startup seeding
│   ├── database.py        # SQLite engine, session, Base, prefixed ID generator
│   ├── models.py          # SQLAlchemy ORM models (incl. User_Master.patient_id FK)
│   ├── schemas.py         # Pydantic schemas & validation rules (incl. RegisterRequest & Portal)
│   ├── auth.py            # bcrypt hashing, JWT tokens (with patient_id), RBAC dependencies
│   ├── seed.py            # Initial users, 18 tests, 5 patients, 3 doctors, 5 orders & invoices
│   ├── routers/           # auth, patients, tests, orders, samples, results, billing, dashboard, doctors, portal, users, audit
│   └── utils/             # pdf.py, order_flow.py, audit.py
├── frontend/
│   ├── .streamlit/config.toml
│   ├── app.py             # Sign In + Patient Self-Registration tabs & role-based navigation
│   ├── api_client.py      # Centralized requests HTTP client (BACKEND_URL)
│   ├── ui_helpers.py      # Auth guard, teal theme CSS, flash notifications, table styles
│   └── pages/             # 1_Patients .. 8_Doctors + 9_My_Results .. 13_My_Orders + 14_User_Management, 15_Audit_Log
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Setup & Installation

**Prerequisites**: Python 3.10 or higher.

1. Navigate to the project root:
   ```bash
   cd lab-management
   ```
2. (Optional) Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

> **Database Migration Note**: SQLite `create_all()` does not add new columns to an existing database file. After schema updates (such as the `User_Master.patient_id` column or the `Order_Master` booking fields `collection_type`, `preferred_date`, `preferred_slot`, `booked_by`), **delete `lab_management.db`** before starting the backend so the updated schema is recreated and reseeded cleanly.

---

## Running the Application

Run both servers in separate terminals from the `lab-management/` root directory:

1. **Start the FastAPI Back-end**:
   ```bash
   uvicorn backend.main:app --reload
   ```
   - API Base URL: `http://localhost:8000`
   - Interactive Swagger Docs: `http://localhost:8000/docs`
   - On first startup, SQLite (`lab_management.db`) is automatically created and seeded.

2. **Start the Streamlit Front-end**:
   ```bash
   streamlit run frontend/app.py
   ```
   - Web UI URL: `http://localhost:8501`

---

## Default Login Credentials & Self-Registration

| Role | Username | Password | Permitted Modules |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin` | `admin123` | All staff modules, Billing & Payments, Admin Dashboard |
| **Lab Technician** | `tech` | `tech123` | Patients (view/register), Orders, Samples, Result Entry |
| **Doctor** | `doctor` | `doctor123` | Results View, Approve/Reject, Report PDF |
| **Patient** | `patient1` | `patient123` | `PAT-0001` — My Dashboard, My Test Results (approved), My Invoices (Paid) |
| **Patient** | `patient2` | `patient123` | `PAT-0002` — My Dashboard, My Test Results (approved), My Invoices (Partial) |
| **Patient** | `patient3` | `patient123` | `PAT-0003` — My Dashboard, My Invoices (Unpaid; results pending approval) |

### Patient Self-Registration Flow
- Public endpoint `POST /auth/register` (available in the **Register** tab on the login page) creates a new `Patient_Master` record (`PAT-XXXX`) and a linked `User_Master` account in a single atomic transaction.
- Server-side rules enforce username format (`4–30` alphanumeric/underscore characters, case-insensitive uniqueness), password strength (`8–72` chars with at least one letter and one digit), 10-digit phone number, and always force `role = "Patient"` and `status = "Active"`.
- A newly registered patient is never auto-linked to an existing patient record by phone number.

---

## Patient Portal Endpoints (`/portal`)

All endpoints require a valid JWT with `role == "Patient"` and scope queries strictly to `current_user.patient_id` (returning `404` for records belonging to another patient):

- `GET /portal/me` — Own patient demographic profile.
- `GET /portal/tests` — Browse available diagnostic tests, sample types, prices, and reference ranges.
- `POST /portal/orders` — Self-book diagnostic tests (`Lab Visit` or `Home Collection`, date within 30 days, preferred slot, max 3 active patient bookings, auto-created invoice).
- `GET /portal/orders` — List own orders with test items, collection preferences, status, and invoice status.
- `POST /portal/orders/{order_id}/cancel` — Cancel an unpaid order still in `Ordered` status (and void its invoice); returns `404` for other patients' orders.
- `GET /portal/results` — Doctor-approved test results grouped by order (pending/rejected results are never exposed).
- `GET /portal/orders/{order_id}/report.pdf` — Download approved diagnostic report PDF.
- `GET /portal/invoices` — List own invoices with total, paid, balance due, and status.
- `GET /portal/invoices/{invoice_id}/pdf` — Download own invoice PDF.
- `POST /portal/invoices/{invoice_id}/pay` — Simulated online payment (`Card` or `UPI`) with full/partial validation.
- `GET /portal/dashboard` — Patient-scoped KPIs, flag distribution, and 5 most recent non-cancelled orders.

---

## Admin User Management Endpoints (`/users`)

All endpoints require a valid JWT with `role == "Admin"` (`403` for all other roles) and never return password hashes:

- `GET /users` — List all user accounts (`user_id`, `name`, `username`, `role`, `status`, `patient_id`).
- `POST /users` — Create a staff account (`Admin`, `Lab Technician`, or `Doctor`) reusing registration username/password strength rules (`400` if `"Patient"` is requested, `409` on case-insensitive duplicate username).
- `PATCH /users/{user_id}/status` — Set user status to `"Active"` or `"Inactive"` (blocks self-deactivation and deactivating the last remaining active Admin with `400`).
- `POST /users/{user_id}/reset-password` — Reset any user's password with strength validation (`404` if user does not exist).

---

## Admin Audit Log Endpoints (`/audit`)

Append-only audit trail (`Audit_Log` table) restricted to `Admin` (`403` for all other roles, with no edit/delete endpoints):

- `GET /audit` — List audit entries newest first with optional filters (`start_date`, `end_date`, `username`, `action`, `entity_type`, `success`) and pagination (`limit` 1–1000 default 200, `offset`). Returns `{total, items}`.
- `GET /audit/export` — Export filtered audit entries as a downloadable CSV (`audit_log.csv`).

---

## SRS Functional Requirement Mapping

| SRS ID | Module / Feature | Implemented File(s) | Key Validations & Error Cases Handled |
| :--- | :--- | :--- | :--- |
| **FR-0** | Role-Based Authentication & User Management | `backend/routers/auth.py`, `backend/routers/users.py`, `backend/auth.py`, `frontend/app.py`, `frontend/pages/14_User_Management.py` | bcrypt verification, JWT issuance (with `patient_id`), 401/403 enforcement, staff user creation, active/inactive toggle, last-Admin/self protection, password reset |
| **FR-12** | Append-Only Audit Logging | `backend/models.py`, `backend/utils/audit.py`, `backend/routers/audit.py`, `frontend/pages/15_Audit_Log.py` | Transactional event logging (`LOGIN_SUCCESS`/`LOGIN_FAILED`, `ACCESS_DENIED`, patient/order/sample/result/billing/catalog/doctor/user events), date/action/entity/outcome filters, pagination, CSV export, never stores secrets |
| **FR-1** | Patient Management | `backend/routers/patients.py`, `frontend/pages/1_Patients.py` | Auto `PAT-XXXX` ID, search by ID/name/phone, walk-in registration (Admin/Tech), 10-digit phone validation |
| **FR-2** | Test Catalog Management | `backend/routers/tests.py`, `frontend/pages/2_Test_Catalog.py` | Admin-only writes, auto `TST-XXXX`, duplicate test name (409), `ref_min < ref_max`, safe delete check |
| **FR-3** | Test Order Management | `backend/routers/orders.py`, `frontend/pages/3_Orders.py` | Auto `ORD-XXXX`, optional referring doctor, multi-select tests, auto total cost & auto-created invoice |
| **FR-4** | Sample Management | `backend/routers/samples.py`, `frontend/pages/4_Samples.py` | Auto `SMP-XXXX`, updates order status to `Sample Collected`, missing details, non-existent order (404) |
| **FR-5** | Result Entry & Report PDF | `backend/routers/results.py`, `backend/utils/pdf.py`, `frontend/pages/5_Results.py` | Auto `Low`/`Normal`/`High` flagging, color-coded table, Doctor approve/reject, empty value check, blocks PDF if unapproved |
| **FR-6** | Billing & Payments | `backend/routers/billing.py`, `backend/utils/pdf.py`, `frontend/pages/6_Billing.py` | Admin-only management, auto `INV-XXXX`, duplicate invoice check (409), amount validation (`<= 0` or `> due`), PDF |
| **FR-7** | Analytics Dashboard | `backend/routers/dashboard.py`, `frontend/pages/7_Dashboard.py` | Admin-only KPI cards, Plotly charts (status, revenue by date, top tests), date range validation |
| **FR-8** | Referring Doctor Management | `backend/routers/doctors.py`, `frontend/pages/8_Doctors.py` | Admin-only writes, auto `DOC-XXXX`, duplicate doctor name (409), missing name, link to orders |
| **FR-9** | Patient Self-Registration | `backend/routers/auth.py`, `backend/schemas.py`, `frontend/app.py` | Atomic `Patient_Master` + `User_Master` creation, forced `"Patient"` role, 409 duplicate username, password & phone rules |
| **FR-10** | Patient Self-Service Portal | `backend/routers/portal.py`, `frontend/pages/9_My_Results.py`, `10_My_Invoices.py`, `11_My_Dashboard.py` | Strict `patient_id` object-level authorization (404 on cross-patient access), approved-only results, simulated Card/UPI payments, PDFs |
| **FR-11** | Patient Self-Service Test Booking | `backend/routers/portal.py`, `backend/routers/orders.py`, `frontend/pages/12_Book_Test.py`, `13_My_Orders.py` | Server-side catalog pricing, 30-day date window, max 3 active bookings, duplicate test rejection, unpaid pre-collection cancellation, cancelled exclusion from dashboards |

*Out of Scope for Prototype*: Inventory / Reagent Management and Automated SMS / Email Notifications.
