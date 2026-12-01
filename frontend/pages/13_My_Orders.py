import pandas as pd
import streamlit as st

from api_client import APIError, cancel_portal_order, get_portal_orders
from ui_helpers import render_page_header, require_auth, set_flash, show_flash, style_order_status, style_payment_status

token, user = require_auth(["Patient"])

render_page_header("My Orders")
show_flash("my_orders")

try:
    orders = get_portal_orders(token)
except APIError as err:
    st.error(err.message)
    st.stop()

if not orders:
    st.info("You have not placed any diagnostic test orders yet. Visit **Book a Test** to schedule one.")
    st.stop()

rows = []
for o in orders:
    test_names = ", ".join(t["test_name"] for t in o.get("tests", []))
    rows.append(
        {
            "Order ID": o["order_id"],
            "Order Date": o["order_date"][:16].replace("T", " "),
            "Tests": test_names,
            "Collection": o["collection_type"],
            "Preferred Date": o.get("preferred_date") or "—",
            "Preferred Slot": o.get("preferred_slot") or "—",
            "Total (INR)": o["total_cost"],
            "Order Status": o["status"],
            "Invoice": o.get("invoice_id") or "—",
            "Payment": o.get("payment_status") or "—",
        }
    )

df = pd.DataFrame(rows)
styled = (
    df.style.format({"Total (INR)": "₹{:,.2f}"})
    .map(style_order_status, subset=["Order Status"])
    .map(style_payment_status, subset=["Payment"])
)
st.dataframe(styled, width="stretch", hide_index=True)

st.divider()
st.subheader("Cancel an Order")
cancellable = [o for o in orders if o.get("can_cancel")]

if not cancellable:
    st.info(
        "No orders are currently eligible for self-service cancellation. "
        "Only unpaid orders still in 'Ordered' status (before sample collection) can be cancelled online."
    )
else:
    cancel_map = {
        f"{o['order_id']} — ₹{o['total_cost']:,.2f} ({o['collection_type']}, {o.get('preferred_date') or 'N/A'})": o
        for o in cancellable
    }
    sel_lbl = st.selectbox("Select Cancellable Order", list(cancel_map.keys()))
    sel_order = cancel_map[sel_lbl]
    sel_order_id = sel_order["order_id"]

    pending_confirm_id = st.session_state.get("confirm_cancel_order_id")
    if pending_confirm_id != sel_order_id:
        if st.button("Cancel Selected Order", type="secondary"):
            st.session_state["confirm_cancel_order_id"] = sel_order_id
            st.rerun()
    else:
        st.warning(
            f"Are you sure you want to cancel Order **{sel_order_id}** "
            f"(Total ₹{sel_order['total_cost']:,.2f})? Its unpaid invoice will also be cancelled."
        )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Yes, Confirm Cancellation", type="primary", width="stretch"):
                try:
                    cancelled = cancel_portal_order(token, sel_order_id)
                    st.session_state.pop("confirm_cancel_order_id", None)
                    set_flash("my_orders", f"Order {cancelled['order_id']} has been cancelled.")
                    st.rerun()
                except APIError as err:
                    st.session_state.pop("confirm_cancel_order_id", None)
                    st.error(err.message)
        with c2:
            if st.button("Keep Order", width="stretch"):
                st.session_state.pop("confirm_cancel_order_id", None)
                st.rerun()
