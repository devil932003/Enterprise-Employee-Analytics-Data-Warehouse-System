"""Page 4: Executive Analytics Dashboard connected to the Star Schema Data Warehouse."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from src.database.db_manager import DatabaseConnection
from src.managers.analytics_manager import AnalyticsManager
from src.utils.streamlit_layout import (
    render_footer,
    render_kpi_card,
    render_kpi_styles,
    render_navbar,
)

st.set_page_config(page_title="Analytics Dashboard", page_icon="📊", layout="wide")
render_navbar()
render_kpi_styles()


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


def _apply_chart_theme(fig) -> None:
    fig.update_layout(
        margin=dict(t=16, r=16, b=16, l=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(248,250,252,0.6)",
        hoverlabel=dict(
            bgcolor="#0f172a",
            bordercolor="#1e293b",
            font_color="#f8fafc",
            font_size=13,
        ),
        font=dict(color="#334155"),
    )


head_col, btn_col = st.columns([6, 1])
with head_col:
    st.markdown('<div class="eea-section-label">Key Workforce Metrics</div>', unsafe_allow_html=True)
with btn_col:
    if st.button("Refresh dashboard", use_container_width=True):
        st.cache_data.clear()

data = fetch_dashboard_data()
kpis = data["kpis"]
cards = [
    ("Total Employees", f"{kpis['total_employees']:,}", "Workforce headcount", "#12304a"),
    ("Active Employees", f"{kpis['active_employees']:,}", "Currently employed staff", "#0f766e"),
    ("Attrition Rate", f"{kpis['attrition_rate']:.2f}%", "Historical exit ratio", "#b45309"),
    ("Avg Performance Score", f"{kpis['avg_performance_score']:.2f} / 5.00", "Mean review score", "#1e40af"),
    ("Average Annual Salary", f"${kpis['avg_salary']:,.2f}", "Mean annual compensation", "#1d4e68"),
    ("Active & Planned Projects", f"{kpis['num_projects']:,}", "Open initiatives", "#0369a1"),
    ("Avg Employee Allocation", f"{kpis['avg_allocation_pct']:.1f}%", "Current utilization", "#047857"),
    ("Total Reviews", f"{kpis['total_reviews']:,}", "Evaluations recorded", "#4338ca"),
]

for row_start in (0, 4):
    cols = st.columns(4)
    for col, (label, val, sub, accent) in zip(cols, cards[row_start : row_start + 4]):
        with col:
            render_kpi_card(label=label, value=val, subtitle=sub, accent=accent)

# Row 1: YoY Performance Trends & Department Performance Comparison
r1c1, r1c2 = st.columns(2)
with r1c1:
    with st.container(border=True):
        st.markdown('<div class="eea-chart-title">1. Year-over-Year Performance Trends</div>', unsafe_allow_html=True)
        st.markdown('<div class="eea-chart-sub">Average performance score progression across departments</div>', unsafe_allow_html=True)
        if data["yoy"]:
            df_yoy = pd.DataFrame(data["yoy"])
            fig_yoy = px.line(
                df_yoy,
                x="year",
                y="avg_score",
                color="department",
                markers=True,
                custom_data=["avg_productivity", "review_count"],
                labels={"year": "Year", "avg_score": "Avg Performance Score", "department": "Department"},
            )
            fig_yoy.update_traces(
                hovertemplate=(
                    "<b>%{fullData.name}</b><br>"
                    "Year: %{x}<br>"
                    "Avg Score: <b>%{y:.2f} / 5.00</b><br>"
                    "Avg Productivity: %{customdata[0]:.1f}%<br>"
                    "Reviews: %{customdata[1]:,}<extra></extra>"
                )
            )
            fig_yoy.update_xaxes(dtick=1, tickformat="d")
            _apply_chart_theme(fig_yoy)
            st.plotly_chart(fig_yoy, use_container_width=True)
        else:
            st.info("No YoY review data available.")

with r1c2:
    with st.container(border=True):
        st.markdown('<div class="eea-chart-title">2. Department Performance Comparison</div>', unsafe_allow_html=True)
        st.markdown('<div class="eea-chart-sub">Average score and productivity across departments</div>', unsafe_allow_html=True)
        if data["dept_comp"]:
            df_dept = pd.DataFrame(data["dept_comp"])
            fig_dept = px.bar(
                df_dept,
                x="department",
                y="avg_performance_score",
                color="avg_productivity_index",
                text="avg_performance_score",
                custom_data=["avg_productivity_index", "total_reviews"],
                labels={
                    "department": "Department",
                    "avg_performance_score": "Avg Score",
                    "avg_productivity_index": "Avg Productivity (%)",
                },
            )
            fig_dept.update_traces(
                hovertemplate=(
                    "<b>%{x}</b><br>"
                    "Avg Score: <b>%{y:.2f} / 5.00</b><br>"
                    "Avg Productivity: %{customdata[0]:.1f}%<br>"
                    "Total Reviews: %{customdata[1]:,}<extra></extra>"
                )
            )
            _apply_chart_theme(fig_dept)
            st.plotly_chart(fig_dept, use_container_width=True)
        else:
            st.info("No department performance data available.")

# Row 2: Top Performers & Attrition Rate
r2c1, r2c2 = st.columns(2)
with r2c1:
    with st.container(border=True):
        st.markdown('<div class="eea-chart-title">3. Top Performers by Department</div>', unsafe_allow_html=True)
        st.markdown('<div class="eea-chart-sub">Highest-rated active employees within each department</div>', unsafe_allow_html=True)
        if data["top_perf"]:
            df_top = pd.DataFrame(data["top_perf"]).rename(
                columns={
                    "department": "Department",
                    "dept_rank": "Rank",
                    "employee_id": "Employee ID",
                    "employee_name": "Employee Name",
                    "job_role": "Job Role",
                    "avg_score": "Avg Score",
                    "avg_productivity": "Avg Productivity (%)",
                    "review_count": "Reviews",
                }
            )
            st.dataframe(df_top, use_container_width=True, hide_index=True)
        else:
            st.info("No top performer data available.")

with r2c2:
    with st.container(border=True):
        st.markdown('<div class="eea-chart-title">4. Attrition Rate by Department & Job Level</div>', unsafe_allow_html=True)
        st.markdown('<div class="eea-chart-sub">Workforce turnover breakdown across seniority levels</div>', unsafe_allow_html=True)
        if data["attrition"]:
            df_att = pd.DataFrame(data["attrition"])
            fig_att = px.bar(
                df_att,
                x="job_level",
                y="attrition_rate_pct",
                color="department",
                barmode="group",
                custom_data=["exited_employees", "total_employees"],
                labels={
                    "job_level": "Job Level",
                    "attrition_rate_pct": "Attrition Rate (%)",
                    "department": "Department",
                },
            )
            fig_att.update_traces(
                hovertemplate=(
                    "<b>%{fullData.name} — Level %{x}</b><br>"
                    "Attrition Rate: <b>%{y:.2f}%</b><br>"
                    "Exited: %{customdata[0]:,} / %{customdata[1]:,} employees<extra></extra>"
                )
            )
            fig_att.update_xaxes(dtick=1, tickformat="d")
            _apply_chart_theme(fig_att)
            st.plotly_chart(fig_att, use_container_width=True)
        else:
            st.info("No attrition data available.")

render_footer()
