"""Shared Streamlit header and footer components."""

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
        .eea-footer {
            border-top: 1px solid #e2e8f0;
            color: #64748b;
            font-size: 0.85rem;
            margin-top: 2.5rem;
            padding: 1rem 0 0.25rem;
            text-align: center;
        }
        .eea-footer strong {
            color: #334155;
        }
        </style>
        <div class="eea-navbar">
            <span class="eea-navbar-title">Enterprise Employee Analytics</span>
            <span class="eea-navbar-tag">Data Warehouse</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_footer() -> None:
    st.markdown(
        '<div class="eea-footer">Presented by <strong>Group 4</strong></div>',
        unsafe_allow_html=True,
    )
