"""Enterprise Employee Analytics & Data Warehouse System — Main Streamlit Portal."""

from __future__ import annotations

import streamlit as st

from config.settings import get_settings
from src.database.db_manager import DatabaseConnection
from src.managers.analytics_manager import AnalyticsManager
from src.utils.streamlit_layout import render_footer, render_navbar

st.set_page_config(
    page_title="Enterprise HR Analytics & Data Warehouse",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def get_db() -> DatabaseConnection:
    return DatabaseConnection()


@st.cache_data(ttl=60)
def load_home_kpis() -> dict:
    mgr = AnalyticsManager(get_db())
    return mgr.get_executive_kpis()


def main() -> None:
    settings = get_settings()
    render_navbar()
    st.title("Enterprise Employee Analytics & Data Warehouse System")
    st.caption(
        "Centralized OLTP Operations, SCD Type 2 History Tracking, and Star Schema OLAP Analytics"
    )

    with st.sidebar:
        st.header("System Status")
        st.info(f"**Database Backend:** `{settings.db.backend.upper()}`")
        st.markdown(
            """
            **Navigation Modules**
            - **1. Employee Management** — Onboarding, Search, & SCD Type 2 Updates
            - **2. Project Management** — Portfolio, Allocations, & Bottlenecks
            - **3. Performance Reviews** — Evaluations & Duplicate Prevention
            - **4. Analytics Dashboard** — Star Schema Executive Insights
            """
        )

    try:
        kpis = load_home_kpis()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Employees", f"{kpis['total_employees']:,}")
        c2.metric("Active Workforce", f"{kpis['active_employees']:,}")
        c3.metric("Attrition Rate", f"{kpis['attrition_rate']:.2f}%")
        c4.metric("Avg Performance", f"{kpis['avg_performance_score']:.2f} / 5.00")

        c5, c6, c7, c8 = st.columns(4)
        c5.metric("Average Salary", f"${kpis['avg_salary']:,.2f}")
        c6.metric("Enterprise Projects", f"{kpis['num_projects']:,}")
        c7.metric("Avg Allocation", f"{kpis['avg_allocation_pct']:.1f}%")
        c8.metric("Total Reviews (DW)", f"{kpis['total_reviews']:,}")
    except Exception as exc:
        st.warning(
            f"Database is not yet initialized or reachable ({exc}). "
            "Run `python -m scripts.run_etl --init-db` to initialize schemas and load data."
        )

    st.subheader("Platform Architecture")
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(
            """
            **Operational Layer (OLTP)**
            - Normalized `Employees`, `Departments`, `JobRoles`, `Projects`, `EmployeeAssignments`, `PerformanceReviews`
            - Enforces referential integrity, unique business keys, and `<= 100%` project allocation limits
            - Parameterized SQL via OOP Manager classes and Singleton `DatabaseConnection`
            """
        )
    with col_b:
        st.markdown(
            """
            **Analytical Layer (Star Schema DW)**
            - `Fact_PerformanceReviews` (Grain: 1 row per employee review per project & period)
            - `Dim_Employee` with full **SCD Type 2** (`effective_start_date`, `effective_end_date`, `is_current`)
            - `Dim_Department`, `Dim_Project`, and `Dim_Employee` with surrogate keys
            """
        )
    render_footer()


if __name__ == "__main__":
    main()
