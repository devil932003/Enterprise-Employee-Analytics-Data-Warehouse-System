"""Page 1: Employee Management (OLTP CRUD + SCD Type 2 History Tracking)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.entities.employee import Employee
from src.managers.employee_manager import EmployeeManager
from src.utils.streamlit_layout import render_footer, render_navbar

st.set_page_config(page_title="Employee Management", page_icon="👥", layout="wide")
render_navbar()
st.title("Employee Management & Career History")


def get_manager() -> EmployeeManager:
    return EmployeeManager(DatabaseConnection())


mgr = get_manager()

tab_dir, tab_add, tab_upd, tab_hist = st.tabs(
    ["Employee Directory", "Onboard Employee", "Update / Transfer / Salary", "Employment History"]
)

with tab_dir:
    st.subheader("Search & Filter Employees")
    c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
    search_term = c1.text_input("Search by ID, Name, or Email", placeholder="e.g. EMP-000001")
    dept_filter = c2.selectbox("Department", ["All", "Research & Development", "Sales", "Human Resources"])
    status_filter = c3.selectbox("Status", ["All", "Active", "Resigned", "Terminated"])
    page_size = c4.selectbox("Rows per page", [25, 50, 100], index=0)

    total_rows = mgr.count_employees(search_term, dept_filter, status_filter)
    max_pages = max(1, (total_rows + page_size - 1) // page_size)
    page_num = st.number_input("Page", min_value=1, max_value=max_pages, value=1)
    offset = (page_num - 1) * page_size

    rows = mgr.search_employees(search_term, dept_filter, status_filter, limit=page_size, offset=offset)
    st.caption(f"Showing {len(rows)} of {total_rows:,} matching employees (Page {page_num} of {max_pages:,})")
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("No matching employees found.")

with tab_add:
    st.subheader("Onboard New Employee")
    st.caption("Employee ID is assigned automatically when you submit.")
    with st.form("onboard_employee_form"):
        col1, col2, col3 = st.columns(3)
        first_name = col1.text_input("First Name*")
        last_name = col2.text_input("Last Name*")
        email = col3.text_input("Email*", placeholder="alex.morgan@enterprise-hr.com")

        gender = col1.selectbox("Gender", ["Female", "Male", "Non-Binary"])
        age = col2.number_input("Age", min_value=18, max_value=80, value=30)
        department = col3.selectbox("Department", ["Research & Development", "Sales", "Human Resources"])

        job_role = col1.text_input("Job Role*", value="Research Scientist")
        job_level = col2.number_input("Job Level", min_value=1, max_value=10, value=2)
        salary = col3.number_input("Annual Salary ($)", min_value=20000.0, max_value=500000.0, value=85000.0, step=1000.0)

        hire_date = col1.date_input("Hire Date", value=date.today())

        submitted = st.form_submit_button("Onboard Employee", type="primary")
        if submitted:
            try:
                emp = Employee(
                    first_name=first_name,
                    last_name=last_name,
                    email=email,
                    gender=gender,
                    age=int(age),
                    department=department,
                    job_role=job_role,
                    job_level=int(job_level),
                    salary=float(salary),
                    hire_date=hire_date,
                )
                created_id = mgr.create_employee(emp)
                st.cache_data.clear()
                st.success(f"Employee {created_id} onboarded successfully.")
            except Exception as exc:
                st.error(f"Could not onboard employee: {exc}")

with tab_upd:
    st.subheader("Update Department, Designation, Salary, or Status")
    lookup_id = st.text_input("Enter Employee ID to Update", value="EMP-000001", key="upd_emp_id")
    emp_data = None
    if lookup_id:
        try:
            emp_data = mgr.get_employee(lookup_id)
        except Exception as exc:
            st.warning(str(exc))

    if emp_data:
        st.info(
            f"**Current Snapshot:** {emp_data['employee_name']} | {emp_data['department']} | "
            f"{emp_data['job_role']} (L{emp_data['job_level']}) | ${float(emp_data['salary']):,.2f} | {emp_data['status']}"
        )
    else:
        st.warning("Enter a valid existing Employee ID (e.g. EMP-000001) to load and enable updates.")

    depts = ["Research & Development", "Sales", "Human Resources"]
    statuses = ["Active", "Resigned", "Terminated"]
    form_disabled = emp_data is None
    form_key_suffix = emp_data["employee_id"] if emp_data else "unavailable"
    dept_idx = (
        depts.index(emp_data["department"])
        if emp_data and emp_data["department"] in depts
        else 0
    )
    st_idx = (
        statuses.index(emp_data["status"])
        if emp_data and emp_data["status"] in statuses
        else 0
    )
    default_role = emp_data["job_role"] if emp_data else ""
    default_level = int(emp_data["job_level"]) if emp_data else 1
    default_salary = float(emp_data["salary"]) if emp_data else 20000.0
    min_salary_val = min(20000.0, default_salary) if default_salary > 0 else 1.0

    with st.form("scd2_update_form"):
        c1, c2, c3 = st.columns(3)
        new_dept = c1.selectbox(
            "New Department",
            depts,
            index=dept_idx,
            disabled=form_disabled,
            key=f"scd2_dept_{form_key_suffix}",
        )
        new_role = c2.text_input(
            "New Job Role",
            value=default_role,
            disabled=form_disabled,
            key=f"scd2_role_{form_key_suffix}",
        )
        new_level = c3.number_input(
            "New Job Level",
            min_value=1,
            max_value=10,
            value=max(1, min(10, default_level)),
            disabled=form_disabled,
            key=f"scd2_level_{form_key_suffix}",
        )

        new_salary = c1.number_input(
            "New Annual Salary ($)",
            min_value=min_salary_val,
            value=max(min_salary_val, default_salary),
            step=1000.0,
            disabled=form_disabled,
            key=f"scd2_salary_{form_key_suffix}",
        )
        new_status = c2.selectbox(
            "New Status",
            statuses,
            index=st_idx,
            disabled=form_disabled,
            key=f"scd2_status_{form_key_suffix}",
        )
        eff_date = c3.date_input(
            "Effective Date",
            value=date.today(),
            disabled=form_disabled,
            key=f"scd2_eff_date_{form_key_suffix}",
        )
        reason = st.text_input(
            "Change Reason",
            value="Promotion / Compensation Revision",
            disabled=form_disabled,
            key=f"scd2_reason_{form_key_suffix}",
        )

        if st.form_submit_button(
            "Save Employee Update",
            type="primary",
            disabled=form_disabled,
        ):
            if emp_data is None:
                st.error("Enter a valid existing Employee ID before submitting.")
            elif not new_role.strip():
                st.error("New Job Role cannot be empty.")
            else:
                try:
                    changed = mgr.update_employee_with_scd2(
                        employee_id=emp_data["employee_id"],
                        department=new_dept,
                        job_role=new_role.strip(),
                        job_level=int(new_level),
                        salary=float(new_salary),
                        status=new_status,
                        effective_date=eff_date,
                        change_reason=reason,
                    )
                    if changed:
                        st.cache_data.clear()
                        st.success("Employee details updated and career history recorded.")
                    else:
                        st.info("No changes detected in department, role, level, salary, or status.")
                except Exception as exc:
                    st.error(f"Update failed: {exc}")

with tab_hist:
    st.subheader("Employee Career & Compensation History")
    hist_id = st.text_input("Employee ID", value="EMP-000001", key="hist_emp_id")
    if hist_id:
        try:
            history = mgr.get_employee_history(hist_id)
            if history:
                history_df = pd.DataFrame(history)
                history_df["effective_end_date"] = history_df["effective_end_date"].map(
                    lambda value: "Current" if str(value)[:10] == "9999-12-31" else value
                )
                history_df = history_df[
                    [
                        "employee_key",
                        "employee_id",
                        "employee_name",
                        "department",
                        "job_role",
                        "job_level",
                        "salary",
                        "status",
                        "effective_start_date",
                        "effective_end_date",
                        "is_current",
                        "change_reason",
                    ]
                ].rename(
                    columns={
                        "employee_key": "employee_key",
                        "employee_id": "Employee ID",
                        "employee_name": "Employee Name",
                        "department": "Department",
                        "job_role": "Job Role",
                        "job_level": "Job Level",
                        "salary": "Salary ($)",
                        "status": "Status",
                        "effective_start_date": "Effective From",
                        "effective_end_date": "Effective To",
                        "is_current": "is_current",
                        "change_reason": "Change Reason",
                    }
                )
                st.dataframe(history_df, use_container_width=True, hide_index=True)
            else:
                st.info("No employment history found for this Employee ID.")
        except Exception as exc:
            st.error(str(exc))
render_footer()