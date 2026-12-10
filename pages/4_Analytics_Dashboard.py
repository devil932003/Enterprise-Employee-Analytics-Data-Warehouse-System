"""Page 4: Executive Analytics Dashboard connected to the Star Schema Data Warehouse."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.managers.analytics_manager import AnalyticsManager
from src.managers.project_manager import ProjectManager

st.set_page_config(page_title="Analytics Dashboard", page_icon="📊", layout="wide")
st.title("Executive HR & Performance Analytics Dashboard")
st.caption("Powered by Star Schema SQL Aggregations (`Fact_PerformanceReviews` + SCD Type 2 `Dim_Employee`)")


@st.cache_resource
def get_analytics_mgr() -> AnalyticsManager:
    return AnalyticsManager(DatabaseConnection())


@st.cache_data(ttl=120)
def fetch_dashboard_data(dept: str, proj: str, start_yr: int, end_yr: int) -> dict:
    am = get_analytics_mgr()
    return {
        "kpis": am.get_executive_kpis(department=dept),
        "yoy": am.get_yoy_performance_trends(department=dept, project_name=proj),
        "dept_comp": am.get_department_performance_comparison(start_year=start_yr, end_year=end_yr),
        "top_perf": am.get_top_performers_by_department(department=dept, top_n=5),
        "salary_dist": am.get_salary_distribution_buckets(department=dept),
        "attrition": am.get_attrition_trends(department=dept),
        "bottlenecks": am.get_project_allocation_bottlenecks(limit=15),
        "headcount": am.get_department_headcount(),
    }


with st.sidebar:
    st.header("Dashboard Filters")
    dept_filter = st.selectbox("Department", ["All", "Research & Development", "Sales", "Human Resources"])
    projects = ProjectManager(DatabaseConnection()).list_projects()
    proj_names = ["All"] + [p["project_name"] for p in projects]
    proj_filter = st.selectbox("Project", proj_names)
    year_range = st.slider("Review Year Range", min_value=2020, max_value=2026, value=(2023, 2026))
    emp_lookup = st.text_input("Employee History Lookup", value="EMP-000001")
    refresh_dashboard = st.button("Refresh dashboard")

if refresh_dashboard:
    fetch_dashboard_data.clear()

data = fetch_dashboard_data(dept_filter, proj_filter, year_range[0], year_range[1])
kpis = data["kpis"]

# KPI Cards
k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Employees", f"{kpis['total_employees']:,}")
k2.metric("Active Employees", f"{kpis['active_employees']:,}")
k3.metric("Attrition Rate", f"{kpis['attrition_rate']:.2f}%")
k4.metric("Avg Performance Score", f"{kpis['avg_performance_score']:.2f}")

k5, k6, k7 = st.columns(3)
k5.metric("Average Annual Salary", f"${kpis['avg_salary']:,.2f}")
k6.metric("Active & Planned Projects", f"{kpis['num_projects']:,}")
k7.metric("Avg Employee Allocation", f"{kpis['avg_allocation_pct']:.1f}%")

# Row 1: YoY Performance Trends & Department Performance Comparison
r1c1, r1c2 = st.columns(2)
with r1c1:
    st.subheader("1. Year-over-Year Performance Trends")
    if data["yoy"]:
        fig_yoy = px.line(
            pd.DataFrame(data["yoy"]),
            x="year",
            y="avg_score",
            color="department",
            markers=True,
            labels={"year": "Year", "avg_score": "Avg Performance Score", "department": "Department"},
        )
        st.plotly_chart(fig_yoy, use_container_width=True)
    else:
        st.info("No YoY review data for selected filters.")

with r1c2:
    st.subheader("2. Department Performance Comparison")
    if data["dept_comp"]:
        fig_dept = px.bar(
            pd.DataFrame(data["dept_comp"]),
            x="department",
            y="avg_performance_score",
            color="avg_productivity_index",
            text="avg_performance_score",
            labels={"department": "Department", "avg_performance_score": "Avg Score"},
        )
        st.plotly_chart(fig_dept, use_container_width=True)

# Row 2: Top Performers (DENSE_RANK) & Salary Distribution
r2c1, r2c2 = st.columns(2)
with r2c1:
    st.subheader("3. Top Performers by Department (DENSE_RANK)")
    if data["top_perf"]:
        df_top = pd.DataFrame(data["top_perf"])
        st.dataframe(df_top, use_container_width=True, hide_index=True)

with r2c2:
    st.subheader("4. Salary Band Distribution")
    if data["salary_dist"]:
        fig_sal = px.bar(
            pd.DataFrame(data["salary_dist"]),
            x="salary_band",
            y="employee_count",
            color="department",
            barmode="group",
            labels={"salary_band": "Salary Band", "employee_count": "Employees"},
        )
        st.plotly_chart(fig_sal, use_container_width=True)

# Row 3: Attrition Trends & Project Allocation Bottlenecks
r3c1, r3c2 = st.columns(2)
with r3c1:
    st.subheader("5. Attrition Rate by Department & Job Level")
    if data["attrition"]:
        fig_att = px.bar(
            pd.DataFrame(data["attrition"]),
            x="job_level",
            y="attrition_rate_pct",
            color="department",
            barmode="group",
            labels={"job_level": "Job Level", "attrition_rate_pct": "Attrition Rate (%)"},
        )
        st.plotly_chart(fig_att, use_container_width=True)

with r3c2:
    st.subheader("6. Project Allocation & Staffing (Top 15 FTE)")
    if data["bottlenecks"]:
        fig_proj = px.bar(
            pd.DataFrame(data["bottlenecks"]),
            x="total_fte",
            y="project_name",
            color="department",
            orientation="h",
            labels={"total_fte": "Total FTE", "project_name": "Project"},
        )
        st.plotly_chart(fig_proj, use_container_width=True)

# Row 4: Employee Performance History & Department Headcount
r4c1, r4c2 = st.columns(2)
with r4c1:
    st.subheader(f"7. Employee Performance History ({emp_lookup})")
    if emp_lookup:
        emp_hist = get_analytics_mgr().get_employee_performance_history(emp_lookup.strip().upper())
        if emp_hist:
            fig_eh = px.line(
                pd.DataFrame(emp_hist),
                x="review_date",
                y="performance_score",
                markers=True,
                hover_data=["project_name", "job_role", "salary"],
                labels={"review_date": "Review Date", "performance_score": "Score"},
            )
            st.plotly_chart(fig_eh, use_container_width=True)
        else:
            st.info(f"No warehouse review history found for {emp_lookup}.")

with r4c2:
    st.subheader("8. Department Headcount (Active vs Exited)")
    if data["headcount"]:
        df_hc = pd.DataFrame(data["headcount"])
        fig_hc = px.bar(
            df_hc,
            x="department",
            y=["active_count", "exited_count"],
            barmode="stack",
            labels={"value": "Employees", "department": "Department", "variable": "Status"},
        )
        st.plotly_chart(fig_hc, use_container_width=True)
