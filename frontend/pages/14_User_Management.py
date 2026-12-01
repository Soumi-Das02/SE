import pandas as pd
import streamlit as st

from api_client import (
    APIError,
    create_user,
    get_users,
    reset_user_password,
    update_user_status,
)
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, current_user = require_auth(["Admin"])

render_page_header("User Management")
show_flash("user_mgmt")


def _style_user_status(val: str) -> str:
    if val == "Active":
        return "background-color: #DCFCE7; color: #15803D; font-weight: 700;"
    if val == "Inactive":
        return "background-color: #FEE2E2; color: #B91C1C; font-weight: 700;"
    return ""


try:
    users = get_users(token)
except APIError as err:
    st.error(err.message)
    st.stop()

if users:
    df = pd.DataFrame(users)[["user_id", "name", "username", "role", "status", "patient_id"]]
    df["patient_id"] = df["patient_id"].fillna("—")
    df.columns = ["User ID", "Name", "Username", "Role", "Status", "Linked Patient ID"]
    st.dataframe(
        df.style.map(_style_user_status, subset=["Status"]),
        width="stretch",
        hide_index=True,
    )
else:
    st.info("No users found.")

st.divider()
tab_create, tab_status, tab_reset = st.tabs(
    ["Create Staff Account", "Activate / Deactivate User", "Reset Password"]
)

with tab_create:
    st.caption("Staff accounts can be created for Admin, Lab Technician, or Doctor roles. Patients register via the public Register tab.")
    with st.form("create_staff_user_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Full Name *", placeholder="e.g. Dr. Meenakshi Nair")
            username = st.text_input("Username *", placeholder="4-30 chars (letters, digits, _)")
            role = st.selectbox("Staff Role *", ["Lab Technician", "Doctor", "Admin"])
        with c2:
            password = st.text_input("Password *", type="password", placeholder="Min 8 chars, include letter & digit")
            confirm_pw = st.text_input("Confirm Password *", type="password", placeholder="Re-enter password")
        submitted = st.form_submit_button("Create Staff Account", type="primary")

    if submitted:
        if not name.strip() or not username.strip() or not password or not confirm_pw:
            st.error("All fields are required.")
        elif password != confirm_pw:
            st.error("Password and confirm password do not match.")
        else:
            try:
                created = create_user(
                    token,
                    {
                        "name": name.strip(),
                        "username": username.strip(),
                        "password": password,
                        "role": role,
                    },
                )
                set_flash(
                    "user_mgmt",
                    f"Created {created['role']} account '@{created['username']}' (User ID {created['user_id']}).",
                )
                st.rerun()
            except APIError as err:
                st.error(err.message)

with tab_status:
    if not users:
        st.info("No users available.")
    else:
        user_map = {
            f"#{u['user_id']} — {u['name']} (@{u['username']}) [{u['role']} • {u['status']}]": u
            for u in users
        }
        sel_lbl = st.selectbox("Select User", list(user_map.keys()), key="status_user_sel")
        target = user_map[sel_lbl]
        desired_status = "Inactive" if target["status"] == "Active" else "Active"
        action_verb = "Deactivate" if desired_status == "Inactive" else "Activate"

        pending_status = st.session_state.get("confirm_user_status")
        if not pending_status or pending_status.get("user_id") != target["user_id"]:
            if st.button(f"{action_verb} Account", type="secondary"):
                st.session_state["confirm_user_status"] = {
                    "user_id": target["user_id"],
                    "status": desired_status,
                }
                st.rerun()
        else:
            st.warning(
                f"Confirm setting **@{target['username']}** ({target['role']}) to **{pending_status['status']}**?"
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button(f"Confirm {action_verb}", type="primary", width="stretch"):
                    try:
                        updated = update_user_status(token, target["user_id"], pending_status["status"])
                        st.session_state.pop("confirm_user_status", None)
                        set_flash(
                            "user_mgmt",
                            f"Updated @{updated['username']} status to '{updated['status']}'.",
                        )
                        st.rerun()
                    except APIError as err:
                        st.session_state.pop("confirm_user_status", None)
                        st.error(err.message)
            with c2:
                if st.button("Cancel", width="stretch", key="cancel_status_btn"):
                    st.session_state.pop("confirm_user_status", None)
                    st.rerun()

with tab_reset:
    if not users:
        st.info("No users available.")
    else:
        reset_map = {
            f"#{u['user_id']} — {u['name']} (@{u['username']}) [{u['role']}]": u
            for u in users
        }
        sel_reset_lbl = st.selectbox("Select User for Password Reset", list(reset_map.keys()), key="reset_user_sel")
        reset_target = reset_map[sel_reset_lbl]

        pending_reset = st.session_state.get("confirm_pw_reset")
        if not pending_reset or pending_reset.get("user_id") != reset_target["user_id"]:
            with st.form("reset_pw_request_form"):
                new_pw = st.text_input("New Password *", type="password", placeholder="Min 8 chars, include letter & digit")
                confirm_new_pw = st.text_input("Confirm New Password *", type="password")
                req_btn = st.form_submit_button("Continue to Confirmation", type="primary")

            if req_btn:
                if not new_pw or not confirm_new_pw:
                    st.error("Both password fields are required.")
                elif new_pw != confirm_new_pw:
                    st.error("New password and confirmation do not match.")
                else:
                    st.session_state["confirm_pw_reset"] = {
                        "user_id": reset_target["user_id"],
                        "new_password": new_pw,
                    }
                    st.rerun()
        else:
            st.warning(
                f"Are you sure you want to reset the password for **@{reset_target['username']}** ({reset_target['role']})?"
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Yes, Reset Password", type="primary", width="stretch"):
                    try:
                        updated = reset_user_password(
                            token, reset_target["user_id"], pending_reset["new_password"]
                        )
                        st.session_state.pop("confirm_pw_reset", None)
                        set_flash(
                            "user_mgmt",
                            f"Password has been reset for @{updated['username']}.",
                        )
                        st.rerun()
                    except APIError as err:
                        st.session_state.pop("confirm_pw_reset", None)
                        st.error(err.message)
            with c2:
                if st.button("Cancel", width="stretch", key="cancel_reset_btn"):
                    st.session_state.pop("confirm_pw_reset", None)
                    st.rerun()
