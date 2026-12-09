"""AYP Module - About & System Specifications."""

from __future__ import annotations

import streamlit as st

from core.version import get_app_version_label, get_version_tag
from ui.theme import (
    card_container,
    footer_html,
    hero_html,
    inject_theme,
    section_container,
)

inject_theme()

ver_tag = get_version_tag()
ver_label = get_app_version_label()

st.markdown(
    hero_html(
        title=f"Adolescents & Young People Module ({ver_tag})",
        subtitle="Engineered for automated cleaning, clinical validation, and Global Fund reporting for Kenya AYP/AGYW cohorts.",
        eyebrow="ABOUT DATAFLOW AYP",
        badges=[
            (f"🏷️ Release {ver_tag}", "green"),
            ("🏥 Kenya Red Cross Society", "red"),
            ("🛡️ 100% Offline / Localhost", "green"),
            ("⚡ Python Vectorized", "charcoal"),
        ],
    ),
    unsafe_allow_html=True,
)

with section_container("sec_ayp_about_info"):
    st.markdown(f"""
    ### System Architecture & Compliance
    
    - **Application Version:** `{ver_label} (Git Tag: {ver_tag})`
    The **AYP Module** runs on a strictly isolated architecture within DATAFLOW:
    - **Standalone Processing Engine:** Independent from Key Population (KP) typologies.
    - **Dual Tracker Support:** Automated parsing and reconciliation of Integrated Trackers and AYPLHIV tracking workbooks.
    - **Full Specification Parity:** Reproduces exact flat summaries and pivoted AGYW multi-tier reports matching national reporting standards.
    - **Data Governance (D-035):** Client identifiers, names, and CCC numbers are masked in presentation views.
    """)

st.markdown(footer_html(), unsafe_allow_html=True)
