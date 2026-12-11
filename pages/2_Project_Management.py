"""Page 2: Project Management, Many-to-Many Allocations, and Bottleneck Detection."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional

import pandas as pd
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.entities.project import Project, ProjectAssignment
from src.managers.project_manager import ProjectManager

st.set_page_config(page_title="Project Management", page_icon="📁", layout="wide")
st.title("Project Management & Resource Allocation")

mgr = ProjectManager(DatabaseConnection())


def _parse_date(val: Any) -> Optional[date]:
    if val is None or val == "":
        return None
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def _clamp_date(target: date, start_dt: date, end_dt: Optional[date]) -> date:
    if target < start_dt:
        return start_dt
    if end_dt is not None and target > end_dt:
        return end_dt
    return target


tab_port, tab_assign, tab_team, tab_bottle = st.tabs(
    ["Project Portfolio", "Assign Employee", "Project Teams", "Allocation Bottlenecks"]
)

with tab_port:
    projects = mgr.list_projects()

    with st.expander("Create New Project"):
        dc1, dc2 = st.columns(2)
        p_start = dc1.date_input("Start Date*", value=date.today(), key="create_proj_start")
        p_end = dc2.date_input(
            "End Date*",
            value=date.today() + timedelta(days=30),
            key="create_proj_end",
        )
        create_dates_valid = p_end > p_start
        if p_end == p_start:
            st.error("Project Start Date and End Date cannot be the same. End Date must be later than Start Date.")
        elif p_end < p_start:
            st.error("Project End Date cannot be earlier than Start Date.")

        with st.form("create_project_form"):
            c1, c2, c3 = st.columns(3)
            p_code = c1.text_input("Project Code*", placeholder="PRJ-0031")
            p_name = c2.text_input("Project Name*")
            p_dept = c3.selectbox("Department", ["Research & Development", "Sales", "Human Resources"])
            p_cat = c1.text_input("Category", value="Data Engineering")
            p_status = c2.selectbox("Status", ["Planned", "Active", "On Hold", "Completed"])
            p_budget = c3.number_input("Budget ($)", min_value=0.0, value=250000.0, step=10000.0)

            if st.form_submit_button("Create Project", type="primary", disabled=not create_dates_valid):
                try:
                    proj = Project(
                        project_code=p_code,
                        project_name=p_name,
                        department=p_dept,
                        project_category=p_cat,
                        start_date=p_start,
                        end_date=p_end,
                        status=p_status,
                        budget=float(p_budget),
                    )
                    pid = mgr.create_project(proj)
                    st.cache_data.clear()
                    st.success(f"Created Project #{pid} ({proj.project_code}) in OLTP and Dim_Project.")
                except Exception as exc:
                    st.error(f"Error creating project: {exc}")

    if projects:
        with st.expander("Edit Existing Project"):
            proj_by_id = {int(p["project_id"]): p for p in projects}
            edit_pid = st.selectbox(
                "Select Project to Edit",
                list(proj_by_id.keys()),
                format_func=lambda pid: f"{proj_by_id[pid]['project_code']} — {proj_by_id[pid]['project_name']}",
                key="edit_proj_select",
            )
            sel_proj = proj_by_id[edit_pid]
            orig_start = date.fromisoformat(str(sel_proj["start_date"])[:10])
            orig_end = (
                date.fromisoformat(str(sel_proj["end_date"])[:10])
                if sel_proj.get("end_date")
                else orig_start + timedelta(days=30)
            )

            edc1, edc2 = st.columns(2)
            edit_start = edc1.date_input("Start Date*", value=orig_start, key=f"edit_proj_start_{edit_pid}")
            edit_end = edc2.date_input("End Date*", value=orig_end, key=f"edit_proj_end_{edit_pid}")
            edit_dates_valid = edit_end > edit_start
            if edit_end == edit_start:
                st.error("Project Start Date and End Date cannot be the same. End Date must be later than Start Date.")
            elif edit_end < edit_start:
                st.error("Project End Date cannot be earlier than Start Date.")

            with st.form("edit_project_form"):
                ec1, ec2, ec3 = st.columns(3)
                depts = ["Research & Development", "Sales", "Human Resources"]
                dept_idx = depts.index(sel_proj["department"]) if sel_proj["department"] in depts else 0
                statuses = ["Planned", "Active", "On Hold", "Completed", "Cancelled"]
                st_idx = statuses.index(sel_proj["status"]) if sel_proj["status"] in statuses else 1

                edit_name = ec1.text_input("Project Name*", value=sel_proj["project_name"])
                edit_dept = ec2.selectbox("Department", depts, index=dept_idx)
                edit_cat = ec3.text_input("Category", value=sel_proj["project_category"])
                edit_status = ec1.selectbox("Status", statuses, index=st_idx)
                edit_budget = ec2.number_input(
                    "Budget ($)", min_value=0.0, value=float(sel_proj["budget"]), step=10000.0
                )

                if st.form_submit_button("Save Project Changes", type="primary", disabled=not edit_dates_valid):
                    try:
                        edited_proj = Project(
                            project_id=edit_pid,
                            project_code=sel_proj["project_code"],
                            project_name=edit_name,
                            department=edit_dept,
                            project_category=edit_cat,
                            start_date=edit_start,
                            end_date=edit_end,
                            status=edit_status,
                            budget=float(edit_budget),
                        )
                        mgr.update_project(edited_proj)
                        st.cache_data.clear()
                        st.success(f"Updated Project #{edit_pid} ({edited_proj.project_code}) in OLTP and Dim_Project.")
                    except Exception as exc:
                        st.error(f"Error updating project: {exc}")

    heading_col, refresh_col = st.columns([6, 1])
    heading_col.subheader("Enterprise Projects")
    if refresh_col.button("Refresh", key="refresh_enterprise_projects"):
        st.rerun()

    if projects:
        st.dataframe(pd.DataFrame(projects), use_container_width=True, hide_index=True)

with tab_assign:
    st.subheader("Assign Employee to Project (Max 100% Active Allocation)")
    projects = mgr.list_projects()
    if not projects:
        st.info("Create a project first before assigning employees.")
    else:
        proj_by_label = {f"{p['project_code']} — {p['project_name']}": p for p in projects}
        selected_proj_label = st.selectbox(
            "Project*",
            list(proj_by_label.keys()),
            key="assign_proj_select",
        )
        sel_proj = proj_by_label[selected_proj_label]
        sel_pid = int(sel_proj["project_id"])
        proj_start = _parse_date(sel_proj.get("start_date"))
        proj_end = _parse_date(sel_proj.get("end_date"))

        if proj_start is None:
            st.error("Selected project does not have a valid Start Date. Please update the project first.")
        else:
            st.caption(
                f"Project Duration: **{proj_start.isoformat()}** to "
                f"**{proj_end.isoformat() if proj_end else 'Ongoing'}**"
            )
            default_assign_dt = _clamp_date(date.today(), proj_start, proj_end)
            picker_min_date = min(date(2023, 1, 1), proj_start)

            with st.form("assign_emp_form"):
                c1, c2 = st.columns(2)
                emp_id = c1.text_input("Employee ID*", placeholder="EMP-000001")
                alloc_pct = c2.slider("Allocation %", min_value=5, max_value=100, value=50, step=5)
                role_on_proj = c1.text_input("Role on Project", value="Contributor")
                start_dt = c2.date_input(
                    "Start Date*",
                    value=default_assign_dt,
                    min_value=picker_min_date,
                    max_value=proj_end,
                    key=f"assign_start_date_{sel_pid}",
                )
                is_active = c1.checkbox("Active Assignment", value=True)

                if st.form_submit_button("Assign Employee", type="primary"):
                    if start_dt < proj_start or (proj_end is not None and start_dt > proj_end):
                        st.error(
                            f"Assignment Start Date ({start_dt}) must be between "
                            f"{proj_start} and {proj_end or 'Ongoing'}."
                        )
                    else:
                        try:
                            assignment = ProjectAssignment(
                                employee_id=emp_id,
                                project_id=sel_pid,
                                allocation_pct=float(alloc_pct),
                                start_date=start_dt,
                                role_on_project=role_on_proj,
                                is_active=is_active,
                            )
                            aid = mgr.assign_employee(assignment)
                            st.success(f"Assignment #{aid} saved successfully.")
                        except Exception as exc:
                            st.error(f"Assignment rejected: {exc}")

with tab_team:
    st.subheader("View Project Team")
    projects = mgr.list_projects()
    if projects:
        proj_map = {f"{p['project_code']} — {p['project_name']}": p["project_id"] for p in projects}
        chosen = st.selectbox("Select Project", list(proj_map.keys()))
        team = mgr.get_project_team(int(proj_map[chosen]), limit=100)
        if team:
            st.dataframe(pd.DataFrame(team), use_container_width=True, hide_index=True)
        else:
            st.info("No team members assigned to this project yet.")

with tab_bottle:
    st.subheader("Resource Bottlenecks & Staffing Health")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Over-Allocated Employees (>100% Active)**")
        over = mgr.detect_over_allocated_employees()
        if over:
            st.dataframe(pd.DataFrame(over), use_container_width=True, hide_index=True)
        else:
            st.success("No over-allocated employees detected.")

    with col2:
        st.markdown("**Under-Staffed Active Projects (< 5 Active Members)**")
        under = mgr.detect_understaffed_projects(min_members=5)
        if under:
            st.dataframe(pd.DataFrame(under), use_container_width=True, hide_index=True)
        else:
            st.success("All active projects meet minimum staffing levels.")