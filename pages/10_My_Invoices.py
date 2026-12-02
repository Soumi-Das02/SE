import pandas as pd
import streamlit as st

from api_client import (
    APIError,
    download_portal_invoice_pdf,
    get_portal_invoices,
    pay_portal_invoice,
)
from ui_helpers import render_page_header, require_auth, set_flash, show_flash, style_payment_status

token, user = require_auth(["Patient"])

render_page_header("My Invoices & Payments")
show_flash("portal_invoices")
st.info("Simulated Payment Notice: Online Card and UPI payments in this prototype are simulated and no real bank or gateway charge occurs.")

try:
    invoices = get_portal_invoices(token)
except APIError as err:
    st.error(err.message)
    st.stop()

if not invoices:
    st.info("You have no invoices on record yet.")
    st.stop()

df = pd.DataFrame(invoices)[
    [
        "invoice_id",
        "order_id",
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
    "Total (INR)",
    "Paid (INR)",
    "Balance Due (INR)",
    "Mode",
    "Status",
    "Invoice Date",
]

styled_df = (
    df.style.format(
        {"Total (INR)": "₹{:,.2f}", "Paid (INR)": "₹{:,.2f}", "Balance Due (INR)": "₹{:,.2f}"}
    )
    .map(style_payment_status, subset=["Status"])
)
st.dataframe(styled_df, width="stretch", hide_index=True)

st.divider()
col_pay, col_pdf = st.columns(2)

with col_pay:
    st.subheader("Pay Outstanding Invoice")
    payable = [inv for inv in invoices if inv["payment_status"] in ("Unpaid", "Partial") and inv["balance_due"] > 0]
    if not payable:
        st.success("All of your invoices are fully paid!")
    else:
        inv_map = {
            f"{inv['invoice_id']} (Order {inv['order_id']}) — Due: ₹{inv['balance_due']:,.2f} [{inv['payment_status']}]": inv
            for inv in payable
        }
        sel_lbl = st.selectbox("Select Invoice to Pay", list(inv_map.keys()))
        sel_inv = inv_map[sel_lbl]

        with st.form(f"portal_pay_form_{sel_inv['invoice_id']}"):
            st.caption(
                f"Total: **₹{sel_inv['amount']:,.2f}** • "
                f"Paid: **₹{sel_inv['amount_paid']:,.2f}** • "
                f"Balance Due: **₹{sel_inv['balance_due']:,.2f}**"
            )
            pay_amount = st.number_input(
                "Payment Amount (INR) *",
                min_value=0.0,
                value=float(sel_inv["balance_due"]),
                step=50.0,
                format="%.2f",
            )
            pay_mode = st.selectbox("Payment Mode *", ["Card", "UPI"])
            pay_submitted = st.form_submit_button("Confirm Simulated Payment", type="primary", width="stretch")

        if pay_submitted:
            if pay_amount <= 0:
                st.error("Payment amount must be greater than zero.")
            elif pay_amount > sel_inv["balance_due"] + 0.001:
                st.error(f"Payment amount cannot exceed the balance due (₹{sel_inv['balance_due']:,.2f}).")
            else:
                try:
                    updated = pay_portal_invoice(token, sel_inv["invoice_id"], float(pay_amount), pay_mode)
                    set_flash(
                        "portal_invoices",
                        f"Payment of ₹{pay_amount:,.2f} via {pay_mode} recorded for {updated['invoice_id']}. "
                        f"New Status: {updated['payment_status']}.",
                    )
                    st.rerun()
                except APIError as err:
                    st.error(err.message)

with col_pdf:
    st.subheader("Download Invoice PDF")
    pdf_map = {
        f"{inv['invoice_id']} — {inv['order_id']} ({inv['payment_status']})": inv["invoice_id"]
        for inv in invoices
    }
    sel_pdf_lbl = st.selectbox("Choose Invoice", list(pdf_map.keys()), key="portal_inv_pdf_sel")
    sel_inv_id = pdf_map[sel_pdf_lbl]

    if st.button("Prepare Invoice PDF", width="stretch"):
        try:
            pdf_bytes = download_portal_invoice_pdf(token, sel_inv_id)
            st.session_state["portal_ready_invoice_pdf"] = (sel_inv_id, pdf_bytes)
        except APIError as err:
            st.session_state.pop("portal_ready_invoice_pdf", None)
            st.error(err.message)

    ready_inv = st.session_state.get("portal_ready_invoice_pdf")
    if ready_inv and ready_inv[0] == sel_inv_id:
        st.download_button(
            label=f"Download Invoice_{sel_inv_id}.pdf",
            data=ready_inv[1],
            file_name=f"Invoice_{sel_inv_id}.pdf",
            mime="application/pdf",
            type="primary",
            width="stretch",
        )
