from datetime import datetime
import pandas as pd
import streamlit as st

from api_client import APIError, create_sample, get_orders, get_samples, page_session
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, user = require_auth(["Admin", "Lab Technician"])

render_page_header("Sample Collection & Tracking")
show_flash("samples")

with page_session():
    try:
        orders = get_orders(token)
        samples = get_samples(token)
    except APIError as err:
        st.error(err.message)
        orders, samples = [], []

st.subheader("Record Sample Collection")

order_choices = ["-- Select Order --"] + [
    f"{o['order_id']} — {o['patient_name']} [{o['status']}]"
    for o in orders
    if o["status"] != "Cancelled"
]

with st.form("record_sample_form", clear_on_submit=True):
    c1, c2 = st.columns(2)
    with c1:
        selected_order_lbl = st.selectbox("Select Existing Order *", order_choices)
        manual_order_id = st.text_input(
            "Or Enter Order ID Manually (optional override)",
            placeholder="e.g. ORD-0005",
        )
    with c2:
        sample_type = st.selectbox(
            "Sample Type *",
            ["", "Blood", "Urine", "Stool", "Swab", "Sputum", "Serum", "Other"],
        )
        col_date, col_time = st.columns(2)
        with col_date:
            c_date = st.date_input("Collection Date", value=datetime.now().date())
        with col_time:
            c_time = st.time_input("Collection Time", value=datetime.now().time().replace(second=0, microsecond=0))
    status_val = st.selectbox("Initial Sample Status", ["Collected", "Processing"])
    submitted = st.form_submit_button("Record Sample", type="primary")

if submitted:
    order_id = manual_order_id.strip() if manual_order_id.strip() else (
        "" if selected_order_lbl == "-- Select Order --" else selected_order_lbl.split(" — ")[0]
    )
    if not order_id or not sample_type.strip():
        st.error("Missing details: Please select or enter an Order ID and choose a Sample Type.")
    else:
        collection_dt = datetime.combine(c_date, c_time).isoformat()
        try:
            created = create_sample(
                token,
                {
                    "order_id": order_id,
                    "sample_type": sample_type.strip(),
                    "collection_time": collection_dt,
                    "status": status_val,
                },
            )
            set_flash(
                "samples",
                f"Sample {created['sample_id']} recorded for Order {created['order_id']}. Order status updated.",
            )
            st.rerun()
        except APIError as err:
            st.error(err.message)

st.divider()
st.subheader("Collected Samples Log")

if samples:
    df = pd.DataFrame(samples)[
        ["sample_id", "order_id", "patient_id", "patient_name", "sample_type", "collection_time", "status"]
    ]
    df["collection_time"] = df["collection_time"].str.slice(0, 16).str.replace("T", " ")
    df.columns = ["Sample ID", "Order ID", "Patient ID", "Patient Name", "Sample Type", "Collection Time", "Status"]
    st.dataframe(df, width="stretch", hide_index=True)
else:
    st.info("No samples have been recorded yet.")
