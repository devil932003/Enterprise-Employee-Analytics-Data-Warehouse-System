"""Page 2: Project Management, Many-to-Many Allocations, and Bottleneck Detection."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Optional

import pandas as pd
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.entities.project import Project, ProjectAssignment
from src.managers.employee_manager import EmployeeManager
from src.managers.project_manager import ProjectManager
from src.utils.validators import validate_employee_id, validate_project_status_for_start_date
from src.utils.streamlit_layout import render_footer, render_navbar

st.set_page_config(page_title="Project Management", page_icon="📁", layout="wide")
render_navbar()
st.title("Project Management & Resource Allocation")

mgr = ProjectManager(DatabaseConnection())
emp_mgr = EmployeeManager(DatabaseConnection())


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


tab_port, tab_assign, tab_remove, tab_team, tab_bottle = st.tabs(
    ["Project Portfolio", "Assign Employee", "Remove Employee", "Project Teams", "Allocation Bottlenecks"]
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

            create_status_error = None
            try:
                validate_project_status_for_start_date(p_start, p_status)
            except ValueError as exc:
                create_status_error = str(exc)
                st.error(create_status_error)

            p_budget = c3.number_input("Budget ($)", min_value=0.0, value=250000.0, step=10000.0)
            create_submitted = st.form_submit_button(
                "Create Project", type="primary", disabled=not create_dates_valid
            )
            if create_submitted and not create_status_error:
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
                    st.success(f"Project {proj.project_code} (#{pid}) created successfully.")
                except Exception as exc:
                    st.error(f"Error creating project: {exc}")

        # Form widgets submit their values together, so the status error appears
        # after submission without disabling otherwise valid status choices.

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

                edit_status_error = None
                try:
                    validate_project_status_for_start_date(edit_start, edit_status)
                except ValueError as exc:
                    edit_status_error = str(exc)
                    st.error(edit_status_error)

                edit_budget = ec2.number_input(
                    "Budget ($)", min_value=0.0, value=float(sel_proj["budget"]), step=10000.0
                )
                edit_submitted = st.form_submit_button(
                    "Save Project Changes", type="primary", disabled=not edit_dates_valid
                )
                if edit_submitted and not edit_status_error:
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
                        st.success(f"Project {edited_proj.project_code} updated successfully.")
                    except Exception as exc:
                        st.error(f"Error updating project: {exc}")

    heading_col, refresh_col = st.columns([8, 1])
    with heading_col:
        st.subheader("Enterprise Projects")
    with refresh_col:
        if st.button("Refresh", key="refresh_projects"):
            st.rerun()

    if projects:
        st.dataframe(pd.DataFrame(projects), use_container_width=True, hide_index=True)

with tab_assign:
    projects = mgr.list_projects()
    if not projects:
        st.info("Create a project first before assigning employees.")
    else:
        proj_by_label = {f"{p['project_code']} — {p['project_name']}": p for p in projects}
        top_c1, top_c2 = st.columns(2)
        selected_proj_label = top_c1.selectbox(
            "Project*",
            list(proj_by_label.keys()),
            key="assign_proj_select",
        )
        raw_emp_id = top_c2.text_input(
            "Employee ID*",
            placeholder="Enter Employee ID (e.g. EMP-000001)",
            key="assign_emp_id_input",
        )
        normalized_emp_id = raw_emp_id.strip().upper()

        sel_proj = proj_by_label[selected_proj_label]
        sel_pid = int(sel_proj["project_id"])
        proj_start = _parse_date(sel_proj.get("start_date"))
        proj_end = _parse_date(sel_proj.get("end_date"))
        employee_hire_date: Optional[date] = None
        employee_lookup_error: Optional[str] = None
        if normalized_emp_id:
            try:
                employee_record = emp_mgr.get_employee(normalized_emp_id)
                if employee_record:
                    employee_hire_date = _parse_date(employee_record.get("hire_date"))
            except ValueError as exc:
                employee_lookup_error = str(exc)

        if proj_start is None:
            st.error("Selected project does not have a valid Start Date. Please update the project first.")
        else:
            st.caption(
                f"Project Duration: **{proj_start.isoformat()}** to "
                f"**{proj_end.isoformat() if proj_end else 'Ongoing'}** | Status: **{sel_proj['status']}**"
            )

            picker_min_start = max(
                proj_start,
                employee_hire_date + timedelta(days=1) if employee_hire_date else proj_start,
            )
            assignment_date_range_valid = proj_end is None or picker_min_start <= proj_end
            if not assignment_date_range_valid:
                st.error(
                    f"No valid assignment dates: the employee's first eligible date "
                    f"({picker_min_start}) is after the project end date ({proj_end})."
                )

            effective_min_start = picker_min_start if assignment_date_range_valid else proj_start
            default_start_dt = _clamp_date(date.today(), effective_min_start, proj_end)
            default_end_dt = proj_end if proj_end is not None else (default_start_dt + timedelta(days=30))

            start_key = f"assign_win_start_{sel_pid}"
            if start_key not in st.session_state or not isinstance(st.session_state[start_key], date):
                st.session_state[start_key] = default_start_dt
            else:
                st.session_state[start_key] = _clamp_date(
                    st.session_state[start_key], effective_min_start, proj_end
                )

            d_c1, d_c2, d_c3 = st.columns([1, 1, 1])
            assign_start_dt = d_c1.date_input(
                "Assignment Start Date*",
                min_value=effective_min_start,
                max_value=proj_end,
                disabled=not assignment_date_range_valid,
                key=start_key,
            )
            has_end_date = d_c3.checkbox(
                "Specify Assignment End Date",
                value=(proj_end is not None),
                key=f"assign_has_end_{sel_pid}",
            )
            if has_end_date:
                end_key = f"assign_win_end_{sel_pid}"
                if end_key not in st.session_state or not isinstance(st.session_state[end_key], date):
                    st.session_state[end_key] = _clamp_date(default_end_dt, assign_start_dt, proj_end)
                else:
                    st.session_state[end_key] = _clamp_date(
                        st.session_state[end_key], assign_start_dt, proj_end
                    )
                assign_end_dt: Optional[date] = d_c2.date_input(
                    "Assignment End Date*",
                    min_value=assign_start_dt,
                    max_value=proj_end,
                    key=end_key,
                )
            else:
                assign_end_dt = None

            window_dates_valid = assignment_date_range_valid
            if assign_start_dt < proj_start or (proj_end is not None and assign_start_dt > proj_end):
                window_dates_valid = False
                st.error(
                    f"Assignment Start Date ({assign_start_dt}) must be between "
                    f"{proj_start} and {proj_end or 'Ongoing'}."
                )
            if employee_hire_date is not None and assign_start_dt <= employee_hire_date:
                window_dates_valid = False
                st.error(
                    f"Assignment Start Date ({assign_start_dt}) must be after "
                    f"Employee Hire Date ({employee_hire_date})."
                )
            if assign_end_dt is not None:
                if assign_end_dt < assign_start_dt:
                    window_dates_valid = False
                    st.error("Assignment End Date cannot be earlier than Assignment Start Date.")
                elif proj_end is not None and assign_end_dt > proj_end:
                    window_dates_valid = False
                    st.error(f"Assignment End Date ({assign_end_dt}) cannot be later than Project End Date ({proj_end}).")

            # Live Employee Bandwidth Lookup for the Selected Date Window
            bandwidth_info: Optional[Dict[str, Any]] = None
            emp_valid_for_submit = False

            if not normalized_emp_id:
                st.info("Enter an Employee ID above (and press Enter) to check bandwidth for the selected dates.")
            elif employee_lookup_error:
                st.error(employee_lookup_error)
            elif window_dates_valid:
                try:
                    validated_emp_id = validate_employee_id(normalized_emp_id)
                    bandwidth_info = mgr.get_employee_bandwidth(
                        validated_emp_id,
                        window_start=assign_start_dt,
                        window_end=assign_end_dt,
                    )
                    if bandwidth_info is None:
                        st.error(f"Employee '{validated_emp_id}' does not exist.")
                    else:
                        peak_pct = float(bandwidth_info["allocated_pct"])
                        available_pct = float(bandwidth_info["available_pct"])
                        emp_status = str(bandwidth_info["status"])
                        emp_hire_date = _parse_date(bandwidth_info.get("hire_date"))
                        emp_valid_for_submit = (
                            emp_status == "Active"
                            and emp_hire_date is not None
                            and assign_start_dt > emp_hire_date
                        )
                        win_label = (
                            f"{assign_start_dt.isoformat()} to {assign_end_dt.isoformat()}"
                            if assign_end_dt is not None
                            else f"{assign_start_dt.isoformat()} onward"
                        )

                        st.markdown(
                            f"**{bandwidth_info['employee_name']}** (`{bandwidth_info['employee_id']}`) — "
                            f"{bandwidth_info['job_role']} | {bandwidth_info['department']} | "
                            f"Status: **{emp_status}** | Window: **{win_label}**"
                        )

                        m1, m2, m3 = st.columns(3)
                        m1.metric("Peak Concurrent Allocation", f"{peak_pct:.1f}%")
                        m2.metric("Available Bandwidth (Window)", f"{available_pct:.1f}%")
                        m3.metric("Clashing Projects in Window", f"{bandwidth_info['active_projects_count']}")

                        st.progress(
                            min(1.0, max(0.0, peak_pct / 100.0)),
                            text=f"Peak Load in Window: {peak_pct:.1f}% | Free Bandwidth: {available_pct:.1f}%",
                        )

                        if bandwidth_info.get("peak_date") and peak_pct > 0:
                            st.caption(
                                f"Peak concurrent load of **{peak_pct:.1f}%** occurs on **{bandwidth_info['peak_date']}**."
                            )

                        if not emp_valid_for_submit:
                            if emp_status != "Active":
                                st.error(
                                    f"Only employees with status 'Active' can be assigned to projects. "
                                    f"This employee has status '{emp_status}'."
                                )
                            elif emp_hire_date is None:
                                st.error("This employee does not have a valid hire date.")
                            else:
                                st.error(
                                    f"Assignment Start Date ({assign_start_dt}) must be after "
                                    f"Employee Hire Date ({emp_hire_date})."
                                )

                        clashing_list = bandwidth_info["clashing_projects"]
                        if clashing_list:
                            already_on_selected = any(
                                int(a["project_id"]) == sel_pid for a in clashing_list
                            )
                            if already_on_selected:
                                st.warning(
                                    f"{bandwidth_info['employee_id']} already has an overlapping assignment on "
                                    f"**{sel_proj['project_code']} — {sel_proj['project_name']}**."
                                )
                            with st.expander("View Overlapping / Clashing Project Allocations", expanded=True):
                                st.dataframe(
                                    pd.DataFrame(clashing_list)[
                                        [
                                            "project_code",
                                            "project_name",
                                            "role_on_project",
                                            "allocation_pct",
                                            "start_date",
                                            "end_date",
                                            "overlap_start",
                                            "overlap_end",
                                        ]
                                    ],
                                    use_container_width=True,
                                    hide_index=True,
                                )

                        if available_pct <= 0:
                            st.error(
                                f"0% bandwidth available for {bandwidth_info['employee_id']} during {win_label}. "
                                "Pick dates after existing projects finish or reduce/remove overlapping load."
                            )
                except ValueError as exc:
                    st.error(str(exc))

            avail_int = int(bandwidth_info["available_pct"]) if bandwidth_info is not None else 100
            if avail_int >= 5:
                slider_max = min(100, avail_int)
                slider_default = min(50, slider_max)
            elif avail_int >= 1:
                slider_max = avail_int
                slider_default = avail_int
            else:
                slider_max = 100
                slider_default = 50

            win_sig = f"{assign_start_dt.isoformat()}_{assign_end_dt.isoformat() if assign_end_dt else 'OPEN'}"

            with st.form("assign_emp_form"):
                c1, c2 = st.columns(2)
                role_on_proj = c1.text_input("Role on Project", value="Contributor")
                step_val = 5 if (slider_max >= 10 and slider_max % 5 == 0) else 1
                min_val = 5 if (step_val == 5 and slider_max >= 5) else 1
                default_val = max(min_val, (slider_default // step_val) * step_val)

                if slider_max == min_val:
                    alloc_pct = int(
                        c2.number_input(
                            "Allocation %",
                            min_value=min_val,
                            max_value=slider_max,
                            value=min_val,
                            step=1,
                            key=f"assign_alloc_num_{normalized_emp_id}_{win_sig}_{slider_max}",
                        )
                    )
                else:
                    alloc_pct = c2.slider(
                        "Allocation %",
                        min_value=min_val,
                        max_value=slider_max,
                        value=min(default_val, slider_max),
                        step=step_val,
                        key=f"assign_alloc_slider_{normalized_emp_id}_{win_sig}_{slider_max}",
                    )

                is_active = c1.checkbox("Active Assignment", value=(avail_int > 0))

                if st.form_submit_button(
                    "Assign Employee",
                    type="primary",
                    disabled=not (emp_valid_for_submit and window_dates_valid),
                ):
                    try:
                        assignment = ProjectAssignment(
                            employee_id=normalized_emp_id,
                            project_id=sel_pid,
                            allocation_pct=float(alloc_pct),
                            start_date=assign_start_dt,
                            end_date=assign_end_dt,
                            role_on_project=role_on_proj,
                            is_active=is_active,
                        )
                        aid = mgr.assign_employee(assignment)
                        st.session_state["assign_flash_success"] = (
                            f"Assignment #{aid} saved successfully for {normalized_emp_id} "
                            f"({alloc_pct}% on {sel_proj['project_code']} from {assign_start_dt} to {assign_end_dt or 'Ongoing'})."
                        )
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Assignment rejected: {exc}")

            if "assign_flash_success" in st.session_state:
                st.success(st.session_state.pop("assign_flash_success"))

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

with tab_remove:
    st.subheader("Remove Employee from Project")
    projects = mgr.list_projects()
    if projects:
        project_labels = {
            f"{project['project_code']} — {project['project_name']}": project
            for project in projects
        }
        selected_project_label = st.selectbox(
            "Select Project",
            list(project_labels),
            key="remove_employee_project",
        )
        selected_project = project_labels[selected_project_label]
        selected_project_id = int(selected_project["project_id"])
        team = mgr.get_project_team(selected_project_id, limit=100)
        active_assignments = [row for row in team if bool(row["is_active"])]

        if active_assignments:
            assignments_by_id = {
                int(row["assignment_id"]): row for row in active_assignments
            }
            remove_assignment_id = st.selectbox(
                "Select an employee to remove",
                list(assignments_by_id),
                format_func=lambda aid: (
                    f"{assignments_by_id[aid]['employee_name']} "
                    f"({assignments_by_id[aid]['employee_id']}) — "
                    f"{float(assignments_by_id[aid]['allocation_pct']):.1f}%"
                ),
                key=f"remove_assignment_select_{selected_project_id}",
            )
            if st.button(
                "Remove Employee from Project",
                key=f"remove_assignment_button_{selected_project_id}",
            ):
                try:
                    mgr.deactivate_assignment(remove_assignment_id)
                    st.cache_data.clear()
                    st.session_state["remove_assignment_flash_success"] = (
                        f"{assignments_by_id[remove_assignment_id]['employee_name']} "
                        f"was removed from {selected_project_label}."
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not remove employee from project: {exc}")
        else:
            st.info("This project has no active employee assignments to remove.")
        if "remove_assignment_flash_success" in st.session_state:
            st.success(st.session_state.pop("remove_assignment_flash_success"))
    else:
        st.info("Create a project first before removing an employee assignment.")

with tab_bottle:
    st.subheader("Resource Bottlenecks & Staffing Health")

    st.markdown("**Under-Staffed Active Projects (< 5 Active Members)**")
    under = mgr.detect_understaffed_projects(min_members=5)
    if under:
        df_under = pd.DataFrame(under).rename(
            columns={
                "project_id": "Project ID",
                "project_code": "Project Code",
                "project_name": "Project Name",
                "department": "Department",
                "status": "Status",
                "active_members": "Active Members",
            }
        )
        st.dataframe(df_under, use_container_width=True, hide_index=True)
    else:
        st.success("All active projects meet minimum staffing levels.")

    st.divider()

    st.markdown("**Over-Allocated Employees (>100% Active)**")
    over = mgr.detect_over_allocated_employees()
    if over:
        df_over = pd.DataFrame(over).rename(
            columns={
                "employee_id": "Employee ID",
                "employee_name": "Employee Name",
                "active_projects": "Active Projects",
                "total_allocation_pct": "Total Allocation (%)",
            }
        )
        st.dataframe(df_over, use_container_width=True, hide_index=True)
    else:
        st.success("No over-allocated employees detected.")
render_footer()