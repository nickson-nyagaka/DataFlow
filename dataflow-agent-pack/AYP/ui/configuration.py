"""AYP Module - System Configuration & Metadata Inspector."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parents[2])
if not sys.path or sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import streamlit as st  # noqa: E402

from AYP.config.models import load_ayp_config  # noqa: E402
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
        title="AYP Module Metadata & Rules Specification",
        subtitle="Inspect declarative sheet mappings, required column anchors, and clinical validation thresholds.",
        eyebrow="SYSTEM CONFIGURATION",
        badges=[
            ("⚙️ Declarative Config", "green"),
            ("📋 Schema Rules", "charcoal"),
        ],
    ),
    unsafe_allow_html=True,
)

cfg = load_ayp_config()

with section_container("sec_ayp_cfg_trackers"):
    st.subheader("1. Ingestion Trackers Specification")

    c1, c2 = st.columns(2)
    with c1:
        with card_container("card_cfg_int"):
            st.markdown("#### Integrated Tracker Specification")
            st.markdown(f"- **Sheet Name:** `{cfg.trackers.integrated_tracker.sheet_name}`")
            st.markdown(f"- **Header Row:** Row {cfg.trackers.integrated_tracker.header_row} (skiprows={cfg.trackers.integrated_tracker.skiprows})")
            st.markdown(f"- **Required Columns:** {len(cfg.trackers.integrated_tracker.required_columns)}")
            st.caption(", ".join(cfg.trackers.integrated_tracker.required_columns[:10]) + "...")

    with c2:
        with card_container("card_cfg_plhiv"):
            st.markdown("#### AYPLHIV Tracker Specification")
            st.markdown(f"- **Sheet Name:** `{cfg.trackers.ayplhiv_tracker.sheet_name}`")
            st.markdown(f"- **Header Row:** Row {cfg.trackers.ayplhiv_tracker.header_row} (skiprows={cfg.trackers.ayplhiv_tracker.skiprows})")
            st.markdown(f"- **Status:** Optional")
            st.markdown(f"- **Required Columns:** {len(cfg.trackers.ayplhiv_tracker.required_columns)}")
            st.caption(", ".join(cfg.trackers.ayplhiv_tracker.required_columns))

with section_container("sec_ayp_cfg_disagg"):
    st.subheader("2. Age Disaggregations Specification")
    st.markdown("Target age brackets configured for AGYW reporting:")
    for b in cfg.age_disaggregations.brackets:
        st.markdown(f"- **{b.label}:** Ages {b.min_age} to {b.max_age}")

from ui.powerbi_widgets import render_powerbi_integration_settings, render_powerbi_targets_section

render_powerbi_integration_settings("agyw")
render_powerbi_targets_section("AGYW", key_prefix="ayp_cfg")

st.markdown(footer_html(), unsafe_allow_html=True)
