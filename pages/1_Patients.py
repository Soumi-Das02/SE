import pandas as pd
import streamlit as st

from api_client import APIError, create_patient, get_patients, update_patient
from ui_helpers import render_page_header, require_auth, set_flash, show_flash

token, user = require_auth(["Admin", "Lab Technician"])
role = user["role"]
can_register = role in ("Admin", "Lab Technician")
can_edit = role == "Admin"

render_page_header("Patient Management")
show_flash("patients")

search_col1, search_col2 = st.columns([3, 1])
with search_col1:
    search_query = st.text_input(
        "Search Patients",
        placeholder="Search by Patient ID (PAT-0001), Name, or 10-digit Phone...",
    )
with search_col2:
    st.write("")
    st.write("")
    if st.button("Refresh List", width="stretch"):
        st.rerun()

try:
    patients = get_patients(token, q=search_query.strip() or None)
except APIError as err:
    st.error(err.message)
    patients = []

if patients:
    df = pd.DataFrame(patients)[["patient_id", "name", "age", "gender", "phone", "address"]]
    df.columns = ["Patient ID", "Name", "Age", "Gender", "Phone", "Address"]
    st.dataframe(df, width="stretch", hide_index=True)
else:
    st.info("No matching patient records found.")

if not can_register:
    st.stop()

st.divider()
if can_edit:
    tab_add, tab_edit = st.tabs(["Register New Patient", "Edit Patient Record"])
else:
    st.info("Lab Technicians can view, search, and register walk-in patients. Editing existing patient records is restricted to Admin.")
    tab_add = st.container()
    tab_edit = None

with tab_add:
    with st.form("register_patient_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Full Name *", placeholder="e.g. Anjali Verma")
            age = st.number_input("Age *", min_value=0, max_value=120, value=30, step=1)
            gender = st.selectbox("Gender *", ["Male", "Female", "Other"])
        with c2:
            phone = st.text_input("Phone Number (10 digits) *", placeholder="e.g. 9876543210")
            address = st.text_area("Address *", placeholder="Street, City, State")
        submitted = st.form_submit_button("Register Patient", type="primary")

    if submitted:
        if not name.strip() or not phone.strip() or not address.strip():
            st.error("All fields (Name, Age, Gender, Phone, Address) are required.")
        else:
            try:
                created = create_patient(
                    token,
                    {
                        "name": name.strip(),
                        "age": int(age),
                        "gender": gender,
                        "phone": phone.strip(),
                        "address": address.strip(),
                    },
                )
                set_flash("patients", f"Patient '{created['name']}' registered with ID {created['patient_id']}.")
                st.rerun()
            except APIError as err:
                st.error(err.message)

if tab_edit is not None:
    with tab_edit:
        if not patients:
            st.info("No patients available to edit.")
        else:
            patient_options = {f"{p['patient_id']} — {p['name']} ({p['phone']})": p for p in patients}
            selected_label = st.selectbox("Select Patient to Edit", list(patient_options.keys()))
            selected = patient_options[selected_label]

            with st.form(f"edit_patient_form_{selected['patient_id']}"):
                c1, c2 = st.columns(2)
                with c1:
                    edit_name = st.text_input("Full Name *", value=selected["name"])
                    edit_age = st.number_input("Age *", min_value=0, max_value=120, value=int(selected["age"]), step=1)
                    genders = ["Male", "Female", "Other"]
                    edit_gender = st.selectbox(
                        "Gender *",
                        genders,
                        index=genders.index(selected["gender"]) if selected["gender"] in genders else 0,
                    )
                with c2:
                    edit_phone = st.text_input("Phone Number (10 digits) *", value=selected["phone"])
                    edit_address = st.text_area("Address *", value=selected["address"])
                update_submitted = st.form_submit_button("Save Changes", type="primary")

            if update_submitted:
                if not edit_name.strip() or not edit_phone.strip() or not edit_address.strip():
                    st.error("All fields are required.")
                else:
                    try:
                        updated = update_patient(
                            token,
                            selected["patient_id"],
                            {
                                "name": edit_name.strip(),
                                "age": int(edit_age),
                                "gender": edit_gender,
                                "phone": edit_phone.strip(),
                                "address": edit_address.strip(),
                            },
                        )
                        set_flash("patients", f"Updated patient record {updated['patient_id']} ({updated['name']}).")
                        st.rerun()
                    except APIError as err:
                        st.error(err.message)
