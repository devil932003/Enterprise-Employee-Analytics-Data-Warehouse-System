"""Page 3: Performance Reviews Submission, Validation, and History."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

import pandas as pd
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.entities.review import PerformanceReview
from src.managers.employee_manager import EmployeeManager
from src.managers.project_manager import ProjectManager
from src.managers.review_manager import ReviewManager
from src.utils.review_periods import format_review_period, review_period_for_date
from src.utils.validators import validate_employee_id
from src.utils.streamlit_layout import render_footer, render_navbar

st.set_page_config(page_title="Performance Reviews", page_icon="⭐", layout="wide")
render_navbar()
st.title("Performance Review Management")

db = DatabaseConnection()
emp_mgr = EmployeeManager(db)
rev_mgr = ReviewManager(db)
proj_mgr = ProjectManager(db)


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


tab_sub, tab_hist, tab_edit, tab_recent = st.tabs(
    ["Submit Review", "Employee Review History", "Edit Review", "Recent Reviews"]
)

with tab_sub:
    st.subheader("Submit Performance Review")

    sel_col1, sel_col2 = st.columns(2)
    raw_emp_id = sel_col1.text_input(
        "Employee ID*",
        placeholder="Enter Employee ID (e.g. EMP-000001)",
        key="submit_review_emp_id",
    )
    normalized_emp_id = raw_emp_id.strip().upper()

    # Clear previously selected project whenever Employee ID changes
    if normalized_emp_id != st.session_state.get("prev_submit_review_emp_id"):
        st.session_state["prev_submit_review_emp_id"] = normalized_emp_id
        st.session_state.pop("submit_review_project_select", None)

    proj_map: Dict[str, Dict[str, Any]] = {}
    selected_proj_label = None
    can_submit = False

    if not normalized_emp_id:
        sel_col2.selectbox(
            "Project*",
            ["Select an Employee ID first"],
            disabled=True,
            key="submit_review_project_disabled_empty",
        )
        st.info("Enter an Employee ID to load the projects assigned to that employee.")
    else:
        try:
            validated_emp_id = validate_employee_id(normalized_emp_id)
            employee_record = emp_mgr.get_employee(validated_emp_id)
            if not employee_record:
                sel_col2.selectbox(
                    "Project*",
                    ["Employee not found"],
                    disabled=True,
                    key="submit_review_project_disabled_missing",
                )
                st.error(f"Employee '{validated_emp_id}' does not exist.")
            elif employee_record["status"] != "Active":
                sel_col2.selectbox(
                    "Project*",
                    [f"Employee status: {employee_record['status']}"],
                    disabled=True,
                    key="submit_review_project_disabled_inactive",
                )
                st.error(
                    f"Only employees with status 'Active' can be reviewed. "
                    f"This employee has status '{employee_record['status']}'."
                )
            else:
                assigned_projects = proj_mgr.get_employee_assigned_projects(validated_emp_id)
                if not assigned_projects:
                    sel_col2.selectbox(
                        "Project*",
                        ["No assigned projects"],
                        disabled=True,
                        key="submit_review_project_disabled_none",
                    )
                    st.warning("No projects are currently assigned to this employee.")
                else:
                    proj_map = {
                        f"{p['project_code']} — {p['project_name']} ({float(p['allocation_pct']):.0f}%)": p
                        for p in assigned_projects
                    }
                    selected_proj_label = sel_col2.selectbox(
                        "Project*",
                        list(proj_map.keys()),
                        key="submit_review_project_select",
                    )
                    can_submit = selected_proj_label in proj_map
        except ValueError as exc:
            sel_col2.selectbox(
                "Project*",
                ["Invalid Employee ID"],
                disabled=True,
                key="submit_review_project_disabled_invalid",
            )
            st.warning(str(exc))

    sel_proj_info = proj_map.get(selected_proj_label) if selected_proj_label else None
    sub_proj_start = _parse_date(sel_proj_info.get("start_date")) if sel_proj_info else None
    if sel_proj_info and sub_proj_start is not None:
        st.caption(
            f"Project Start Date: **{sub_proj_start.isoformat()}**. "
            "The review date must also fall within the employee's assignment dates."
        )

    with st.form("submit_review_form"):
        c1, c2, c3 = st.columns(3)
        score = c2.slider("Performance Score (1.00 - 5.00)", min_value=1.0, max_value=5.0, value=4.0, step=0.05)
        rating = c3.selectbox("Overall Rating (1-5)", [1, 2, 3, 4, 5], index=3)
        prod_idx = c1.slider("Productivity Index (0 - 100)", min_value=0.0, max_value=100.0, value=85.0, step=1.0)

        if sel_proj_info and sub_proj_start is not None:
            sel_pid = int(sel_proj_info["project_id"])
            default_sub_date = _clamp_date(date.today(), sub_proj_start, None)
            rev_date = c2.date_input(
                "Review Date",
                value=default_sub_date,
                min_value=sub_proj_start,
                key=f"submit_review_date_{sel_pid}",
            )
        else:
            rev_date = c2.date_input(
                "Review Date",
                value=date.today(),
                disabled=not can_submit,
                key="submit_review_date_default",
            )

        period = review_period_for_date(rev_date)
        c3.caption(f"Review Period: **{format_review_period(period)}**")

        comments = st.text_area("Reviewer Comments", placeholder="Key achievements and areas for growth...")

        if st.form_submit_button("Submit Review", type="primary", disabled=not can_submit):
            if not can_submit or selected_proj_label not in proj_map or sel_proj_info is None:
                st.error("Please select a valid Employee ID with an assigned project before submitting.")
            elif sub_proj_start is not None and rev_date < sub_proj_start:
                st.error(
                    f"Review Date ({rev_date}) cannot be earlier than "
                    f"Project Start Date ({sub_proj_start})."
                )
            else:
                try:
                    rev = PerformanceReview(
                        employee_id=normalized_emp_id,
                        project_id=int(sel_proj_info["project_id"]),
                        review_date=rev_date,
                        review_period=period,
                        performance_score=float(score),
                        rating=int(rating),
                        productivity_index=float(prod_idx),
                        reviewer_comments=comments,
                    )
                    rid = rev_mgr.submit_review(rev)
                    st.cache_data.clear()
                    st.success(f"Review #{rid} submitted ({rev.performance_tier}).")
                except Exception as exc:
                    st.error(f"Review submission failed: {exc}")

with tab_hist:
    st.subheader("Employee Review History")
    lookup = st.text_input("Employee ID", value="EMP-000001", key="rev_hist_emp")
    if lookup:
        try:
            hist = rev_mgr.get_employee_reviews(lookup)
            if hist:
                st.dataframe(pd.DataFrame(hist), use_container_width=True, hide_index=True)
            else:
                st.info("No reviews recorded for this employee.")
        except Exception as exc:
            st.error(str(exc))

with tab_edit:
    st.subheader("Edit Performance Review")
    editable_reviews = rev_mgr.get_recent_reviews(limit=100)
    if editable_reviews:
        reviews_by_id = {int(row["review_id"]): row for row in editable_reviews}
        selected_review_id = st.selectbox(
            "Select a review",
            list(reviews_by_id),
            format_func=lambda review_id: (
                f"#{review_id} — {reviews_by_id[review_id]['employee_id']} — "
                f"{reviews_by_id[review_id]['project_name']} — "
                f"{reviews_by_id[review_id]['review_period']}"
            ),
        )
        selected_review = reviews_by_id[selected_review_id]
        orig_rev_date = _parse_date(selected_review.get("review_date")) or date.today()
        edit_proj_start = _parse_date(selected_review.get("project_start_date"))

        if edit_proj_start is not None:
            st.caption(
                f"Earliest Review Date: **{edit_proj_start.isoformat()}**. "
                "Reviews may be entered after project completion."
            )
            default_edit_date = _clamp_date(orig_rev_date, edit_proj_start, None)
        else:
            default_edit_date = orig_rev_date

        with st.form("edit_review_form"):
            c1, c2, c3 = st.columns(3)
            review_score = c1.slider(
                "Performance Score (1.00 - 5.00)",
                min_value=1.0,
                max_value=5.0,
                value=float(selected_review["performance_score"]),
                step=0.05,
            )
            review_rating = c2.selectbox(
                "Overall Rating (1-5)",
                [1, 2, 3, 4, 5],
                index=int(selected_review["rating"]) - 1,
            )
            review_productivity = c3.slider(
                "Productivity Index (0 - 100)",
                min_value=0.0,
                max_value=100.0,
                value=float(selected_review["productivity_index"]),
                step=0.05,
            )
            if edit_proj_start is not None:
                review_date = c1.date_input(
                    "Review Date",
                    value=default_edit_date,
                    min_value=edit_proj_start,
                    key=f"edit_review_date_{selected_review_id}",
                )
            else:
                review_date = c1.date_input(
                    "Review Date",
                    value=default_edit_date,
                    key=f"edit_review_date_{selected_review_id}",
                )
            review_period = review_period_for_date(review_date)
            c2.caption(f"Review Period: **{format_review_period(review_period)}**")
            comments = st.text_area(
                "Reviewer Comments",
                value=selected_review["reviewer_comments"] or "",
            )

            if st.form_submit_button("Save Changes", type="primary"):
                if edit_proj_start is not None and review_date < edit_proj_start:
                    st.error(
                        f"Review Date ({review_date}) cannot be earlier than "
                        f"Project Start Date ({edit_proj_start})."
                    )
                else:
                    try:
                        updated_review = PerformanceReview(
                            employee_id=selected_review["employee_id"],
                            project_id=int(selected_review["project_id"]),
                            review_date=review_date,
                            review_period=review_period,
                            performance_score=float(review_score),
                            rating=int(review_rating),
                            productivity_index=float(review_productivity),
                            reviewer_comments=comments,
                            review_id=selected_review_id,
                        )
                        rev_mgr.update_review(updated_review)
                        st.cache_data.clear()
                        st.success(f"Review #{selected_review_id} updated.")
                    except Exception as exc:
                        st.error(f"Review update failed: {exc}")
    else:
        st.info("No reviews available to edit.")

with tab_recent:
    st.subheader("Latest 100 Performance Reviews")
    recent = rev_mgr.get_recent_reviews(limit=100)
    if recent:
        st.dataframe(pd.DataFrame(recent), use_container_width=True, hide_index=True)
    else:
        st.info("No reviews available.")
render_footer()