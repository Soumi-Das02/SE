from datetime import date, timedelta
import pandas as pd
import plotly.express as px
import streamlit as st

from api_client import APIError, get_dashboard
from ui_helpers import render_page_header, require_auth

token, user = require_auth(["Admin"])

render_page_header("Executive Analytics Dashboard")

today = date.today()
f1, f2, _ = st.columns([1.2, 1.2, 2])
with f1:
    start_dt = st.date_input("Start Date", value=today - timedelta(days=29))
with f2:
    end_dt = st.date_input("End Date", value=today)

if start_dt > end_dt:
    st.error("Invalid date range: Start Date cannot be later than End Date. Please adjust your filter.")
    st.stop()

try:
    data = get_dashboard(token, start_date=start_dt, end_date=end_dt)
except APIError as err:
    st.error(err.message)
    st.stop()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Total Patients", data["total_patients"])
m2.metric("Orders Today", data["orders_today"])
m3.metric("Pending Results", data["pending_results"])
m4.metric("Revenue Collected (Range)", f"₹{data['revenue_collected']:,.2f}")

st.divider()

if data["orders_in_range"] == 0 and not data["revenue_by_date"]:
    st.info(f"No order or billing activity found between {start_dt} and {end_dt}.")
    st.stop()

c_left, c_right = st.columns(2)

with c_left:
    st.subheader("Orders by Status")
    if data["orders_by_status"]:
        df_status = pd.DataFrame(data["orders_by_status"])
        fig_status = px.pie(
            df_status,
            names="status",
            values="count",
            hole=0.45,
            color_discrete_sequence=["#0F766E", "#14B8A6", "#0284C7", "#F59E0B", "#16A34A"],
        )
        fig_status.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_status, width="stretch")
    else:
        st.info("No orders recorded in this date range.")

with c_right:
    st.subheader("Revenue Collected by Date")
    if data["revenue_by_date"]:
        df_rev = pd.DataFrame(data["revenue_by_date"])
        fig_rev = px.bar(
            df_rev,
            x="date",
            y="revenue",
            labels={"date": "Date", "revenue": "Revenue (INR)"},
            color_discrete_sequence=["#0F766E"],
        )
        fig_rev.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_rev, width="stretch")
    else:
        st.info("No revenue collected in this date range.")

st.subheader("Most-Ordered Diagnostic Tests")
if data["most_ordered_tests"]:
    df_tests = pd.DataFrame(data["most_ordered_tests"]).sort_values("count", ascending=True)
    fig_tests = px.bar(
        df_tests,
        x="count",
        y="test_name",
        orientation="h",
        labels={"count": "Orders Count", "test_name": "Test Name"},
        color_discrete_sequence=["#14B8A6"],
    )
    fig_tests.update_layout(margin=dict(t=20, b=20, l=10, r=10))
    st.plotly_chart(fig_tests, width="stretch")
else:
    st.info("No test items ordered in this date range.")
