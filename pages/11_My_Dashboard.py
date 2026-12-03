import pandas as pd
import plotly.express as px
import streamlit as st

from api_client import APIError, get_portal_dashboard, get_portal_me, page_session
from ui_helpers import render_page_header, require_auth

token, user = require_auth(["Patient"])

render_page_header("My Dashboard")

with page_session():
    try:
        profile = get_portal_me(token)
        dash = get_portal_dashboard(token)
    except APIError as err:
        st.error(err.message)
        st.stop()

st.caption(
    f"Patient ID: **{profile['patient_id']}** • {profile['name']} "
    f"({profile['age']} yrs, {profile['gender']}) • Phone: {profile['phone']}"
)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Tests Taken", dash["total_tests_taken"])
m2.metric("Total Billed", f"₹{dash['total_billed']:,.2f}")
m3.metric("Total Paid", f"₹{dash['total_paid']:,.2f}")
m4.metric("Outstanding Balance", f"₹{dash['outstanding_balance']:,.2f}")

if dash["pending_reports"] > 0:
    st.info(f"You currently have **{dash['pending_reports']}** order(s) awaiting sample processing or doctor approval.")

st.divider()

if not dash["recent_orders"]:
    st.info("You have not placed any diagnostic test orders yet. Once an order is created at the lab, your summary and charts will appear here.")
    st.stop()

c_left, c_right = st.columns(2)

with c_left:
    st.subheader("Approved Result Flags (Low / Normal / High)")
    flag_df = pd.DataFrame(dash["flag_counts"])
    if flag_df["count"].sum() == 0:
        st.info("No approved test results available yet to display flag distribution.")
    else:
        fig_flags = px.pie(
            flag_df,
            names="flag",
            values="count",
            hole=0.45,
            color="flag",
            color_discrete_map={"Normal": "#16A34A", "Low": "#F59E0B", "High": "#DC2626"},
        )
        fig_flags.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_flags, width="stretch")

with c_right:
    st.subheader("Billing Summary (Billed vs Paid)")
    bill_df = pd.DataFrame(
        [
            {"Category": "Total Billed", "Amount": dash["total_billed"]},
            {"Category": "Total Paid", "Amount": dash["total_paid"]},
            {"Category": "Outstanding", "Amount": dash["outstanding_balance"]},
        ]
    )
    fig_bill = px.bar(
        bill_df,
        x="Category",
        y="Amount",
        color="Category",
        labels={"Amount": "Amount (INR)"},
        color_discrete_map={
            "Total Billed": "#0F766E",
            "Total Paid": "#16A34A",
            "Outstanding": "#F59E0B",
        },
    )
    fig_bill.update_layout(margin=dict(t=20, b=20, l=10, r=10), showlegend=False)
    st.plotly_chart(fig_bill, width="stretch")

st.subheader("Recent Orders")
recent_df = pd.DataFrame(dash["recent_orders"])[
    ["order_id", "order_date", "test_count", "total_cost", "status"]
]
recent_df["order_date"] = recent_df["order_date"].str.slice(0, 16).str.replace("T", " ")
recent_df.columns = ["Order ID", "Order Date", "Tests", "Total Cost (INR)", "Status"]
st.dataframe(
    recent_df.style.format({"Total Cost (INR)": "₹{:,.2f}"}),
    width="stretch",
    hide_index=True,
)
