"""AYP Module - Stage 4: Executive Performance Dashboard."""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from AYP.ui.session import (
    ayp_advance_workflow_stage,
    ayp_render_access_guard,
)
from analytics.visualizations.theme import apply_chart_theme
from core.theme_tokens import (
    CHARCOAL_600,
    CHARCOAL_700,
    CHARCOAL_800,
    CHART_COLOR_1,
    CHART_COLOR_4,
    CHART_COLOR_5,
    CHART_COLOR_7,
    CHART_COLOR_12,
    GREEN_600,
    GREEN_700,
    GREEN_800,
    GREEN_900,
    PLOTLY_FONT_FAMILY,
    RED_600,
    RED_700,
    ROSE_400,
    WHITE,
    get_metric_color,
)
from core.workflow_manager import WorkflowStage
from ui.theme import (
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    section_container,
)

kpi_accents = metric_card_accent_css(
    "sec_ayp_dash_kpis",
    [RED_600, CHARCOAL_600, GREEN_600, ROSE_400],
)
inject_theme(extra_css=kpi_accents)

if not ayp_render_access_guard("Dashboard"):
    st.stop()

res = st.session_state.get("ayp_pipeline_result")
if res is None:
    st.warning("No active AYP pipeline result found. Please complete processing first.")
    st.stop()

da = res.display_analytics
df_clean = res.cleaned_int_tracker

st.markdown(
    hero_html(
        title="AGYW Module Performance & Cascades",
        subtitle="Cross-sectional monitoring of Defined Package coverage, HTS cascade, PrEP uptake, and viral suppression.",
        eyebrow="EXECUTIVE PERFORMANCE DASHBOARD",
        badges=[
            (f"👥 Cohort: {da['total_cohort']:,}", "green"),
            (f"📦 Defined Package: {da['defined_package']:,}", "charcoal"),
            (f"💊 PrEP: {da['prep_initiated']:,}", "red"),
        ],
    ),
    unsafe_allow_html=True,
)

# 1. Executive KPI Scorecard
with section_container("sec_ayp_dash_kpis"):
    st.subheader("1. Program Overview KPIs")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Cohort Enrolled", f"{da['total_cohort']:,}")
    dp_pct = (da["defined_package"] / da["total_cohort"] * 100) if da["total_cohort"] > 0 else 0
    m2.metric("Defined Package Reached", f"{da['defined_package']:,}", f"{dp_pct:.1f}%")
    hts_pct = (da["hts_tested"] / da["total_cohort"] * 100) if da["total_cohort"] > 0 else 0
    m3.metric("HIV Testing (HTS)", f"{da['hts_tested']:,}", f"{hts_pct:.1f}%")
    prep_pct = (da["prep_initiated"] / da["total_cohort"] * 100) if da["total_cohort"] > 0 else 0
    m4.metric("PrEP Initiated / Refilled", f"{da['prep_initiated']:,}", f"{prep_pct:.1f}%")

# 2. Care & Treatment and PrEP Cascades
with section_container("sec_ayp_dash_cascades"):
    st.subheader("2. Cascade Analytics")
    c1, c2 = st.columns(2)

    with c1:
        with card_container("card_care_cascade"):
            st.markdown("#### 🩺 Care & Treatment Cascade")
            if da["active_plhiv"] > 0:
                # Use PLHIV ON ART (from AYPLHIV tracker), not the Integrated Tracker one
                plhiv_art_count = da.get("plhiv_on_art")
                if plhiv_art_count is None:
                    if res.cleaned_ayplhiv is not None and "ONART" in res.cleaned_ayplhiv.columns:
                        plhiv_art_count = int(res.cleaned_ayplhiv["ONART"].sum())
                    else:
                        plhiv_art_count = da.get("on_art", 0)

                stages = ["Active PLHIV", "On ART", "Virally Suppressed"]
                vals = [da["active_plhiv"], plhiv_art_count, da["suppressed"]]
                fig_art = go.Figure(go.Bar(
                    x=stages,
                    y=vals,
                    text=[f"<b>{v:,}</b>" for v in vals],
                    textposition="outside",
                    cliponaxis=False,
                    textfont=dict(size=12, color=CHARCOAL_800, family=PLOTLY_FONT_FAMILY),
                    marker=dict(color=[CHART_COLOR_4, CHART_COLOR_1, CHART_COLOR_7], cornerradius=4),
                ))
                fig_art.update_xaxes(showgrid=False)
                fig_art.update_yaxes(showgrid=False, rangemode="tozero")
                apply_chart_theme(fig_art, title="Care & Treatment Cascade")
                st.plotly_chart(fig_art, use_container_width=True)
            else:
                st.info("AYPLHIV tracker not provided. Care & treatment cascade unavailable.")

    with c2:
        with card_container("card_prep_cascade"):
            st.markdown("#### 🛡️ PrEP Cascade")
            prep_cascade_data = da.get("prep_cascade")
            if not prep_cascade_data and df_clean is not None and "prep_status" in df_clean.columns:
                from AYP.core.indicators import extract_ayp_prep_cascade
                prep_cascade_data = extract_ayp_prep_cascade(df_clean)

            if prep_cascade_data and any(v > 0 for v in prep_cascade_data.values()):
                stages = [k for k, v in prep_cascade_data.items() if v > 0]
                vals = [prep_cascade_data[s] for s in stages]
                colors = [get_metric_color(s, idx) for idx, s in enumerate(stages)]
                fig_prep = go.Figure(go.Bar(
                    x=stages,
                    y=vals,
                    text=[f"<b>{v:,}</b>" for v in vals],
                    textposition="outside",
                    cliponaxis=False,
                    textfont=dict(size=12, color=CHARCOAL_800, family=PLOTLY_FONT_FAMILY),
                    marker=dict(color=colors, cornerradius=4),
                ))
                fig_prep.update_xaxes(showgrid=False)
                fig_prep.update_yaxes(showgrid=False, rangemode="tozero")
                apply_chart_theme(fig_prep, title="PrEP Cascade")
                st.plotly_chart(fig_prep, use_container_width=True)
            else:
                st.info("No PrEP observations (N-new, C-continuing, R-restart, R-refill) found in the dataset.")

with section_container("sec_ayp_dash_next"):
    st.subheader("Next Workflow Step")
    c1, c2 = st.columns([3, 1])
    with c1:
        st.info("Proceed to deep-dive analytics for geographic filtering and demographic pyramids.")
    with c2:
        if st.button("Proceed to Analytics ➡️", type="primary", use_container_width=True, key="ayp_btn_goto_analytics"):
            st.session_state["ayp_dashboard_viewed"] = True
            ayp_advance_workflow_stage(WorkflowStage.DASHBOARD_VIEWED)
            st.switch_page("AYP/ui/analytics.py")

st.markdown(footer_html(), unsafe_allow_html=True)
