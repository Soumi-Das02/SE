import pandas as pd
import streamlit as st

from api_client import APIError, create_doctor, delete_doctor, get_doctors, update_doctor
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, user = require_auth(["Admin"])

render_page_header("Referring Doctor Management")
show_flash("doctors")

search_q = st.text_input("Search Doctors", placeholder="Filter by ID, doctor name, or specialization...")

try:
    doctors = get_doctors(token, q=search_q.strip() or None)
except APIError as err:
    st.error(err.message)
    doctors = []

if doctors:
    df = pd.DataFrame(doctors)[["doctor_id", "name", "specialization", "phone"]]
    df.columns = ["Doctor ID", "Doctor Name", "Specialization", "Phone"]
    st.dataframe(df, width="stretch", hide_index=True)
else:
    st.info("No referring doctors found.")

st.divider()
tab_add, tab_edit = st.tabs(["Add Referring Doctor", "Edit / Delete Doctor"])

with tab_add:
    with st.form("add_doctor_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            doc_name = st.text_input("Doctor Name *", placeholder="e.g. Dr. Kavita Krishnan")
            specialization = st.text_input("Specialization *", placeholder="e.g. Pathology / General Medicine")
        with c2:
            doc_phone = st.text_input("Phone Number (10 digits) *", placeholder="e.g. 9876501234")
        add_btn = st.form_submit_button("Add Doctor", type="primary")

    if add_btn:
        if not doc_name.strip() or not specialization.strip() or not doc_phone.strip():
            st.error("Doctor Name, Specialization, and 10-digit Phone Number are required.")
        else:
            try:
                created = create_doctor(
                    token,
                    {
                        "name": doc_name.strip(),
                        "specialization": specialization.strip(),
                        "phone": doc_phone.strip(),
                    },
                )
                set_flash("doctors", f"Added referring doctor {created['doctor_id']} — {created['name']}.")
                st.rerun()
            except APIError as err:
                st.error(err.message)

with tab_edit:
    if not doctors:
        st.info("No doctors available to edit.")
    else:
        doc_map = {f"{d['doctor_id']} — {d['name']} ({d['specialization']})": d for d in doctors}
        sel_lbl = st.selectbox("Select Doctor", list(doc_map.keys()))
        sel_doc = doc_map[sel_lbl]

        with st.form(f"edit_doctor_form_{sel_doc['doctor_id']}"):
            c1, c2 = st.columns(2)
            with c1:
                e_name = st.text_input("Doctor Name *", value=sel_doc["name"])
                e_spec = st.text_input("Specialization *", value=sel_doc["specialization"])
            with c2:
                e_phone = st.text_input("Phone Number (10 digits) *", value=sel_doc["phone"])
            col_u, col_d = st.columns(2)
            upd_btn = col_u.form_submit_button("Update Doctor", type="primary", width="stretch")
            del_btn = col_d.form_submit_button("Delete Doctor", width="stretch")

        if upd_btn:
            if not e_name.strip() or not e_spec.strip() or not e_phone.strip():
                st.error("All fields are required.")
            else:
                try:
                    updated = update_doctor(
                        token,
                        sel_doc["doctor_id"],
                        {
                            "name": e_name.strip(),
                            "specialization": e_spec.strip(),
                            "phone": e_phone.strip(),
                        },
                    )
                    set_flash("doctors", f"Updated doctor {updated['doctor_id']} ({updated['name']}).")
                    st.rerun()
                except APIError as err:
                    st.error(err.message)

        if del_btn:
            try:
                delete_doctor(token, sel_doc["doctor_id"])
                set_flash("doctors", f"Deleted doctor {sel_doc['doctor_id']} ({sel_doc['name']}).")
                st.rerun()
            except APIError as err:
                st.error(err.message)
