# Medical Laboratory Management System

A single-process **Streamlit + Neon PostgreSQL** web application built for a college Software Engineering project using **SQLAlchemy 2.x ORM**, **psycopg2**, **Pydantic v2**, **bcrypt RBAC**, **ReportLab PDF generation**, **Plotly**, and **Pandas**, ready for deployment on **Streamlit Community Cloud**.

---

## Architecture Overview

- **Single-Process Architecture**: Runs completely inside Streamlit (`app.py`) with direct Python service calls (`core/services/`) backed by **Neon serverless PostgreSQL** (`DATABASE_URL`, with optional unpooled `DATABASE_URL_DIRECT` for DDL/migrations).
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
│   ├── config.toml            # Teal medical theme configuration
│   └── secrets.toml.example   # Placeholder secrets template (copy to secrets.toml locally)
├── app.py                     # Streamlit entrypoint (Sign In, Self-Registration, role navigation)
├── api_client.py              # Service facade keeping clean session management & APIError mapping
├── ui_helpers.py              # Auth guards, DB init trigger, theme CSS, flash notifications
├── core/
│   ├── database.py            # Cached Postgres engine, SessionLocal, Base, concurrent prefixed ID generator
│   ├── models.py              # SQLAlchemy ORM models
│   ├── validators.py          # Pydantic v2 input schemas & validation rules
│   ├── auth.py                # bcrypt hashing, session validation, role checks, ServiceError
│   ├── seed.py                # Initial users, 18 tests, 2 patients, 1 doctor, 5 orders & invoices
│   ├── pdf.py                 # ReportLab lab report and invoice PDF generators
│   ├── audit.py               # Append-only audit logger
│   ├── order_flow.py          # Enforced order status transition table
│   └── services/              # auth, patients, tests, doctors, orders, samples, results, billing, dashboard, portal, users, audit
├── pages/                     # 1_Patients .. 15_Audit_Log (multipage UI)
├── scripts/
│   └── migrate_sqlite_to_postgres.py  # One-time migration utility from an old SQLite DB to Neon Postgres
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Neon PostgreSQL Setup & Running Locally

**Prerequisites**: Python 3.10 or higher and a free **Neon** PostgreSQL project ([neon.tech](https://neon.tech)).

1. Navigate to the project root:
   ```bash
   cd lab-management
   ```
2. Create and activate a virtual environment, then install dependencies:
   ```bash
   python -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Configure your Neon connection string using **either**:
   - Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and paste your Neon `DATABASE_URL` (and optional `DATABASE_URL_DIRECT`). Never commit `.streamlit/secrets.toml`.
   - **Or** set `DATABASE_URL` as an environment variable before launching Streamlit.
4. Launch the Streamlit application:
   ```powershell
   .\venv\Scripts\python.exe -m streamlit run app.py
   ```
   - Open `http://localhost:8501` in your browser.
   - On first startup against an empty database, SQLAlchemy creates all tables (`create_all`) and seeds the demo records once automatically.

---

## Deploying to Streamlit Community Cloud

1. Push the repository to GitHub (confirm `venv/`, `.venv/`, `__pycache__/`, `*.db`, and `.streamlit/secrets.toml` are ignored and untracked).
2. Sign in at [share.streamlit.io](https://share.streamlit.io) and click **New app**.
3. Select your repository and branch, and set **Main file path** to `app.py`.
4. Open **Settings -> Secrets** and add your Neon connection string (`DATABASE_URL = "postgresql://..."`, plus optional `DATABASE_URL_DIRECT`).
5. Click **Deploy** (dependencies install from root `requirements.txt`, and `.streamlit/config.toml` applies the teal theme).

---

## Default Demo Credentials & Self-Registration

> **Security Note**: Before making a deployed instance public, sign in as **Admin** (`User Management`) and change the seeded default passwords (`admin123`, `tech123`, `doctor123`, `soumi0209`, `singh1204`) or deactivate demo accounts.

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
| **FR-1** | Patient Management | `core/services/patients.py`, `pages/1_Patients.py` | Concurrent-safe auto `PAT-XXXX` ID, search by ID/name/phone, walk-in registration (Admin/Tech), 10-digit phone validation |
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
