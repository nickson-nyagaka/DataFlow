"""AYP Module - About & System Specifications."""

from __future__ import annotations

import streamlit as st

from ui.theme import (
    card_container,
    footer_html,
    hero_html,
    inject_theme,
    section_container,
)

inject_theme()

st.markdown(
    hero_html(
        title="Adolescents & Young People Module",
        subtitle="Engineered for automated cleaning, clinical validation, and Global Fund reporting for Kenya AYP/AGYW cohorts.",
        eyebrow="ABOUT DATAFLOW AYP",
        badges=[
            ("🏥 Kenya Red Cross Society", "red"),
            ("🛡️ 100% Offline / Localhost", "green"),
            ("⚡ Python Vectorized", "charcoal"),
        ],
    ),
    unsafe_allow_html=True,
)

with section_container("sec_ayp_about_info"):
    st.markdown("""
    ### System Architecture & Compliance
    
    The **AYP Module** runs on a strictly isolated architecture within DATAFLOW:
    - **Standalone Processing Engine:** Independent from Key Population (KP) typologies.
    - **Dual Tracker Support:** Automated parsing and reconciliation of Integrated Trackers and AYPLHIV tracking workbooks.
    - **Full Specification Parity:** Reproduces exact flat summaries and pivoted AGYW multi-tier reports matching national reporting standards.
    - **Data Governance (D-035):** Client identifiers, names, and CCC numbers are masked in presentation views.
    """)

st.markdown(footer_html(), unsafe_allow_html=True)
