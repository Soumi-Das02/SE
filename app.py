import streamlit as st

from api_client import APIError, login, logout, register
from core.database import ensure_db_ready
from ui_helpers import inject_custom_css, inject_logged_out_sidebar_css

user = st.session_state.get("user")

st.set_page_config(
    page_title="MedLab Diagnostics | Lab Management System",
    layout="wide",
    initial_sidebar_state="expanded" if user else "collapsed",
)

ensure_db_ready()
inject_custom_css()

ROLE_PAGES = {
    "Admin": [
        st.Page("pages/7_Dashboard.py", title="Dashboard"),
        st.Page("pages/1_Patients.py", title="Patients"),
        st.Page("pages/2_Test_Catalog.py", title="Test Catalog"),
        st.Page("pages/3_Orders.py", title="Test Orders"),
        st.Page("pages/4_Samples.py", title="Samples"),
        st.Page("pages/5_Results.py", title="Results & Reports"),
        st.Page("pages/6_Billing.py", title="Billing & Payments"),
        st.Page("pages/8_Doctors.py", title="Referring Doctors"),
        st.Page("pages/14_User_Management.py", title="User Management"),
        st.Page("pages/15_Audit_Log.py", title="Audit Log"),
    ],
    "Lab Technician": [
        st.Page("pages/1_Patients.py", title="Patients"),
        st.Page("pages/3_Orders.py", title="Test Orders"),
        st.Page("pages/4_Samples.py", title="Samples"),
        st.Page("pages/5_Results.py", title="Result Entry"),
    ],
    "Doctor": [
        st.Page("pages/5_Results.py", title="Results & Approvals"),
    ],
    "Patient": [
        st.Page("pages/11_My_Dashboard.py", title="My Dashboard"),
        st.Page("pages/12_Book_Test.py", title="Book a Test"),
        st.Page("pages/13_My_Orders.py", title="My Orders"),
        st.Page("pages/9_My_Results.py", title="My Test Results"),
        st.Page("pages/10_My_Invoices.py", title="My Invoices & Payments"),
    ],
}


def _clear_booking_session_state() -> None:
    """Clear patient booking state when logging in or navigating away from Book a Test."""
    st.session_state.pop("booking_confirmation", None)
    st.session_state.pop("booking_in_progress", None)
    st.session_state.pop("booking_error", None)


def render_login_page() -> None:
    st.markdown(
        """
        <div class="medlab-header medlab-login-header">
            <h1>MedLab Diagnostics</h1>
            <p class="medlab-login-subtitle">Medical Laboratory Management System</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_left, col_center, col_right = st.columns([0.8, 1.8, 0.8])
    with col_center:
        tab_signin, tab_register = st.tabs(["Sign In", "Register"])

        with tab_signin:
            st.subheader("Sign In")
            with st.form("login_form"):
                username = st.text_input("Username", placeholder="Enter your username")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Login", type="primary", width="stretch")

            if submitted:
                if not username.strip() or not password.strip():
                    st.error("Please enter both username and password.")
                else:
                    try:
                        data = login(username.strip(), password)
                        _clear_booking_session_state()
                        st.session_state["user"] = data["user"]
                        st.success(f"Welcome, {data['user']['name']}!")
                        st.rerun()
                    except APIError as err:
                        st.error(err.message)

            st.caption(
                "Demo credentials — Admin: admin / admin123 | Lab Tech: tech / tech123 | "
                "Doctor: doctor / doctor123 | Patients: soumidas / soumi0209, aniketsingh / singh1204"
            )
            with st.expander("Default Demo Accounts (Seeded)", expanded=True):
                st.markdown(
                    """
                    | Role | Username | Password | Access Scope |
                    | :--- | :--- | :--- | :--- |
                    | **Admin** | `admin` | `admin123` | All modules (including Billing & Admin Dashboard) |
                    | **Lab Technician** | `tech` | `tech123` | Patients (view/register), Orders, Samples, Result Entry |
                    | **Doctor** | `doctor` | `doctor123` | Results view, Approve/Reject, Report PDF |
                    | **Patient** | `soumidas` / `aniketsingh` | `soumi0209` / `singh1204` | Patient Portal (`PAT-0001`, `PAT-0002`) |

                    *New patients can create their own Patient Portal account using the **Register** tab.*
                    """
                )

        with tab_register:
            st.subheader("Patient Self-Registration")
            st.caption("Create a Patient Portal account to view approved test reports, download invoices, and pay online.")
            with st.form("register_form"):
                c1, c2 = st.columns(2)
                with c1:
                    reg_name = st.text_input("Full Name *", placeholder="e.g. Ananya Roy")
                    reg_username = st.text_input(
                        "Username *",
                        placeholder="4-30 chars (letters, digits, _)",
                    )
                    reg_password = st.text_input(
                        "Password *",
                        type="password",
                        placeholder="Min 8 chars, include letter & digit",
                    )
                    reg_confirm = st.text_input(
                        "Confirm Password *",
                        type="password",
                        placeholder="Re-enter password",
                    )
                with c2:
                    reg_age = st.number_input("Age *", min_value=0, max_value=120, value=28, step=1)
                    reg_gender = st.selectbox("Gender *", ["Male", "Female", "Other"])
                    reg_phone = st.text_input("Phone Number (10 digits) *", placeholder="e.g. 9876543210")
                    reg_address = st.text_area("Address *", placeholder="Street, City, State")
                reg_submitted = st.form_submit_button("Create Patient Account", type="primary", width="stretch")

            if reg_submitted:
                if (
                    not reg_name.strip()
                    or not reg_username.strip()
                    or not reg_password
                    or not reg_confirm
                    or not reg_phone.strip()
                    or not reg_address.strip()
                ):
                    st.error("All fields are required for registration.")
                elif reg_password != reg_confirm:
                    st.error("Password and confirm password do not match.")
                else:
                    try:
                        data = register(
                            {
                                "name": reg_name.strip(),
                                "username": reg_username.strip(),
                                "password": reg_password,
                                "confirm_password": reg_confirm,
                                "age": int(reg_age),
                                "gender": reg_gender,
                                "phone": reg_phone.strip(),
                                "address": reg_address.strip(),
                            }
                        )
                        _clear_booking_session_state()
                        st.session_state["user"] = data["user"]
                        st.success(f"Account created! Welcome, {data['user']['name']}.")
                        st.rerun()
                    except APIError as err:
                        st.error(err.message)


if not user or not user.get("user_id"):
    inject_logged_out_sidebar_css()
    pg = st.navigation([st.Page(render_login_page, title="Sign In / Register")])
    pg.run()
else:
    role = user.get("role", "")
    pages = ROLE_PAGES.get(role)
    if not pages:
        st.error(f"Unknown role '{role}'. Please log out and sign in again.")
        if st.button("Logout"):
            logout(user)
            st.session_state.clear()
            st.rerun()
        st.stop()

    with st.sidebar:
        st.markdown("### MedLab Diagnostics")
        st.markdown(
            f"""
            <div class="user-card">
                <strong>{user.get('name')}</strong><br/>
                <small>@{user.get('username')}</small><br/>
                <span class="role-pill">{role}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Logout", width="stretch"):
            logout(user)
            st.session_state.clear()
            st.rerun()
        st.divider()

    pg = st.navigation(pages)
    if pg.title != "Book a Test":
        _clear_booking_session_state()
    pg.run()
