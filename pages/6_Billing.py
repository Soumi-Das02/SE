import pandas as pd
import streamlit as st

from api_client import (
    APIError,
    create_invoice,
    download_invoice_pdf,
    get_invoices,
    get_orders,
    page_session,
    record_payment,
)
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, user = require_auth(["Admin"])

render_page_header("Billing & Payments")
show_flash("billing")

with page_session():
    try:
        orders = get_orders(token)
        invoices = get_invoices(token)
    except APIError as err:
        st.error(err.message)
        orders, invoices = [], []

invoiced_order_ids = {inv["order_id"] for inv in invoices}

col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Generate Invoice")
    if not orders:
        st.info("No orders available to invoice.")
    else:
        order_options = {
            f"{o['order_id']} — {o['patient_name']} (₹{o['total_cost']:,.2f})"
            + (" [Invoiced]" if o["order_id"] in invoiced_order_ids else ""): o
            for o in orders
        }
        with st.form("create_invoice_form"):
            sel_order_lbl = st.selectbox("Select Order", list(order_options.keys()))
            gen_btn = st.form_submit_button("Generate Invoice", type="primary", width="stretch")

        if gen_btn:
            chosen_order = order_options[sel_order_lbl]
            try:
                created = create_invoice(token, chosen_order["order_id"])
                set_flash(
                    "billing",
                    f"Invoice {created['invoice_id']} generated for Order {created['order_id']} (₹{created['amount']:,.2f}).",
                )
                st.rerun()
            except APIError as err:
                st.error(err.message)

with col_right:
    st.subheader("Record Payment")
    if not invoices:
        st.info("Generate an invoice first to record a payment.")
    else:
        inv_map = {
            f"{inv['invoice_id']} — {inv['patient_name']} (Due: ₹{inv['balance_due']:,.2f}) [{inv['payment_status']}]": inv
            for inv in invoices
        }
        sel_inv_lbl = st.selectbox("Select Invoice", list(inv_map.keys()))
        sel_inv = inv_map[sel_inv_lbl]

        with st.form(f"record_payment_form_{sel_inv['invoice_id']}"):
            st.caption(
                f"Total: **₹{sel_inv['amount']:,.2f}** | "
                f"Paid: **₹{sel_inv['amount_paid']:,.2f}** | "
                f"Balance Due: **₹{sel_inv['balance_due']:,.2f}**"
            )
            pay_amount = st.number_input(
                "Payment Amount (INR) *",
                value=float(sel_inv["balance_due"]),
                step=50.0,
                format="%.2f",
            )
            pay_mode = st.selectbox("Payment Mode *", ["Cash", "Card", "UPI"])
            pay_btn = st.form_submit_button("Record Payment", type="primary", width="stretch")

        if pay_btn:
            try:
                updated = record_payment(token, sel_inv["invoice_id"], float(pay_amount), pay_mode)
                set_flash(
                    "billing",
                    f"Recorded ₹{pay_amount:,.2f} ({pay_mode}) for {updated['invoice_id']}. "
                    f"Status: {updated['payment_status']}.",
                )
                st.rerun()
            except APIError as err:
                st.error(err.message)

st.divider()
st.subheader("Invoices & Payment History")

if invoices:
    df = pd.DataFrame(invoices)[
        [
            "invoice_id",
            "order_id",
            "patient_name",
            "amount",
            "amount_paid",
            "balance_due",
            "payment_mode",
            "payment_status",
            "invoice_date",
        ]
    ]
    df["payment_mode"] = df["payment_mode"].fillna("—")
    df["invoice_date"] = df["invoice_date"].str.slice(0, 16).str.replace("T", " ")
    df.columns = [
        "Invoice ID",
        "Order ID",
        "Patient",
        "Total (INR)",
        "Paid (INR)",
        "Due (INR)",
        "Mode",
        "Status",
        "Invoice Date",
    ]
    st.dataframe(
        df.style.format({"Total (INR)": "₹{:,.2f}", "Paid (INR)": "₹{:,.2f}", "Due (INR)": "₹{:,.2f}"}),
        width="stretch",
        hide_index=True,
    )

    st.subheader("Download Printable Invoice PDF")
    pdf_inv_map = {f"{inv['invoice_id']} — {inv['patient_name']} ({inv['payment_status']})": inv["invoice_id"] for inv in invoices}
    sel_pdf_inv_lbl = st.selectbox("Choose Invoice", list(pdf_inv_map.keys()), key="inv_pdf_sel")
    sel_inv_id = pdf_inv_map[sel_pdf_inv_lbl]

    if st.button("Prepare Invoice PDF"):
        try:
            pdf_bytes = download_invoice_pdf(token, sel_inv_id)
            st.session_state["ready_invoice_pdf"] = (sel_inv_id, pdf_bytes)
        except APIError as err:
            st.session_state.pop("ready_invoice_pdf", None)
            st.error(err.message)

    ready_inv = st.session_state.get("ready_invoice_pdf")
    if ready_inv and ready_inv[0] == sel_inv_id:
        st.download_button(
            label=f"Download Invoice_{sel_inv_id}.pdf",
            data=ready_inv[1],
            file_name=f"Invoice_{sel_inv_id}.pdf",
            mime="application/pdf",
            type="primary",
        )
else:
    st.info("No invoices have been generated yet.")
