"""Shared Streamlit header, KPI card, and footer components."""

from html import escape

import streamlit as st


def render_navbar() -> None:
    st.markdown(
        """
        <style>
        .eea-navbar {
            align-items: center;
            background: linear-gradient(100deg, #12304a, #1d4e68);
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 0.7rem;
            box-shadow: 0 3px 12px rgba(15, 23, 42, 0.12);
            display: flex;
            justify-content: space-between;
            margin: 0 0 1.4rem;
            padding: 0.85rem 1.2rem;
        }
        .eea-navbar-title {
            color: #f8fafc;
            font-size: 1.15rem;
            font-weight: 700;
            letter-spacing: 0.01em;
        }
        .eea-navbar-tag {
            border: 1px solid rgba(255, 255, 255, 0.3);
            border-radius: 999px;
            color: #dbeafe;
            font-size: 0.72rem;
            letter-spacing: 0.08em;
            padding: 0.25rem 0.65rem;
            text-transform: uppercase;
        }
        </style>
        <div class="eea-navbar">
            <span class="eea-navbar-title">Enterprise Employee Analytics</span>
            <span class="eea-navbar-tag">Workforce Analytics</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_styles() -> None:
    st.markdown(
        """
        <style>
        .eea-section-label {
            color: #475569;
            font-size: 0.78rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            margin: 0.25rem 0 0.85rem;
            text-transform: uppercase;
        }
        .eea-kpi-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 0.75rem;
            border-top: 3px solid var(--eea-accent, #1d4e68);
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
            margin-bottom: 1rem;
            padding: 1.05rem 1.15rem;
            transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        .eea-kpi-card:hover {
            box-shadow: 0 6px 18px rgba(15, 23, 42, 0.09);
            transform: translateY(-2px);
        }
        .eea-kpi-label {
            color: #64748b;
            font-size: 0.78rem;
            font-weight: 600;
            letter-spacing: 0.04em;
            margin-bottom: 0.45rem;
            text-transform: uppercase;
        }
        .eea-kpi-value {
            color: #0f172a;
            font-size: 1.75rem;
            font-weight: 700;
            line-height: 1.2;
        }
        .eea-kpi-sub {
            color: #64748b;
            font-size: 0.76rem;
            margin-top: 0.35rem;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: #ffffff;
            border: 1px solid #e2e8f0 !important;
            border-radius: 0.75rem !important;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
            padding: 0.35rem 0.45rem;
        }
        .eea-chart-title {
            color: #0f172a;
            font-size: 1.05rem;
            font-weight: 700;
            margin: 0.1rem 0 0.2rem;
        }
        .eea-chart-sub {
            color: #64748b;
            font-size: 0.8rem;
            margin-bottom: 0.65rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    subtitle: str = "",
    accent: str = "#1d4e68",
) -> None:
    sub_html = f'<div class="eea-kpi-sub">{escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f"""
        <div class="eea-kpi-card" style="--eea-accent: {escape(accent)};">
            <div class="eea-kpi-label">{escape(label)}</div>
            <div class="eea-kpi-value">{escape(value)}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_footer() -> None:
    """Footer intentionally left empty."""
    return None
