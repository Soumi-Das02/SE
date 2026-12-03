import pandas as pd
import streamlit as st

from api_client import (
    APIError,
    download_report_pdf,
    enter_results,
    get_orders,
    get_results,
    page_session,
    review_order_results,
)
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, user = require_auth(["Admin", "Lab Technician", "Doctor"])
role = user["role"]
can_enter = role in ("Admin", "Lab Technician")
can_review = role in ("Admin", "Doctor")

render_page_header("Results Entry, Approval & Report Generation")
show_flash("results")


def _style_flag(val: str) -> str:
    if val == "High":
        return "background-color: #FEE2E2; color: #B91C1C; font-weight: 700;"
    if val == "Low":
        return "background-color: #FEF3C7; color: #B45309; font-weight: 700;"
    if val == "Normal":
        return "background-color: #DCFCE7; color: #15803D; font-weight: 700;"
    return ""


def _style_approval(val: str) -> str:
    if val == "Approved":
        return "background-color: #DCFCE7; color: #15803D; font-weight: 700;"
    if val == "Rejected":
        return "background-color: #FEE2E2; color: #B91C1C; font-weight: 700;"
    if val == "Pending":
        return "background-color: #E0F2FE; color: #0369A1; font-weight: 700;"
    return ""


with page_session():
    try:
        orders = get_orders(token)
        results = get_results(token)
    except APIError as err:
        st.error(err.message)
        orders, results = [], []

# ---- 1. Result Entry (Lab Technician & Admin) ----
if can_enter:
    st.subheader("Enter / Update Test Results")
    if not orders:
        st.info("No orders available.")
    else:
        entry_candidates = [o for o in orders if o["status"] not in ("Approved", "Completed", "Cancelled")]
        if not entry_candidates:
            st.info("All current orders are already approved or completed.")
        else:
            order_map = {
                f"{o['order_id']} — {o['patient_name']} [{o['status']}]": o
                for o in entry_candidates
            }
            sel_order_label = st.selectbox("Select Order for Result Entry", list(order_map.keys()))
            sel_order = order_map[sel_order_label]

            existing_by_test = {
                r["test_id"]: r for r in results if r["order_id"] == sel_order["order_id"]
            }

            rows = []
            for item in sel_order.get("items", []):
                prev = existing_by_test.get(item["test_id"])
                rows.append(
                    {
                        "Test ID": item["test_id"],
                        "Test Name": item["test_name"],
                        "Reference Range": f"{item['ref_min']:g} – {item['ref_max']:g}",
                        "Unit": item["unit"],
                        "Result Value": float(prev["result_value"]) if prev else None,
                    }
                )

            entry_df = pd.DataFrame(rows)
            with st.form(f"result_entry_form_{sel_order['order_id']}"):
                edited_df = st.data_editor(
                    entry_df,
                    width="stretch",
                    hide_index=True,
                    disabled=["Test ID", "Test Name", "Reference Range", "Unit"],
                    column_config={
                        "Result Value": st.column_config.NumberColumn(
                            "Result Value *",
                            help="Enter numeric test measurement",
                            format="%.2f",
                        )
                    },
                    key=f"editor_{sel_order['order_id']}",
                )
                submit_results = st.form_submit_button("Save Test Results", type="primary")

            if submit_results:
                entries = []
                has_empty = False
                for _, row in edited_df.iterrows():
                    val = row["Result Value"]
                    if val is None or pd.isna(val):
                        has_empty = True
                        break
                    entries.append({"test_id": row["Test ID"], "result_value": float(val)})

                if has_empty:
                    st.error("Empty values are not allowed. Please enter a numeric result value for every test.")
                else:
                    try:
                        enter_results(
                            token,
                            {"order_id": sel_order["order_id"], "entries": entries},
                        )
                        st.session_state.pop("ready_report_pdf", None)
                        set_flash("results", f"Results saved and auto-flagged for Order {sel_order['order_id']}.")
                        st.rerun()
                    except APIError as err:
                        st.error(err.message)

    st.divider()

# ---- 2. Results Viewer (All 3 Roles) ----
st.subheader("Entered Test Results")

f1, f2 = st.columns(2)
with f1:
    order_filter_opts = ["All"] + [o["order_id"] for o in orders]
    filter_order = st.selectbox("Filter by Order ID", order_filter_opts)
with f2:
    filter_status = st.selectbox("Filter by Approval Status", ["All", "Pending", "Approved", "Rejected"])

filtered_results = [
    r
    for r in results
    if (filter_order == "All" or r["order_id"] == filter_order)
    and (filter_status == "All" or r["approval_status"] == filter_status)
]

if filtered_results:
    df = pd.DataFrame(filtered_results)[
        [
            "result_id",
            "order_id",
            "patient_name",
            "test_name",
            "result_value",
            "unit",
            "ref_min",
            "ref_max",
            "flag",
            "approval_status",
            "approver_name",
        ]
    ]
    df["Reference Range"] = df.apply(lambda r: f"{r['ref_min']:g} – {r['ref_max']:g}", axis=1)
    df = df[
        [
            "result_id",
            "order_id",
            "patient_name",
            "test_name",
            "result_value",
            "unit",
            "Reference Range",
            "flag",
            "approval_status",
            "approver_name",
        ]
    ]
    df.columns = [
        "Result ID",
        "Order ID",
        "Patient",
        "Test Name",
        "Value",
        "Unit",
        "Reference Range",
        "Flag",
        "Approval",
        "Reviewed By",
    ]
    df["Reviewed By"] = df["Reviewed By"].fillna("—")
    styled = (
        df.style.format({"Value": "{:g}"})
        .map(_style_flag, subset=["Flag"])
        .map(_style_approval, subset=["Approval"])
    )
    st.dataframe(styled, width="stretch", hide_index=True)
else:
    st.info("No test results match the current filter.")

# ---- 3. Doctor Approval / Rejection ----
if can_review:
    st.divider()
    st.subheader("Doctor Verification & Sign-Off")
    orders_with_results = sorted({r["order_id"] for r in results})
    if not orders_with_results:
        st.info("No orders have entered results awaiting review.")
    else:
        review_order_id = st.selectbox("Select Order to Review", orders_with_results, key="review_order_sel")
        order_res = [r for r in results if r["order_id"] == review_order_id]
        st.caption(
            f"Patient: **{order_res[0]['patient_name']}** ({order_res[0]['patient_id']}) • "
            f"Tests entered: **{len(order_res)}** • "
            f"Current status: **{order_res[0]['approval_status']}**"
        )
        col_app, col_rej = st.columns(2)
        with col_app:
            if st.button("Approve Order Report", type="primary", width="stretch"):
                try:
                    review_order_results(token, review_order_id, "Approved")
                    st.session_state.pop("ready_report_pdf", None)
                    set_flash("results", f"Order {review_order_id} results approved.")
                    st.rerun()
                except APIError as err:
                    st.error(err.message)
        with col_rej:
            if st.button("Reject & Return for Re-Entry", width="stretch"):
                try:
                    review_order_results(token, review_order_id, "Rejected")
                    st.session_state.pop("ready_report_pdf", None)
                    set_flash("results", f"Order {review_order_id} results rejected and returned to Lab Technician.")
                    st.rerun()
                except APIError as err:
                    st.error(err.message)

# ---- 4. Approved Lab Report PDF Download ----
st.divider()
st.subheader("Download Diagnostic Lab Report (PDF)")
if orders:
    pdf_order_map = {
        f"{o['order_id']} — {o['patient_name']} [{o['status']}]": o["order_id"]
        for o in orders
    }
    sel_pdf_lbl = st.selectbox("Select Order for Report PDF", list(pdf_order_map.keys()), key="pdf_order_sel")
    sel_pdf_order_id = pdf_order_map[sel_pdf_lbl]

    if st.button("Generate Report PDF"):
        try:
            pdf_bytes = download_report_pdf(token, sel_pdf_order_id)
            st.session_state["ready_report_pdf"] = (sel_pdf_order_id, pdf_bytes)
        except APIError as err:
            st.session_state.pop("ready_report_pdf", None)
            st.error(err.message)

    ready = st.session_state.get("ready_report_pdf")
    if ready and ready[0] == sel_pdf_order_id:
        st.download_button(
            label=f"Download LabReport_{sel_pdf_order_id}.pdf",
            data=ready[1],
            file_name=f"LabReport_{sel_pdf_order_id}.pdf",
            mime="application/pdf",
            type="primary",
        )
else:
    st.info("No orders available for report download.")
