# Medical Laboratory Management System

A single-process **Streamlit + SQLite** web application built for a college Software Engineering project using **SQLAlchemy ORM**, **Pydantic v2**, **bcrypt RBAC**, **ReportLab PDF generation**, **Plotly**, and **Pandas**, ready for deployment on **Streamlit Community Cloud**.

---

## Architecture Overview

- **Single-Process Architecture**: Runs completely inside Streamlit (`app.py`) with direct Python service calls (`core/services/`) backed by a local SQLite database (`lab_management.db`, overridable via `LAB_DB_PATH`). No separate API server, HTTP layer, or JWT tokens are needed.
- **Session & Role-Based Access Control (RBAC)**: Passwords are verified against `bcrypt` hashes, the signed-in user record (`user_id`, `username`, `name`, `role`, `patient_id`) is stored in `st.session_state`, and every service function enforces server-side role checks and object-level patient isolation (`patient_id`).

| Role | Access Scope |
| :--- | :--- |
| **Admin** | Full access to all staff modules, Billing & Payments, Executive Analytics Dashboard, Test Catalog, Referring Doctors, User Management, and Audit Log |
| **Lab Technician** | View/search/register patients, create/track orders (with auto-created invoices), collect samples, enter results, download approved report PDFs |
| **Doctor** | View entered results, approve/reject diagnostic reports, download approved report PDFs |
| **Patient** | Self-service Patient Portal only: My Dashboard, Book a Test, My Orders (view & cancel), My Test Results (approved only + PDF), My Invoices & Payments (simulated Card/UPI + PDF) |

---

## Project Structure

```text
lab-management/
├── .streamlit/
│   └── config.toml         # Teal medical theme configuration
├── app.py                  # Streamlit entrypoint (Sign In, Self-Registration, role navigation)
├── api_client.py           # Service facade keeping clean session management & APIError mapping
├── ui_helpers.py           # Auth guards, DB init trigger, theme CSS, flash notifications
├── core/
│   ├── database.py         # Cached SQLite engine, SessionLocal, Base, max-suffix prefixed ID generator
│   ├── models.py           # SQLAlchemy ORM models
│   ├── validators.py       # Pydantic v2 input schemas & validation rules
│   ├── auth.py             # bcrypt hashing, session validation, role checks, ServiceError
│   ├── seed.py             # Initial users, 18 tests, 2 patients, 1 doctor, 5 orders & invoices
│   ├── pdf.py              # ReportLab lab report and invoice PDF generators
│   ├── audit.py            # Append-only audit logger
│   ├── order_flow.py       # Enforced order status transition table
│   └── services/           # auth, patients, tests, doctors, orders, samples, results, billing, dashboard, portal, users, audit
├── pages/                  # 1_Patients .. 15_Audit_Log (multipage UI)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Running Locally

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
4. Launch the Streamlit application:
   ```bash
   streamlit run app.py
   ```
   - Open `http://localhost:8501` in your browser.
   - On first startup, `lab_management.db` is created and seeded automatically (if schema changes occur later, delete `lab_management.db` so it is recreated and reseeded cleanly).

---

## Deploying to Streamlit Community Cloud

1. Push the repository to GitHub (ensure `venv/`, `__pycache__/`, `*.db`, and `.streamlit/secrets.toml` are not committed).
2. Sign in at [share.streamlit.io](https://share.streamlit.io) and click **New app**.
3. Select your repository, branch, and set **Main file path** to `app.py`.
4. Click **Deploy** (dependencies are installed automatically from root `requirements.txt`, and `.streamlit/config.toml` applies the teal theme).

> **Ephemeral SQLite Notice**: On Streamlit Community Cloud, container storage is ephemeral. The SQLite file (`lab_management.db`) is automatically recreated and re-seeded with the initial demo data whenever the app restarts or wakes up from sleep.

---

## Default Demo Credentials & Self-Registration

| Role | Name | Username | Password | Scope |
| :--- | :--- | :--- | :--- | :--- |
| **Admin** | System Administrator | `admin` | `admin123` | All staff, Billing, Analytics, User Management, Audit Log |
| **Lab Technician** | Rohan Kulkarni | `tech` | `tech123` | Patients (view/register), Orders, Samples, Result Entry |
| **Doctor** | Dr. Radhika Tiwari | `doctor` | `doctor123` | Result Review, Approve/Reject, Report PDF |
| **Patient** | Soumi Das | `soumidas` | `soumi0209` | `PAT-0001` — My Dashboard, Book a Test, My Orders, My Results (`ORD-0001` PDF), My Invoices |
| **Patient** | Aniket Singh | `aniketsingh` | `singh1204` | `PAT-0002` — My Dashboard, Book a Test, My Orders, My Results (`ORD-0002` PDF), My Invoices (Partial) |

### Patient Self-Registration
- Public **Register** tab on the login page calls `core.services.auth.register`, creating a `Patient_Master` record (`PAT-XXXX`) and a linked `User_Master` account atomically.
- Validation enforces username format (`4-30` alphanumeric/underscore characters, case-insensitive uniqueness), password strength (`8-72` characters with at least one letter and one digit), 10-digit phone number, and always assigns `role="Patient"` and `status="Active"`.

---

## SRS Functional Requirement Mapping

| SRS ID | Module / Feature | Implemented File(s) | Key Validations & Error Cases Handled |
| :--- | :--- | :--- | :--- |
| **FR-0** | Role-Based Authentication & User Management | `core/services/auth.py`, `core/services/users.py`, `core/auth.py`, `app.py`, `pages/14_User_Management.py` | bcrypt verification, session state user storage, RBAC checks (401/403), staff account creation, active/inactive toggle, last-Admin/self protection, password reset |
| **FR-1** | Patient Management | `core/services/patients.py`, `pages/1_Patients.py` | Auto `PAT-XXXX` ID, search by ID/name/phone, walk-in registration (Admin/Tech), 10-digit phone validation |
| **FR-2** | Test Catalog Management | `core/services/tests.py`, `pages/2_Test_Catalog.py` | Admin-only writes, auto `TST-XXXX`, duplicate test name (409), `ref_min < ref_max`, safe delete check |
| **FR-3** | Test Order Management | `core/services/orders.py`, `core/order_flow.py`, `pages/3_Orders.py` | Auto `ORD-XXXX`, optional referring doctor, multi-select tests, auto total cost & auto-created invoice, enforced state transitions |
| **FR-4** | Sample Management | `core/services/samples.py`, `pages/4_Samples.py` | Auto `SMP-XXXX`, updates order status to `Sample Collected`, missing details, blocks cancelled/finished orders |
| **FR-5** | Result Entry & Report PDF | `core/services/results.py`, `core/pdf.py`, `pages/5_Results.py` | Auto `Low`/`Normal`/`High` flagging, color-coded table, Doctor approve/reject, empty value check, blocks PDF if unapproved |
| **FR-6** | Billing & Payments | `core/services/billing.py`, `core/pdf.py`, `pages/6_Billing.py` | Admin-only management, auto `INV-XXXX`, duplicate invoice check (409), amount validation (`<= 0` or `> due`), PDF |
| **FR-7** | Analytics Dashboard | `core/services/dashboard.py`, `pages/7_Dashboard.py` | Admin-only KPI cards, Plotly charts (status, revenue by date, top tests), date range validation |
| **FR-8** | Referring Doctor Management | `core/services/doctors.py`, `pages/8_Doctors.py` | Admin-only writes, auto `DOC-XXXX`, duplicate doctor name (409), link to orders |
| **FR-9** | Patient Self-Registration | `core/services/auth.py`, `core/validators.py`, `app.py` | Atomic `Patient_Master` + `User_Master` creation, forced `"Patient"` role, 409 duplicate username, password & phone rules |
| **FR-10** | Patient Self-Service Portal | `core/services/portal.py`, `pages/9_My_Results.py`, `pages/10_My_Invoices.py`, `pages/11_My_Dashboard.py` | Strict `patient_id` isolation (404 on cross-patient access), approved-only results, simulated Card/UPI payments, PDFs |
| **FR-11** | Patient Self-Service Test Booking | `core/services/portal.py`, `pages/12_Book_Test.py`, `pages/13_My_Orders.py` | Server-side catalog pricing, 30-day date window, max 3 active bookings, 10-min identical booking dedup (409), confirmation UX & submission lock, unpaid pre-collection cancellation |
| **FR-12** | Append-Only Audit Logging | `core/audit.py`, `core/services/audit.py`, `pages/15_Audit_Log.py` | Transactional event logging (`LOGIN_SUCCESS`/`LOGIN_FAILED`/`LOGOUT`, `ACCESS_DENIED`, clinical/billing/catalog/doctor/user events), date/action/entity/outcome filters, pagination, CSV export, never stores secrets |

*Out of Scope for Prototype*: Inventory / Reagent Management and Automated SMS / Email Notifications.
