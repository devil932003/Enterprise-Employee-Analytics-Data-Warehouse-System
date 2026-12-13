"""Page 4: Executive Analytics Dashboard connected to the Star Schema Data Warehouse."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.managers.analytics_manager import AnalyticsManager
from src.utils.streamlit_layout import render_footer, render_navbar

st.set_page_config(page_title="Analytics Dashboard", page_icon="📊", layout="wide")
render_navbar()
st.title("Executive HR & Performance Analytics Dashboard")
st.caption("Powered by Star Schema SQL Aggregations (`Fact_PerformanceReviews` + SCD Type 2 `Dim_Employee`)")


@st.cache_resource
def get_analytics_mgr() -> AnalyticsManager:
    return AnalyticsManager(DatabaseConnection())


@st.cache_data(ttl=120)
def fetch_dashboard_data() -> dict:
    am = get_analytics_mgr()
    return {
        "kpis": am.get_executive_kpis(),
        "yoy": am.get_yoy_performance_trends(),
        "dept_comp": am.get_department_performance_comparison(),
        "top_perf": am.get_top_performers_by_department(top_n=5),
        "attrition": am.get_attrition_trends(),
    }


if st.button("Refresh dashboard"):
    fetch_dashboard_data.clear()

data = fetch_dashboard_data()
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
        st.info("No YoY review data available.")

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

# Row 2: Top Performers (DENSE_RANK) & Attrition Rate
r2c1, r2c2 = st.columns(2)
with r2c1:
    st.subheader("3. Top Performers by Department (DENSE_RANK)")
    if data["top_perf"]:
        df_top = pd.DataFrame(data["top_perf"])
        st.dataframe(df_top, use_container_width=True, hide_index=True)

with r2c2:
    st.subheader("4. Attrition Rate by Department & Job Level")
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
render_footer()