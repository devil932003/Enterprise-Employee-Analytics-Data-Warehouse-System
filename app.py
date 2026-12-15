"""Enterprise Employee Analytics & Data Warehouse System — Main Streamlit Portal."""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.managers.analytics_manager import AnalyticsManager
from src.managers.project_manager import ProjectManager
from src.utils.streamlit_layout import (
    render_footer,
    render_kpi_card,
    render_kpi_styles,
    render_navbar,
)


@st.cache_resource
def get_db() -> DatabaseConnection:
    return DatabaseConnection()


@st.cache_data(ttl=60)
def load_overview_data() -> Dict[str, Any]:
    db = get_db()
    am = AnalyticsManager(db)
    pm = ProjectManager(db)

    kpis = am.get_executive_kpis()
    dept_perf = am.get_department_performance_comparison()
    attrition_rows = am.get_attrition_trends()

    dept_headcount: Dict[str, Dict[str, int]] = {}
    for row in attrition_rows:
        dept = str(row["department"])
        bucket = dept_headcount.setdefault(dept, {"total": 0, "exited": 0})
        bucket["total"] += int(row["total_employees"] or 0)
        bucket["exited"] += int(row["exited_employees"] or 0)

    perf_by_dept = {str(row["department"]): row for row in dept_perf}
    all_depts = sorted(set(dept_headcount) | set(perf_by_dept))

    dept_snapshot: List[Dict[str, Any]] = []
    for dept in all_depts:
        hc = dept_headcount.get(dept, {"total": 0, "exited": 0})
        total = hc["total"]
        exited = hc["exited"]
        attrition_pct = round((exited * 100.0 / total), 2) if total > 0 else 0.0
        perf = perf_by_dept.get(dept, {})
        dept_snapshot.append(
            {
                "Department": dept,
                "Headcount": total,
                "Attrition (%)": attrition_pct,
                "Avg Score": round(float(perf.get("avg_performance_score") or 0.0), 2),
                "Reviews": int(perf.get("total_reviews") or 0),
            }
        )

    understaffed = pm.detect_understaffed_projects(min_members=5)

    return {
        "kpis": kpis,
        "dept_snapshot": dept_snapshot,
        "understaffed_count": len(understaffed),
    }


def render_overview_page() -> None:
    st.set_page_config(
        page_title="Overview | Enterprise HR Analytics",
        page_icon="🏢",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    render_navbar()
    render_kpi_styles()

    head_col, refresh_col = st.columns([7, 1])
    with head_col:
        st.markdown('<div class="eea-section-label">Executive Snapshot</div>', unsafe_allow_html=True)
    with refresh_col:
        if st.button("Refresh", key="overview_refresh_btn", use_container_width=True):
            load_overview_data.clear()

    try:
        overview = load_overview_data()
        kpis = overview["kpis"]

        cards = [
            ("Total Employees", f"{kpis['total_employees']:,}", "Current workforce records", "#12304a"),
            ("Active Workforce", f"{kpis['active_employees']:,}", "Currently active staff", "#0f766e"),
            ("Attrition Rate", f"{kpis['attrition_rate']:.2f}%", "Historical exit ratio", "#b45309"),
            ("Avg Performance", f"{kpis['avg_performance_score']:.2f} / 5.00", "Overall review average", "#1e40af"),
            ("Average Salary", f"${kpis['avg_salary']:,.2f}", "Mean annual compensation", "#1d4e68"),
            ("Enterprise Projects", f"{kpis['num_projects']:,}", "Active & planned initiatives", "#0369a1"),
            ("Avg Allocation", f"{kpis['avg_allocation_pct']:.1f}%", "Active employee utilization", "#047857"),
            ("Total Reviews", f"{kpis['total_reviews']:,}", "Completed performance evaluations", "#4338ca"),
        ]

        for row_start in (0, 4):
            cols = st.columns(4)
            for col, (label, val, sub, accent) in zip(cols, cards[row_start : row_start + 4]):
                with col:
                    render_kpi_card(label=label, value=val, subtitle=sub, accent=accent)

        # Row 2: Quick Actions
        st.markdown('<div class="eea-section-label">Quick Actions</div>', unsafe_allow_html=True)
        qa_items = [
            (
                "Employee Management",
                "Onboard new hires, search staff, or record promotions and transfers.",
                "pages/1_Employee_Management.py",
                "Open Employees",
            ),
            (
                "Project Management",
                "Manage project portfolios, check bandwidth, and assign teams.",
                "pages/2_Project_Management.py",
                "Open Projects",
            ),
            (
                "Performance Reviews",
                "Submit project evaluations, view history, and update scores.",
                "pages/3_Performance_Reviews.py",
                "Open Reviews",
            ),
            (
                "Analytics Dashboard",
                "Explore performance trends, top performers, and turnover insights.",
                "pages/4_Analytics_Dashboard.py",
                "Open Analytics",
            ),
        ]
        qa_cols = st.columns(4)
        for col, (title, desc, target_page, btn_label) in zip(qa_cols, qa_items):
            with col:
                with st.container(border=True):
                    st.markdown(f'<div class="eea-chart-title">{title}</div>', unsafe_allow_html=True)
                    st.markdown(f'<div class="eea-chart-sub">{desc}</div>', unsafe_allow_html=True)
                    st.page_link(target_page, label=btn_label, use_container_width=True)

        # Row 3: Department Snapshot & Workforce Health Alerts
        snap_col, alert_col = st.columns(2)
        with snap_col:
            with st.container(border=True):
                st.markdown('<div class="eea-chart-title">Department Snapshot</div>', unsafe_allow_html=True)
                st.markdown(
                    '<div class="eea-chart-sub">Headcount, turnover, and review averages across departments</div>',
                    unsafe_allow_html=True,
                )
                if overview["dept_snapshot"]:
                    st.dataframe(
                        pd.DataFrame(overview["dept_snapshot"]),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("No department metrics available yet.")

        with alert_col:
            with st.container(border=True):
                st.markdown('<div class="eea-chart-title">Workforce Health & Alerts</div>', unsafe_allow_html=True)
                st.markdown(
                    '<div class="eea-chart-sub">Live staffing coverage and workforce activity checks</div>',
                    unsafe_allow_html=True,
                )
                total_emp = int(kpis["total_employees"])
                active_emp = int(kpis["active_employees"])
                active_pct = (active_emp * 100.0 / total_emp) if total_emp > 0 else 0.0
                st.info(
                    f"**Active Workforce Ratio:** {active_pct:.1f}% "
                    f"({active_emp:,} of {total_emp:,} employees currently active)"
                )

                under_cnt = int(overview["understaffed_count"])
                if under_cnt == 0:
                    st.success("**Project Staffing:** All active projects meet minimum staffing levels.")
                else:
                    st.warning(
                        f"**Under-Staffed Projects:** {under_cnt:,} active project(s) have fewer than 5 active members."
                    )

    except Exception as exc:
        st.warning(
            f"Database is not yet initialized or reachable ({exc}). "
            "Run `python -m scripts.run_etl --init-db` to initialize schemas and load data."
        )

    render_footer()


def main() -> None:
    pages = [
        st.Page(render_overview_page, title="Overview", default=True),
        st.Page("pages/1_Employee_Management.py", title="Employee Management"),
        st.Page("pages/2_Project_Management.py", title="Project Management"),
        st.Page("pages/3_Performance_Reviews.py", title="Performance Reviews"),
        st.Page("pages/4_Analytics_Dashboard.py", title="Analytics Dashboard"),
    ]
    pg = st.navigation(pages)
    pg.run()


if __name__ == "__main__":
    main()
