import pandas as pd
import streamlit as st

from api_client import (
    APIError,
    create_order,
    get_doctors,
    get_orders,
    get_patients,
    get_tests,
    page_session,
    update_order_status,
)
from ui_helpers import render_page_header, require_auth, set_flash, show_flash, style_order_status

token, user = require_auth(["Admin", "Lab Technician"])

render_page_header("Test Order Management")
show_flash("orders")

with page_session():
    try:
        patients = get_patients(token)
        doctors = get_doctors(token)
        tests = get_tests(token)
    except APIError as err:
        st.error(err.message)
        st.stop()

    st.subheader("Create New Test Order")
    patient_choices = ["-- Select Patient --"] + [f"{p['patient_id']} — {p['name']} ({p['phone']})" for p in patients]
    patient_lookup = {f"{p['patient_id']} — {p['name']} ({p['phone']})": p["patient_id"] for p in patients}

    doctor_choices = ["None (Self / Walk-in)"] + [f"{d['doctor_id']} — {d['name']} ({d['specialization']})" for d in doctors]
    doctor_lookup = {f"{d['doctor_id']} — {d['name']} ({d['specialization']})": d["doctor_id"] for d in doctors}

    test_choices = [f"{t['test_id']} — {t['test_name']} (₹{t['price']:,.0f})" for t in tests]
    test_lookup = {f"{t['test_id']} — {t['test_name']} (₹{t['price']:,.0f})": t for t in tests}

    with st.form("create_order_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            sel_patient = st.selectbox("Patient *", patient_choices)
        with c2:
            sel_doctor = st.selectbox("Referring Doctor (Optional)", doctor_choices)
        sel_tests = st.multiselect("Select Diagnostic Tests *", test_choices)
        submitted = st.form_submit_button("Create Order", type="primary")

    if submitted:
        if sel_patient == "-- Select Patient --":
            st.error("No patient selected. Please select a patient before creating an order.")
        elif not sel_tests:
            st.error("No test selected. Please select at least one diagnostic test.")
        else:
            chosen_test_ids = [test_lookup[label]["test_id"] for label in sel_tests]
            chosen_doctor_id = doctor_lookup.get(sel_doctor)
            try:
                created = create_order(
                    token,
                    {
                        "patient_id": patient_lookup[sel_patient],
                        "doctor_id": chosen_doctor_id,
                        "test_ids": chosen_test_ids,
                    },
                )
                set_flash(
                    "orders",
                    f"Order {created['order_id']} created for {created['patient_name']} — Total Cost: ₹{created['total_cost']:,.2f}",
                )
                st.rerun()
            except APIError as err:
                st.error(err.message)

    st.divider()
    st.subheader("Order Tracking")

    filter_options = [
        "All",
        "Patient bookings awaiting sample collection",
        "Ordered",
        "Sample Collected",
        "Results Entered",
        "Approved",
        "Completed",
        "Cancelled",
    ]
    selected_filter = st.selectbox("Filter Orders", filter_options)

    try:
        if selected_filter == "Patient bookings awaiting sample collection":
            orders = get_orders(token, status="Ordered", booked_by="Patient")
        elif selected_filter == "All":
            orders = get_orders(token)
        else:
            orders = get_orders(token, status=selected_filter)
    except APIError as err:
        st.error(err.message)
        orders = []

if orders:
    rows = []
    for o in orders:
        test_names = ", ".join(item["test_name"] for item in o.get("items", []))
        rows.append(
            {
                "Order ID": o["order_id"],
                "Patient": f"{o['patient_name']} ({o['patient_id']})",
                "Booked By": o.get("booked_by", "Staff"),
                "Collection": o.get("collection_type", "Lab Visit"),
                "Preferred Date": o.get("preferred_date") or "—",
                "Preferred Slot": o.get("preferred_slot") or "—",
                "Referring Doctor": o["doctor_name"] or "Self / Walk-in",
                "Tests": test_names,
                "Total Cost (INR)": o["total_cost"],
                "Status": o["status"],
                "Order Date": o["order_date"][:16].replace("T", " "),
            }
        )
    df = pd.DataFrame(rows)
    st.dataframe(
        df.style.format({"Total Cost (INR)": "₹{:,.2f}"}).map(style_order_status, subset=["Status"]),
        width="stretch",
        hide_index=True,
    )

    with st.expander("Update Order Status Manually"):
        order_map = {f"{o['order_id']} — {o['patient_name']} [{o['status']}]": o for o in orders}
        sel_order_lbl = st.selectbox("Select Order", list(order_map.keys()))
        target_order = order_map[sel_order_lbl]
        allowed_next = target_order.get("allowed_next_statuses", [])

        if not allowed_next:
            st.info(
                f"Order {target_order['order_id']} is in final status '{target_order['status']}' "
                "and cannot be changed further."
            )
        else:
            with st.form(f"update_order_status_form_{target_order['order_id']}"):
                new_status = st.selectbox("Next Valid Status", allowed_next)
                upd_btn = st.form_submit_button("Update Status", type="primary")
            if upd_btn:
                try:
                    updated = update_order_status(token, target_order["order_id"], new_status)
                    set_flash("orders", f"Order {updated['order_id']} status updated to '{updated['status']}'.")
                    st.rerun()
                except APIError as err:
                    st.error(err.message)
else:
    st.info("No test orders match the selected filter.")
