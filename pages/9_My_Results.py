import pandas as pd
import streamlit as st

from api_client import APIError, download_portal_report_pdf, get_portal_results
from ui_helpers import render_page_header, require_auth, style_flag

token, user = require_auth(["Patient"])

render_page_header("My Test Results")

try:
    order_groups = get_portal_results(token)
except APIError as err:
    st.error(err.message)
    st.stop()

if not order_groups:
    st.info(
        "You do not have any approved test results yet. "
        "Results will appear here automatically once reviewed and approved by a doctor."
    )
    st.stop()

for group in order_groups:
    order_id = group["order_id"]
    order_dt = group["order_date"][:16].replace("T", " ")
    approval_dt = group["approval_date"][:16].replace("T", " ") if group.get("approval_date") else "—"
    doctor_label = group.get("doctor_name") or "Self / Walk-in"

    with st.container(border=True):
        h1, h2 = st.columns([3, 1])
        with h1:
            st.subheader(f"Order {order_id}")
            st.caption(
                f"Order Date: **{order_dt}** • Referring Doctor: **{doctor_label}** • "
                f"Approved On: **{approval_dt}**"
            )
        with h2:
            if st.button("Prepare Report PDF", key=f"prep_pdf_{order_id}", width="stretch"):
                try:
                    pdf_bytes = download_portal_report_pdf(token, order_id)
                    st.session_state[f"portal_report_pdf_{order_id}"] = pdf_bytes
                except APIError as err:
                    st.session_state.pop(f"portal_report_pdf_{order_id}", None)
                    st.error(err.message)

            ready_bytes = st.session_state.get(f"portal_report_pdf_{order_id}")
            if ready_bytes:
                st.download_button(
                    label="Download Report PDF",
                    data=ready_bytes,
                    file_name=f"LabReport_{order_id}.pdf",
                    mime="application/pdf",
                    type="primary",
                    key=f"dl_pdf_{order_id}",
                    width="stretch",
                )

        rows = []
        for r in group["results"]:
            rows.append(
                {
                    "Sample ID": r["sample_id"],
                    "Test Name": r["test_name"],
                    "Value": r["result_value"],
                    "Unit": r["unit"],
                    "Reference Range": f"{r['ref_min']:g} – {r['ref_max']:g}",
                    "Flag": r["flag"],
                    "Approved By": r.get("approver_name") or "Authorized Doctor",
                }
            )
        df = pd.DataFrame(rows)
        styled = df.style.format({"Value": "{:g}"}).map(style_flag, subset=["Flag"])
        st.dataframe(styled, width="stretch", hide_index=True)
