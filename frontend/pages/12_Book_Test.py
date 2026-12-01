from datetime import date, timedelta
import pandas as pd
import streamlit as st

from api_client import APIError, create_portal_order, get_portal_tests
from ui_helpers import render_page_header, require_auth

CONFIRMATION_KEY = "booking_confirmation"
LOCK_KEY = "booking_in_progress"
ERROR_KEY = "booking_error"
WIDGET_KEYS = (
    "book_test_selected_labels",
    "book_test_collection_type",
    "book_test_preferred_date",
    "book_test_preferred_slot",
)


def _clear_booking_state(clear_widgets: bool = False) -> None:
    """Clear stored booking state and optionally reset form selections."""
    st.session_state.pop(CONFIRMATION_KEY, None)
    st.session_state.pop(LOCK_KEY, None)
    st.session_state.pop(ERROR_KEY, None)
    if clear_widgets:
        for key in WIDGET_KEYS:
            st.session_state.pop(key, None)


def _start_booking() -> None:
    """Acquire submission lock before running the booking API call."""
    if st.session_state.get(LOCK_KEY) or st.session_state.get(CONFIRMATION_KEY):
        return
    if not st.session_state.get("book_test_selected_labels"):
        st.session_state[ERROR_KEY] = (
            "Please select at least one diagnostic test before confirming your booking."
        )
        return
    st.session_state.pop(ERROR_KEY, None)
    st.session_state[LOCK_KEY] = True


token, user = require_auth(["Patient"])

render_page_header("Book a Test")

confirmation = st.session_state.get(CONFIRMATION_KEY)
if confirmation and confirmation.get("patient_id") != user.get("patient_id"):
    _clear_booking_state(clear_widgets=True)
    confirmation = None

if confirmation:
    with st.container(border=True):
        st.subheader("Booking Confirmed")
        m1, m2, m3 = st.columns(3)
        m1.metric("Order ID", confirmation["order_id"])
        m2.metric("Invoice ID", confirmation["invoice_id"])
        m3.metric("Total (INR)", f"₹{confirmation['total_cost']:,.2f}")

        d1, d2, d3 = st.columns(3)
        d1.write(f"**Collection Type:** {confirmation['collection_type']}")
        d2.write(f"**Preferred Date:** {confirmation['preferred_date']}")
        d3.write(f"**Preferred Slot:** {confirmation['preferred_slot']}")

        st.markdown("**Selected Tests**")
        tests_df = pd.DataFrame(confirmation["tests"])
        st.dataframe(
            tests_df.style.format({"Price": "₹{:,.2f}"}),
            width="stretch",
            hide_index=True,
        )

        st.info(
            "You can pay this invoice from My Invoices and track order progress in My Orders."
        )

    btn_col1, btn_col2 = st.columns(2)
    with btn_col1:
        if st.button("Book Another Test", type="primary", width="stretch"):
            _clear_booking_state(clear_widgets=True)
            st.rerun()
    with btn_col2:
        if st.button("Go to My Invoices", width="stretch"):
            _clear_booking_state(clear_widgets=True)
            st.switch_page("pages/10_My_Invoices.py")
    st.stop()

try:
    tests = get_portal_tests(token)
except APIError as err:
    st.error(err.message)
    st.stop()

if not tests:
    st.info("No diagnostic tests are currently available in the catalog.")
    st.stop()

with st.expander("Browse Full Test Catalog & Prices", expanded=False):
    cat_df = pd.DataFrame(tests)[["test_id", "test_name", "sample_type", "price", "ref_min", "ref_max", "unit"]]
    cat_df.columns = ["Code", "Test Name", "Sample Type", "Price (INR)", "Ref Min", "Ref Max", "Unit"]
    st.dataframe(
        cat_df.style.format({"Price (INR)": "₹{:,.2f}", "Ref Min": "{:g}", "Ref Max": "{:g}"}),
        width="stretch",
        hide_index=True,
    )

test_options = {
    f"{t['test_id']} — {t['test_name']} ({t['sample_type']}) — ₹{t['price']:,.2f}": t
    for t in tests
}

today = date.today()
max_date = today + timedelta(days=30)
in_progress = bool(st.session_state.get(LOCK_KEY, False))

col_left, col_right = st.columns([1.3, 1])

with col_left:
    st.subheader("1. Select Tests & Appointment Details")
    selected_labels = st.multiselect(
        "Diagnostic Tests *",
        list(test_options.keys()),
        placeholder="Choose one or more tests...",
        key="book_test_selected_labels",
        disabled=in_progress,
    )
    collection_type = st.radio(
        "Collection Type *",
        ["Lab Visit", "Home Collection"],
        horizontal=True,
        key="book_test_collection_type",
        disabled=in_progress,
    )
    c_d, c_s = st.columns(2)
    with c_d:
        preferred_date = st.date_input(
            "Preferred Date *",
            value=today,
            min_value=today,
            max_value=max_date,
            key="book_test_preferred_date",
            disabled=in_progress,
        )
    with c_s:
        preferred_slot = st.selectbox(
            "Preferred Time Slot *",
            ["Morning 7-10", "Midday 10-1", "Afternoon 2-5"],
            key="book_test_preferred_slot",
            disabled=in_progress,
        )

selected_tests = [test_options[lbl] for lbl in selected_labels]
live_total = round(sum(t["price"] for t in selected_tests), 2)

with col_right:
    st.subheader("2. Booking Summary")
    with st.container(border=True):
        st.metric("Estimated Total (INR)", f"₹{live_total:,.2f}")
        st.write(f"**Selected Tests:** {len(selected_tests)}")
        st.write(f"**Collection Type:** {collection_type}")
        st.write(f"**Preferred Date:** {preferred_date.strftime('%d-%b-%Y')}")
        st.write(f"**Preferred Slot:** {preferred_slot}")

        if selected_tests:
            summary_df = pd.DataFrame(
                [
                    {"Test": t["test_name"], "Sample": t["sample_type"], "Price": t["price"]}
                    for t in selected_tests
                ]
            )
            st.dataframe(
                summary_df.style.format({"Price": "₹{:,.2f}"}),
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("Select at least one test on the left to review your itemized summary.")

        err_msg = st.session_state.pop(ERROR_KEY, None)
        if err_msg:
            st.error(err_msg)

        st.button(
            "Processing..." if in_progress else "Confirm Test Booking",
            type="primary",
            width="stretch",
            disabled=in_progress,
            on_click=_start_booking,
        )

if in_progress:
    if not selected_tests:
        st.session_state[LOCK_KEY] = False
        st.session_state[ERROR_KEY] = (
            "Please select at least one diagnostic test before confirming your booking."
        )
        st.rerun()

    try:
        with st.spinner("Submitting your test booking..."):
            created = create_portal_order(
                token,
                {
                    "test_ids": [t["test_id"] for t in selected_tests],
                    "collection_type": collection_type,
                    "preferred_date": preferred_date.isoformat(),
                    "preferred_slot": preferred_slot,
                },
            )
        st.session_state[CONFIRMATION_KEY] = {
            "patient_id": user.get("patient_id"),
            "order_id": created["order_id"],
            "invoice_id": created.get("invoice_id") or "Generated",
            "total_cost": created["total_cost"],
            "tests": [
                {
                    "Test": t["test_name"],
                    "Sample": t["sample_type"],
                    "Price": t["price"],
                }
                for t in selected_tests
            ],
            "collection_type": collection_type,
            "preferred_date": preferred_date.strftime("%d-%b-%Y"),
            "preferred_slot": preferred_slot,
        }
        st.session_state.pop(ERROR_KEY, None)
    except APIError as err:
        st.session_state[ERROR_KEY] = err.message
    finally:
        st.session_state[LOCK_KEY] = False
    st.rerun()
