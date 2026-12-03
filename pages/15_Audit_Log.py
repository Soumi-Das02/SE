from datetime import date, timedelta
import math
import pandas as pd
import streamlit as st

from api_client import APIError, export_audit_csv, get_audit_logs, page_session
from ui_helpers import render_page_header, require_auth

token, current_user = require_auth(["Admin"])

render_page_header("Audit Log")


def _style_result(val: str) -> str:
    if val == "Success":
        return "background-color: #DCFCE7; color: #15803D; font-weight: 700;"
    if val == "Failed":
        return "background-color: #FEE2E2; color: #B91C1C; font-weight: 700;"
    return ""


ACTION_OPTIONS = [
    "All",
    "LOGIN_SUCCESS",
    "LOGIN_FAILED",
    "LOGOUT",
    "ACCESS_DENIED",
    "PATIENT_REGISTERED",
    "PATIENT_CREATED",
    "PATIENT_UPDATED",
    "ORDER_CREATED",
    "ORDER_STATUS_CHANGED",
    "ORDER_CANCELLED",
    "SAMPLE_COLLECTED",
    "RESULT_ENTERED",
    "RESULT_APPROVED",
    "RESULT_REJECTED",
    "INVOICE_CREATED",
    "PAYMENT_MADE",
    "TEST_CREATED",
    "TEST_UPDATED",
    "TEST_DELETED",
    "DOCTOR_CREATED",
    "DOCTOR_UPDATED",
    "DOCTOR_DELETED",
    "USER_CREATED",
    "USER_STATUS_CHANGED",
    "USER_PASSWORD_RESET",
]

ENTITY_OPTIONS = [
    "All",
    "User",
    "Patient",
    "Order",
    "Sample",
    "Result",
    "Invoice",
    "Test",
    "Doctor",
    "Endpoint",
]

today = date.today()
f1, f2, f3, f4, f5, f6 = st.columns([1.1, 1.1, 1.2, 1.3, 1.1, 1.0])
with f1:
    start_dt = st.date_input("Start Date", value=today - timedelta(days=29))
with f2:
    end_dt = st.date_input("End Date", value=today)
with f3:
    username_q = st.text_input("Username", placeholder="Filter username...")
with f4:
    action_filter = st.selectbox("Action", ACTION_OPTIONS)
with f5:
    entity_filter = st.selectbox("Entity Type", ENTITY_OPTIONS)
with f6:
    outcome_filter = st.selectbox("Result", ["All", "Success", "Failed"])

if start_dt > end_dt:
    st.error("Invalid date range: Start Date cannot be later than End Date.")
    st.stop()

success_param = None
if outcome_filter == "Success":
    success_param = True
elif outcome_filter == "Failed":
    success_param = False

p1, p2, p3 = st.columns([1, 1, 2])
with p1:
    page_size = st.selectbox("Rows per page", [25, 50, 100, 200], index=1)
with p2:
    page_num = st.number_input("Page", min_value=1, value=1, step=1)

offset = (int(page_num) - 1) * int(page_size)

with page_session():
    try:
        data = get_audit_logs(
            token,
            start_date=start_dt,
            end_date=end_dt,
            username=username_q,
            action=action_filter,
            entity_type=entity_filter,
            success=success_param,
            limit=int(page_size),
            offset=offset,
        )
    except APIError as err:
        st.error(err.message)
        st.stop()

    total = data.get("total", 0)
    items = data.get("items", [])

    with p3:
        st.write("")
        st.write("")
        if total > 0:
            try:
                csv_bytes = export_audit_csv(
                    token,
                    start_date=start_dt,
                    end_date=end_dt,
                    username=username_q,
                    action=action_filter,
                    entity_type=entity_filter,
                    success=success_param,
                )
                st.download_button(
                    label="Download CSV",
                    data=csv_bytes,
                    file_name="audit_log.csv",
                    mime="text/csv",
                    type="primary",
                    width="stretch",
                )
            except APIError as err:
                st.error(err.message)

if total == 0:
    st.info("No audit entries match the selected filters.")
    st.stop()

total_pages = max(1, math.ceil(total / int(page_size)))
start_row = offset + 1 if items else 0
end_row = offset + len(items)
st.caption(f"Matching entries: **{total}** | Page **{int(page_num)}** of **{total_pages}** (showing {start_row} to {end_row})")

if not items:
    st.info("No audit entries on this page. Reduce the page number to view results.")
    st.stop()

rows = []
for entry in items:
    rows.append(
        {
            "Time": entry["timestamp"][:19].replace("T", " "),
            "User": entry["username"],
            "Role": entry.get("role") or "—",
            "Action": entry["action"],
            "Entity": entry.get("entity_type") or "—",
            "Entity ID": entry.get("entity_id") or "—",
            "Details": entry.get("details") or "—",
            "Result": "Success" if entry["success"] else "Failed",
        }
    )

df = pd.DataFrame(rows)
st.dataframe(
    df.style.map(_style_result, subset=["Result"]),
    width="stretch",
    hide_index=True,
)
