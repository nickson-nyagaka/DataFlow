"""AYP Module - Stage 5: Analytics & Demographic Drill-Downs."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from AYP.core.indicators import extract_ayp_prep_cascade
from AYP.ui.session import (
    ayp_advance_workflow_stage,
    ayp_render_access_guard,
)
from analytics.visualizations.theme import apply_chart_theme
from core.theme_tokens import (
    CHARCOAL_400,
    CHARCOAL_700,
    CHARCOAL_800,
    CHART_COLOR_1,
    CHART_COLOR_2,
    CHART_COLOR_3,
    CHART_COLOR_4,
    CHART_COLOR_5,
    CHART_COLOR_6,
    CHART_COLOR_7,
    CHART_COLOR_8,
    CHART_COLOR_9,
    CHART_COLOR_10,
    CHART_COLOR_11,
    CHART_COLOR_12,
    GREEN_100,
    GREEN_600,
    GREEN_700,
    GREEN_800,
    GREEN_900,
    PLOTLY_FONT_FAMILY,
    RED_600,
    RED_700,
    ROSE_500,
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

service_accents = metric_card_accent_css(
    "sec_ayp_analytics_services",
    [CHART_COLOR_1, CHART_COLOR_2, CHART_COLOR_12, CHART_COLOR_5, CHART_COLOR_10, CHART_COLOR_3],
)
inject_theme(extra_css=service_accents)

if not ayp_render_access_guard("Analytics"):
    st.stop()

res = st.session_state.get("ayp_pipeline_result")
if res is None:
    st.warning("No active AYP pipeline result found. Please complete processing first.")
    st.stop()

df_clean = res.cleaned_int_tracker


def _append_total_row(df: pd.DataFrame, label_col: str | None = None) -> pd.DataFrame:
    """Appends a TOTAL row summing numeric columns and leaving label columns empty."""
    if df is None or df.empty:
        return df

    res_df = df.copy()
    numeric_cols = [c for c in res_df.columns if pd.api.types.is_numeric_dtype(res_df[c])]
    non_numeric_cols = [c for c in res_df.columns if c not in numeric_cols]

    target_label = label_col
    if not target_label or target_label not in res_df.columns:
        target_label = non_numeric_cols[0] if non_numeric_cols else res_df.columns[0]

    total_dict: dict[str, Any] = {}
    for col in res_df.columns:
        if col in numeric_cols:
            s = res_df[col].fillna(0).sum()
            total_dict[col] = int(s) if float(s).is_integer() else round(float(s), 2)
        elif col == target_label:
            total_dict[col] = "TOTAL"
        else:
            total_dict[col] = ""

    return pd.concat([res_df, pd.DataFrame([total_dict])], ignore_index=True)


def _style_table_with_total_row(df: pd.DataFrame):
    """Styles a DataFrame so the 'TOTAL' row has a distinguishable light-green background and bold values."""
    if df is None or df.empty:
        return df

    def _highlight_total(row):
        is_total = any(str(v).strip().upper() == "TOTAL" for v in row)
        if is_total:
            return [f"background-color: {GREEN_100}; font-weight: bold; color: {GREEN_800};"] * len(row)
        return [""] * len(row)

    return df.style.apply(_highlight_total, axis=1)


st.markdown(
    hero_html(
        title="AYP Sub-County Intelligence & Demographic Disaggregation",
        subtitle="Inspect program reach across geographic boundaries, Sub-Recipients, and age-sex cohorts.",
        eyebrow="ANALYTICAL DRILL-DOWN & DEMOGRAPHICS",
        badges=[
            ("🗺️ Geographic Drill-Down", "green"),
            ("📊 Age-Sex Pyramids", "charcoal"),
            ("⚡ Real-time Filtering", "red"),
        ],
    ),
    unsafe_allow_html=True,
)

with section_container("sec_ayp_analytics_filters"):
    st.subheader("1. Cascading Geographic Filters")
    f1, f2, f3 = st.columns(3)

    available_regions = ["All Regions"] + sorted(list(df_clean["region"].dropna().unique()))
    with f1:
        sel_reg = st.selectbox("Select Region", available_regions, key="ayp_filter_region")

    df_filtered = df_clean.copy()
    if sel_reg != "All Regions":
        df_filtered = df_filtered[df_filtered["region"] == sel_reg]

    available_counties = ["All Counties"] + sorted(list(df_filtered["county"].dropna().unique()))
    with f2:
        sel_cnty = st.selectbox("Select County", available_counties, key="ayp_filter_county")

    if sel_cnty != "All Counties":
        df_filtered = df_filtered[df_filtered["county"] == sel_cnty]

    available_srs = ["All Sub-Recipients"] + sorted(list(df_filtered["sr_name"].dropna().unique()))
    with f3:
        sel_sr = st.selectbox("Select Sub-Recipient", available_srs, key="ayp_filter_sr")

    if sel_sr != "All Sub-Recipients":
        df_filtered = df_filtered[df_filtered["sr_name"] == sel_sr]

    # Generate filter tag label for headers and chart titles
    filter_tags = []
    if sel_reg != "All Regions":
        filter_tags.append(f"Region: {sel_reg}")
    if sel_cnty != "All Counties":
        filter_tags.append(f"County: {sel_cnty}")
    if sel_sr != "All Sub-Recipients":
        filter_tags.append(f"SR: {sel_sr}")
    filter_label = f" — {' | '.join(filter_tags)}" if filter_tags else ""

    st.caption(f"Showing **{len(df_filtered):,}** of **{len(df_clean):,}** records.{filter_label}")

# Filter Summary Tables based on active geographic selections
flat_filtered = res.flat_summary_df.copy()
if sel_reg != "All Regions" and "Region" in flat_filtered.columns:
    flat_filtered = flat_filtered[flat_filtered["Region"] == sel_reg]
if sel_cnty != "All Counties" and "County" in flat_filtered.columns:
    flat_filtered = flat_filtered[flat_filtered["County"] == sel_cnty]
if sel_sr != "All Sub-Recipients" and "SR Name" in flat_filtered.columns:
    flat_filtered = flat_filtered[flat_filtered["SR Name"] == sel_sr]

pivot_filtered = res.agyw_pivot_df.copy()
if sel_reg != "All Regions" and "Region" in pivot_filtered.columns:
    pivot_filtered = pivot_filtered[pivot_filtered["Region"] == sel_reg]
if sel_cnty != "All Counties" and "County" in pivot_filtered.columns:
    pivot_filtered = pivot_filtered[pivot_filtered["County"] == sel_cnty]
if sel_sr != "All Sub-Recipients" and "SR Name" in pivot_filtered.columns:
    pivot_filtered = pivot_filtered[pivot_filtered["SR Name"] == sel_sr]

with section_container("sec_ayp_analytics_pyramid"):
    st.subheader(f"2. Demographic & Cascade Disaggregation{filter_label}")
    c1, c2 = st.columns(2)

    with c1:
        st.markdown("##### 👥 Age-Sex Distribution")
        pyramid_df = (
            df_filtered.groupby(["age_group", "sex_standard"], as_index=False)
            .size()
            .rename(columns={"size": "count"})
        )

        age_order = ["Below 15", "15-19", "20-24", "25+"]
        pyramid_df = pyramid_df[pyramid_df["age_group"].isin(age_order)]

        fig_pyr = px.bar(
            pyramid_df,
            x="age_group",
            y="count",
            color="sex_standard",
            barmode="group",
            category_orders={"age_group": age_order},
            color_discrete_map={"F": CHART_COLOR_3, "M": CHART_COLOR_1},
            title=f"Cohort Distribution by Age Group and Sex{filter_label}",
        )
        for trace in fig_pyr.data:
            if getattr(trace, "marker", None) is not None:
                trace.marker.cornerradius = 4
        fig_pyr.update_xaxes(showgrid=False)
        fig_pyr.update_yaxes(showgrid=False)
        apply_chart_theme(fig_pyr, title=f"Demographic Pyramid{filter_label}")
        st.plotly_chart(fig_pyr, use_container_width=True)

    with c2:
        st.markdown("##### 🛡️ PrEP Cascade (Filtered)")
        filtered_prep = extract_ayp_prep_cascade(df_filtered)
        if filtered_prep and any(v > 0 for v in filtered_prep.values()):
            stages = list(filtered_prep.keys())
            vals = [filtered_prep[s] for s in stages]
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
            apply_chart_theme(fig_prep, title=f"PrEP Cascade{filter_label}")
            st.plotly_chart(fig_prep, use_container_width=True)
        else:
            st.info("No PrEP observations (N-new, C-continuing, R-restart, R-refill) in this filter selection.")

# 3. Comprehensive Services Delivery Breakdown (Migrated from Dashboard)
with section_container("sec_ayp_analytics_services"):
    st.subheader(f"3. Comprehensive Services Delivery Breakdown{filter_label}")
    st.caption("Distribution of core prevention, clinical screening, and behavioral communication services.")

    service_defs = [
        ("Peer Education", "Peer Education (Interpersonal Outreach)", int(flat_filtered["PeerEducation"].sum()) if "PeerEducation" in flat_filtered.columns else 0, CHART_COLOR_1),
        ("SRH Information", "SRH Information (Reproductive Health)", int(flat_filtered["SRHinfo"].sum()) if "SRHinfo" in flat_filtered.columns else 0, CHART_COLOR_2),
        ("Safe Behavior", "Safe Behavior (Risk Counseling)", int(flat_filtered["SafeBehavior"].sum()) if "SafeBehavior" in flat_filtered.columns else 0, CHART_COLOR_12),
        ("STI Screening", "STI Screening (Syndromic Review)", int(flat_filtered["STI_Screened"].sum()) if "STI_Screened" in flat_filtered.columns else 0, CHART_COLOR_5),
        ("TB Screening", "TB Screening (Symptom Assessment)", int(flat_filtered["TB_Screened"].sum()) if "TB_Screened" in flat_filtered.columns else 0, CHART_COLOR_10),
        ("Condoms Reached", "Condoms Reached (Barrier Protection)", int(flat_filtered["Received_condom"].sum()) if "Received_condom" in flat_filtered.columns else 0, CHART_COLOR_3),
    ]

    serv_short_labels = [s[0] for s in service_defs]
    serv_detailed_labels = [s[1] for s in service_defs]
    serv_vals = [s[2] for s in service_defs]
    serv_colors = [s[3] for s in service_defs]

    m_cols = st.columns(6)
    for idx, (short_lbl, _, val, _) in enumerate(service_defs):
        m_cols[idx].metric(short_lbl, f"{val:,}")

    if sum(serv_vals) > 0:
        fig_serv_pie = go.Figure(
            go.Pie(
                labels=serv_detailed_labels,
                values=serv_vals,
                hole=0.45,
                marker=dict(
                    colors=serv_colors,
                    line=dict(color=WHITE, width=2),
                ),
                textinfo="percent+value",
                texttemplate="%{value:,}<br>(%{percent:.1%})",
                textfont=dict(family=PLOTLY_FONT_FAMILY, size=11),
                hovertemplate="<b>%{label}</b><br>Clients Reached: %{value:,}<br>Share of Total Services: %{percent:.1%}<extra></extra>",
                sort=False,
            )
        )
        apply_chart_theme(fig_serv_pie, title=f"Comprehensive Services Delivery Composition{filter_label}")
        fig_serv_pie.update_layout(
            legend=dict(
                title=dict(text="<b>Service Category & Scope</b>"),
                orientation="v",
                yanchor="middle",
                y=0.5,
                xanchor="left",
                x=1.02,
            ),
            margin=dict(l=20, r=20, t=50, b=20),
        )
        st.plotly_chart(fig_serv_pie, use_container_width=True)

        with st.expander("ℹ️ How to read this chart & Indicator Descriptions", expanded=False):
            st.markdown(
                "- **Peer Education (Interpersonal Outreach)**: Clients reached through one-on-one or small-group peer sessions.\n"
                "- **SRH Information (Reproductive Health)**: Clients receiving structured sexual and reproductive health information.\n"
                "- **Safe Behavior (Risk Counseling)**: Personalized counseling on risk reduction and healthy behavior adoption.\n"
                "- **STI Screening (Syndromic Review)**: Routine clinical screening for sexually transmitted infections.\n"
                "- **TB Screening (Symptom Assessment)**: Routine screening for tuberculosis presumptive symptoms.\n"
                "- **Condoms Reached (Barrier Protection)**: Unique individuals provided with male/female condoms."
            )
    else:
        st.info(f"No service delivery records found for selected filter{filter_label}.")

# 4. Standardized Summary AGYW and KPI Tables (matching KP module parity)
with section_container("sec_ayp_analytics_tables"):
    st.subheader(f"4. Programmatic Indicator Summary Tables{filter_label}")
    st.caption("Standardized geographic indicator summaries and demographic cross-disaggregations with dynamic totals.")

    tab1, tab2 = st.tabs([
        "📋 Summary AGYW (Geographic Master)",
        "📊 AGYW KPI Summary (Demographic Disaggregation)",
    ])

    with tab1:
        st.markdown("##### 📍 Standardized Geographic Indicator Summary (`Summary_AGYW`)")
        st.caption("Disaggregated facility & Sub-Recipient matrix across reach, demographics, HTS, PrEP, and clinical care.")
        if flat_filtered is not None and not flat_filtered.empty:
            flat_with_tot = _append_total_row(flat_filtered, label_col="County")
            styled_flat = _style_table_with_total_row(flat_with_tot)
            st.dataframe(styled_flat, use_container_width=True, hide_index=True)
        else:
            st.info(f"No matching geographic indicator records for selected filter{filter_label}.")

    with tab2:
        st.markdown("##### 👥 AGYW KPI Age & Sex Demographic Disaggregation (`AGYW_KPI_Summary`)")
        st.caption("Key programmatic indicators (Defined Package, HTS, PrEP) categorized by AGYW age cohorts (15-19_F, 20-24_F).")
        if pivot_filtered is not None and not pivot_filtered.empty:
            pivot_with_tot = _append_total_row(pivot_filtered, label_col="Region")
            styled_pivot = _style_table_with_total_row(pivot_with_tot)
            st.dataframe(styled_pivot, use_container_width=True, hide_index=True)
        else:
            st.info(f"No matching KPI demographic records for selected filter{filter_label}.")

with section_container("sec_ayp_analytics_next"):
    st.subheader("Next Workflow Step")
    c1, c2 = st.columns([3, 1])
    with c1:
        st.info("Navigate to Export Reports to generate and download official Global Fund reporting workbooks.")
    with c2:
        if st.button("Proceed to Export Reports ➡️", type="primary", use_container_width=True, key="ayp_btn_goto_exports"):
            st.session_state["ayp_analytics_viewed"] = True
            ayp_advance_workflow_stage(WorkflowStage.ANALYTICS_VIEWED)
            st.switch_page("AYP/ui/exports.py")

st.markdown(footer_html(), unsafe_allow_html=True)
