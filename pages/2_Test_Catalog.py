import pandas as pd
import streamlit as st

from api_client import APIError, create_test, delete_test, get_tests, update_test
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, user = require_auth(["Admin"])

render_page_header("Test Catalog Management")
show_flash("tests")

search_q = st.text_input("Search Tests", placeholder="Filter by test code, name, or sample type...")

try:
    tests = get_tests(token, q=search_q.strip() or None)
except APIError as err:
    st.error(err.message)
    tests = []

if tests:
    df = pd.DataFrame(tests)[["test_id", "test_name", "sample_type", "price", "ref_min", "ref_max", "unit"]]
    df.columns = ["Test ID", "Test Name", "Sample Type", "Price (INR)", "Ref Min", "Ref Max", "Unit"]
    st.dataframe(
        df.style.format({"Price (INR)": "₹{:,.2f}", "Ref Min": "{:g}", "Ref Max": "{:g}"}),
        width="stretch",
        hide_index=True,
    )
else:
    st.info("No tests found in the catalog.")

st.divider()
tab_add, tab_edit = st.tabs(["Add New Test", "Edit / Delete Test"])

with tab_add:
    with st.form("add_test_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            test_name = st.text_input("Test Name *", placeholder="e.g. Serum Ferritin")
            price = st.number_input("Price (INR) *", min_value=1.0, value=450.0, step=10.0)
            sample_type = st.selectbox("Sample Type *", ["Blood", "Urine", "Stool", "Swab", "Sputum", "Serum", "Other"])
        with c2:
            ref_min = st.number_input("Reference Minimum *", value=20.0, format="%.2f")
            ref_max = st.number_input("Reference Maximum *", value=300.0, format="%.2f")
            unit = st.text_input("Unit *", placeholder="e.g. ng/mL, mg/dL, U/L")
        add_submitted = st.form_submit_button("Add Test to Catalog", type="primary")

    if add_submitted:
        if not test_name.strip() or not unit.strip():
            st.error("Test Name and Unit are required.")
        else:
            try:
                created = create_test(
                    token,
                    {
                        "test_name": test_name.strip(),
                        "price": float(price),
                        "sample_type": sample_type,
                        "ref_min": float(ref_min),
                        "ref_max": float(ref_max),
                        "unit": unit.strip(),
                    },
                )
                set_flash("tests", f"Added test {created['test_id']} — {created['test_name']}.")
                st.rerun()
            except APIError as err:
                st.error(err.message)

with tab_edit:
    if not tests:
        st.info("No tests available to modify.")
    else:
        test_map = {f"{t['test_id']} — {t['test_name']}": t for t in tests}
        sel_label = st.selectbox("Select Test", list(test_map.keys()))
        sel = test_map[sel_label]
        sample_types = ["Blood", "Urine", "Stool", "Swab", "Sputum", "Serum", "Other"]

        with st.form(f"edit_test_form_{sel['test_id']}"):
            c1, c2 = st.columns(2)
            with c1:
                e_name = st.text_input("Test Name *", value=sel["test_name"])
                e_price = st.number_input("Price (INR) *", min_value=1.0, value=float(sel["price"]), step=10.0)
                e_sample = st.selectbox(
                    "Sample Type *",
                    sample_types,
                    index=sample_types.index(sel["sample_type"]) if sel["sample_type"] in sample_types else 0,
                )
            with c2:
                e_min = st.number_input("Reference Minimum *", value=float(sel["ref_min"]), format="%.2f")
                e_max = st.number_input("Reference Maximum *", value=float(sel["ref_max"]), format="%.2f")
                e_unit = st.text_input("Unit *", value=sel["unit"])
            col_save, col_del = st.columns(2)
            save_btn = col_save.form_submit_button("Update Test", type="primary", width="stretch")
            del_btn = col_del.form_submit_button("Delete Test", width="stretch")

        if save_btn:
            if not e_name.strip() or not e_unit.strip():
                st.error("Test Name and Unit are required.")
            else:
                try:
                    updated = update_test(
                        token,
                        sel["test_id"],
                        {
                            "test_name": e_name.strip(),
                            "price": float(e_price),
                            "sample_type": e_sample,
                            "ref_min": float(e_min),
                            "ref_max": float(e_max),
                            "unit": e_unit.strip(),
                        },
                    )
                    set_flash("tests", f"Updated test {updated['test_id']} ({updated['test_name']}).")
                    st.rerun()
                except APIError as err:
                    st.error(err.message)

        if del_btn:
            try:
                delete_test(token, sel["test_id"])
                set_flash("tests", f"Deleted test {sel['test_id']} ({sel['test_name']}).")
                st.rerun()
            except APIError as err:
                st.error(err.message)
