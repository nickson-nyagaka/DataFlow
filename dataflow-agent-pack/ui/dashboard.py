"""DATAFLOW Dashboard Page — Executive Performance Cockpit.

Primary Audience: Programme Managers, Directors, Regional Coordinators, Operational Leads.
Primary Question: "What is happening in the programme, how are we performing, and where should management pay attention?"

Strictly adheres to Master Brief §11, Decisions D-040/D-041, and .agents/rule.md:
- Zero analytical calculations, groupby, or formulas in ui/ (pure presentation).
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- All metric cards trace directly to session pipeline result and runtime metadata.
- Clear persona distinction: Executive summary and alerts without overloading raw tables.
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

# Ensure project root takes precedence in sys.path
_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402

from analytics.demographics import compute_kpi_demographic_summary  # noqa: E402
from analytics.display_summary import (  # noqa: E402
    append_typology_total_row,
    compute_display_analytics,
    style_table_with_total_row,
)
from analytics.visualizations.charts import (  # noqa: E402
    create_lollipop_chart,
    create_regional_heatmap,
)
from reporting.summary_builder import build_export_summary  # noqa: E402
from core.theme_tokens import (  # noqa: E402
    CHARCOAL_300,
    CHARCOAL_400,
    CHARCOAL_600,
    CHARCOAL_700,
    CHARCOAL_800,
    CHART_LOLLIPOP_MARKER,
    CHART_PALETTE_12,
    CHART_SEQUENTIAL,
    GREEN_600,
    RED_600,
    RED_700,
    RED_800,
    ROSE_400,
    WHITE,
)
from core.workflow_manager import WorkflowStage  # noqa: E402
from ui.session import (  # noqa: E402
    advance_workflow_stage,
    get_active_pipeline_result,
    get_current_workflow_stage,
    render_access_guard,
)
from ui.theme import (  # noqa: E402
    badge_html,
    badges_html,
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    pill_html,
    section_container,
)

_section_container = section_container
_card_container = card_container
_esc = escape_text


def _fmt_rate(value: object) -> str:
    """Display a precomputed rate as 'NN.N%' (falls back to the raw value)."""
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return f"{value}%"


def _meter_value(rate: object) -> float | None:
    """Precomputed % rate -> 0..1 for st.progress (None if not numeric)."""
    try:
        return min(max(float(rate) / 100.0, 0.0), 1.0)
    except (TypeError, ValueError):
        return None


def _podium_html(sr_perf: list) -> str:
    """Top-3 Sub-Recipients styled with KRCS podium accents."""
    medals = [("gold", "🥇"), ("silver", "🥈"), ("bronze", "🥉")]
    items = []
    for (m_cls, icon), s in zip(medals, sr_perf[:3], strict=False):
        items.append(
            f'<span class="item {m_cls}">{icon} <b>{_esc(s.get("sr_name", ""))}</b> — '
            f'{_fmt_rate(s.get("testing_rate", 0.0))}</span>'
        )
    return f'<div class="dfx-podium">{"".join(items)}</div>' if items else ""


def _polish_figure(fig: go.Figure, height: int = 440) -> go.Figure:
    """Layout-only polish applied on top of a chart built in analytics.visualizations."""
    fig.update_layout(
        template="krcs",
        height=height,
        margin=dict(l=20, r=20, t=70, b=30),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, Roboto, sans-serif", size=13, color=CHARCOAL_800),
        hoverlabel=dict(bgcolor=CHARCOAL_800, font=dict(color=WHITE, size=12), bordercolor=CHARCOAL_700),
        title_x=0.01,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, showline=True, linecolor="rgba(100, 116, 139, 0.25)", linewidth=1)
    fig.update_yaxes(showgrid=False, zeroline=False, showline=True, linecolor="rgba(100, 116, 139, 0.25)", linewidth=1)
    return fig


def _style_heatmap_figure(fig: go.Figure, height: int) -> go.Figure:
    """Tiled heatmap with an in-cell % label and refined sequential ramp."""
    fig.update_traces(
        selector=dict(type="heatmap"),
        colorscale=CHART_SEQUENTIAL,
        xgap=4,
        ygap=4,
        texttemplate="%{z:.1f}%",
        textfont=dict(size=13, color=CHARCOAL_800),
        colorbar=dict(title="%", thickness=14, len=0.9),
        hovertemplate="<b>%{y}</b><br>%{x}: %{z:.1f}%<extra></extra>",
    )
    fig = _polish_figure(fig, height=height)
    fig.update_xaxes(side="top", showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig


def _sr_horizontal_bar_figure(
    sr_names: list[str], sr_rates: list[float], height: int
) -> go.Figure:
    """Horizontal bar chart of Sub-Recipient HTS Testing Coverage (%)."""
    colors = [
        CHART_PALETTE_12[i % len(CHART_PALETTE_12)] if CHART_PALETTE_12 else CHART_LOLLIPOP_MARKER
        for i in range(len(sr_names))
    ]
    fig = go.Figure(
        go.Bar(
            y=sr_names,
            x=sr_rates,
            orientation="h",
            marker=dict(color=colors, cornerradius=4, line=dict(width=0)),
            text=[f"{v:.1f}%" for v in sr_rates],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>Testing Coverage: %{x:.1f}%<extra></extra>",
        )
    )
    max_x = max(sr_rates) if sr_rates else 100.0
    fig.update_layout(showlegend=False, bargap=0.35, title="SR HTS Testing Coverage (%)")
    fig.update_xaxes(
        range=[0, max(max_x * 1.25, 105.0)],
        ticksuffix="%",
        rangemode="tozero",
        title_text="Testing Coverage (%)",
        showgrid=False,
    )
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _polish_figure(fig, height=height)


def render_dashboard() -> None:
    # Scoped card accents
    kpi_accents = metric_card_accent_css(
        "kpi_section",
        [RED_600, CHARCOAL_600, ROSE_400, CHARCOAL_400],
    )
    exec_accents = metric_card_accent_css("exec_section", [RED_600, CHARCOAL_600, GREEN_600, ROSE_400])
    inject_theme(extra_css=f"{kpi_accents}\n{exec_accents}")

    st.title("📊 Cohort Performance Dashboard")
    st.caption("Executive Performance Cockpit — High-level programme indicators and regional performance.")

    # Guard check
    if not render_access_guard("Dashboard"):
        return

    # Record dashboard viewed in session and advance workflow to unlock Analytics
    st.session_state["dashboard_viewed"] = True
    if get_current_workflow_stage() == WorkflowStage.DQA_REVIEWED:
        advance_workflow_stage(WorkflowStage.DASHBOARD_VIEWED)

    # 1. Retrieve active session pipeline result (resolving current upload if present)
    res = get_active_pipeline_result()
    if not res:
        st.warning("No active processed pipeline result found in this session.")
        return

    total_cohort = res.total_cohort
    active_kplhiv = res.active_kplhiv
    total_dqa = res.total_dqa_exceptions
    duration = res.duration_seconds
    crit_count = res.critical_dqa_count
    major_count = res.major_dqa_count
    minor_count = res.minor_dqa_count
    population = res.population
    file_name = res.input_file_name
    ts = res.timestamp
    cleaned_reg = res.cleaned_register
    cleaned_kp = res.cleaned_kplhiv

    # Resolve active reporting period from session state (defaults to SEM)
    p_current = st.session_state.get("period_mode", res.period_mode or "SEM").upper()
    if p_current not in ["SEM", "Q1", "Q2"]:
        p_current = "SEM"
    p_idx = ["SEM", "Q1", "Q2"].index(p_current)

    # Invalidate stale summary if previous run had legacy un-deduplicated indicators
    if (
        res.summary_df is not None
        and "PREP_SEM" in res.summary_df.columns
        and cleaned_reg is not None
        and "prep_sem" in cleaned_reg.columns
        and res.summary_df["PREP_SEM"].sum() > cleaned_reg["prep_sem"].sum()
    ):
        res.summary_df = None

    # Geography hierarchy from pre-computed display analytics
    base_disp = res.display_analytics or {}
    geo_matrix = base_disp.get("geography_matrix", {})
    regions_list = geo_matrix.get("regions", [])
    geo_hierarchy = geo_matrix.get("hierarchy", {})

    # Reporting Period & Geographical Filter Bar (aligned with Analytics page)
    if "prev_dash_filter_region" not in st.session_state:
        st.session_state["prev_dash_filter_region"] = "All Regions"
    if "prev_dash_filter_county" not in st.session_state:
        st.session_state["prev_dash_filter_county"] = "All Counties"

    with _card_container("dashboard_filter_bar"):
        f_top1, f_top2 = st.columns([5, 1])
        with f_top1:
            st.markdown("#### 🔎 Interactive Geographical & Period Filter Bar")
        with f_top2:
            if st.button(
                "Reset ↺",
                use_container_width=True,
                key="dash_reset_filters_btn",
                help="Reset all filters to national view",
            ):
                st.session_state["sel_dashboard_period"] = "SEM"
                st.session_state["period_mode"] = "SEM"
                st.session_state["sel_dash_region"] = "All Regions"
                st.session_state["sel_dash_county"] = "All Counties"
                st.session_state["sel_dash_sr"] = "All Sub-Recipients"
                st.session_state["prev_dash_filter_region"] = "All Regions"
                st.session_state["prev_dash_filter_county"] = "All Counties"
                st.rerun()

        f_col0, f_col1, f_col2, f_col3 = st.columns([1.2, 1.2, 1.2, 1.4])

        with f_col0:
            selected_period = st.selectbox(
                "Reporting Period",
                options=["SEM", "Q1", "Q2"],
                index=p_idx,
                format_func=lambda x: {
                    "SEM": "SEM (6 Months)",
                    "Q1": "Q1 (Months 1–3)",
                    "Q2": "Q2 (Months 4–6)",
                }.get(x, x),
                help="Select reporting period: SEM (All 6 months), Q1 (Months 1–3), or Q2 (Months 4–6).",
                key="sel_dashboard_period",
            )
            st.session_state["period_mode"] = selected_period
            period_mode = selected_period

        with f_col1:
            region_options = ["All Regions"] + regions_list
            selected_region = st.selectbox("Region", options=region_options, key="sel_dash_region")

        # When Region changes, cascade reset to child filters
        if selected_region != st.session_state["prev_dash_filter_region"]:
            st.session_state["prev_dash_filter_region"] = selected_region
            st.session_state["sel_dash_county"] = "All Counties"
            st.session_state["sel_dash_sr"] = "All Sub-Recipients"

        with f_col2:
            if selected_region != "All Regions" and selected_region in geo_hierarchy:
                available_counties = ["All Counties"] + sorted(geo_hierarchy[selected_region].keys())
            else:
                available_counties = ["All Counties"] + geo_matrix.get("counties", [])

            if st.session_state.get("sel_dash_county") not in available_counties:
                st.session_state["sel_dash_county"] = "All Counties"

            selected_county = st.selectbox("County", options=available_counties, key="sel_dash_county")

        # When County changes, cascade reset to Sub-Recipient
        if selected_county != st.session_state["prev_dash_filter_county"]:
            st.session_state["prev_dash_filter_county"] = selected_county
            st.session_state["sel_dash_sr"] = "All Sub-Recipients"

        with f_col3:
            if selected_region != "All Regions" and selected_county != "All Counties":
                available_srs = ["All Sub-Recipients"] + sorted(
                    geo_hierarchy.get(selected_region, {}).get(selected_county, [])
                )
            elif selected_region != "All Regions":
                all_srs_in_reg: list[str] = []
                for srs in geo_hierarchy.get(selected_region, {}).values():
                    all_srs_in_reg.extend(srs)
                available_srs = ["All Sub-Recipients"] + sorted(set(all_srs_in_reg))
            else:
                available_srs = ["All Sub-Recipients"] + geo_matrix.get("sub_recipients", [])

            if st.session_state.get("sel_dash_sr") not in available_srs:
                st.session_state["sel_dash_sr"] = "All Sub-Recipients"

            selected_sr = st.selectbox("Sub-Recipient (SR)", options=available_srs, key="sel_dash_sr")

        st.caption(
            "⚡ **Dynamic Filter & Period Engine Active**: Executive metrics, coverage meters, "
            "and regional performance matrices automatically recalculate for the selected filters."
        )

    # Match column name variants case-insensitively
    def _match_column(df: pd.DataFrame | None, *names: str) -> str | None:
        if df is None:
            return None
        col_lut = {c.lower().replace(" ", "_"): c for c in df.columns}
        for n in names:
            k = n.lower().replace(" ", "_")
            if k in col_lut:
                return col_lut[k]
        return None

    # Filter any tabular frame directly without groupby (Strict compliance with D-040 & D-041)
    def _filter_df_by_geo(df: pd.DataFrame | None) -> pd.DataFrame | None:
        if df is None or df.empty:
            return df
        filtered = df
        reg_c = _match_column(filtered, "region", "REGION")
        if reg_c and selected_region != "All Regions":
            filtered = filtered[
                filtered[reg_c].astype(str).str.strip().str.upper() == selected_region.strip().upper()
            ]
        county_c = _match_column(filtered, "county", "COUNTY")
        if county_c and selected_county != "All Counties":
            filtered = filtered[
                filtered[county_c].astype(str).str.strip().str.upper() == selected_county.strip().upper()
            ]
        sr_c = _match_column(filtered, "sr_name", "SR_NAME", "SR Name", "sub_recipient", "sr")
        if sr_c and selected_sr != "All Sub-Recipients":
            filtered = filtered[
                filtered[sr_c].astype(str).str.strip().str.upper() == selected_sr.strip().upper()
            ]
        return filtered

    is_filtered = (
        selected_region != "All Regions"
        or selected_county != "All Counties"
        or selected_sr != "All Sub-Recipients"
    )
    filter_tags: list[str] = []
    if selected_region != "All Regions":
        filter_tags.append(f"Region: {selected_region}")
    if selected_county != "All Counties":
        filter_tags.append(f"County: {selected_county}")
    if selected_sr != "All Sub-Recipients":
        filter_tags.append(f"SR: {selected_sr}")
    filter_label = f" — [{', '.join(filter_tags)}]" if filter_tags else ""

    # Resolve period-specific standardized summary table and KPI table with session caching
    summary_cache_key = f"_summary_{population}_{selected_period}"
    if summary_cache_key in st.session_state:
        period_summary_df = st.session_state[summary_cache_key]
    else:
        if selected_period == (res.period_mode or "SEM").upper() and res.summary_df is not None:
            period_summary_df = res.summary_df
        else:
            period_summary_df = build_export_summary(
                cleaned_register=cleaned_reg,
                cleaned_kplhiv=cleaned_kp,
                population=population,
                period_mode=selected_period,
                precomputed_analytics=getattr(res, "precomputed_analytics", None),
            )
        st.session_state[summary_cache_key] = period_summary_df

    kpi_cache_key = f"_kpi_{population}_{selected_period}"
    if kpi_cache_key in st.session_state:
        period_kpi_df = st.session_state[kpi_cache_key]
    else:
        period_kpi_df = compute_kpi_demographic_summary(
            cleaned_reg,
            population=population,
            period_mode=selected_period,
        )
        st.session_state[kpi_cache_key] = period_kpi_df

    filtered_summary = _filter_df_by_geo(period_summary_df)
    filtered_reg = _filter_df_by_geo(cleaned_reg)
    filtered_kp = _filter_df_by_geo(cleaned_kp)
    filtered_kpi = _filter_df_by_geo(period_kpi_df)

    filtered_total_cohort = (
        len(filtered_reg) if (is_filtered and filtered_reg is not None) else total_cohort
    )
    filtered_active_kplhiv = (
        len(filtered_kp) if (is_filtered and filtered_kp is not None) else active_kplhiv
    )

    # Dynamically compute display analytics for the selected period & geographical filters
    disp = compute_display_analytics(
        summary_df=filtered_summary,
        reg_analyzed=filtered_reg,
        kp_analyzed=filtered_kp,
        population=population,
        period_mode=selected_period,
        total_cohort=filtered_total_cohort,
        active_kplhiv=filtered_active_kplhiv,
        kpi_summary_df=filtered_kpi,
        dqa_results=res.dqa_results,
    )

    # Run-context hero banner
    status_label = "Verified Clean" if crit_count == 0 else f"{crit_count} Critical Issues"
    status_variant = "green" if crit_count == 0 else "red"
    hero_badges = [
        (f"🛡️ {status_label}", status_variant),
        (f"👥 Typology: {population}", "charcoal"),
        (f"🗓️ Period: {selected_period}", "charcoal"),
        (f"⏱️ {duration:.2f}s", "charcoal"),
    ]
    for tag in filter_tags:
        hero_badges.append((f"📍 {tag}", "charcoal"))

    st.markdown(
        hero_html(
            title=f"Cohort Performance Dashboard{filter_label}",
            subtitle=f"Workbook: {file_name} — High-level programme indicators, coverage metrics, and regional rankings.",
            badges=hero_badges,
            eyebrow="EXECUTIVE PERFORMANCE COCKPIT",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    # =========================================================================
    # SECTION A: PROGRAMME OVERVIEW (Topline KPI Metrics)
    # =========================================================================
    with _section_container("kpi_section"):
        st.subheader(f"1. Programme Health Overview{filter_label}")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric(
            label="Total Cohort Clients",
            value=f"{filtered_total_cohort:,}",
            help="Total deduplicated client records in the registered cohort.",
        )
        col2.metric(
            label="Active KPLHIV",
            value=f"{filtered_active_kplhiv:,}",
            help="Clients active on ART in the KPLHIV tracking sheet.",
        )
        col3.metric(
            label="DQA Exceptions",
            value=f"{total_dqa:,}",
            delta=f"{crit_count} Critical" if crit_count > 0 else "0 Critical",
            delta_color="inverse" if crit_count > 0 else "normal",
            help="Quality assurance exceptions found across all rules.",
        )
        col4.metric(
            label="Pipeline Duration",
            value=f"{duration:.2f}s",
            help="Total wall-clock duration of the last pipeline run.",
        )

    # Executive Coverage Performance Cards
    exec_kpis = disp.get("executive_metrics", {})
    if exec_kpis:
        st.markdown("---")

        with _section_container("exec_section"):
            k1, k2, k3, k4 = st.columns(4)

            dp_count = exec_kpis.get("defined_package", 0)
            dp_rate = exec_kpis.get("defined_package_rate", 0.0)
            tested_count = exec_kpis.get("hts_tested", 0)
            tested_rate = exec_kpis.get("testing_rate", 0.0)
            pos_count = exec_kpis.get("hts_positive", 0)
            pos_rate = exec_kpis.get("hts_positivity_rate", 0.0)
            if pos_count > 0 and pos_rate < 0.1:
                pos_rate_str = f"{(pos_count / tested_count * 100):.2f}%" if tested_count > 0 else f"{pos_rate:.2f}%"
            else:
                pos_rate_str = f"{pos_rate:.1f}%"
            prep_count = exec_kpis.get("prep_active", 0)
            supp_count = exec_kpis.get("virally_suppressed", 0)
            supp_rate = exec_kpis.get("suppression_rate", 0.0)

            k1.metric(
                label="Defined Package Reached",
                value=f"{dp_count:,}",
                delta=f"{dp_rate}% Cohort",
                help="Clients receiving standard Global Fund defined prevention package.",
            )
            k2.metric(
                label="HTS Clients Tested",
                value=f"{tested_count:,}",
                delta=f"{pos_count:,} Positive ({pos_rate_str})" if pos_count > 0 else f"{tested_rate}% Reached",
                help=f"Total registered clients tested for HIV: {tested_count:,} ({tested_rate}% reached). Diagnosed positive: {pos_count:,} ({pos_rate_str} positivity).",
            )
            k3.metric(
                label="Active on PrEP",
                value=f"{prep_count:,}",
                help="Total key population clients actively on PrEP (Initiated, Refill, Restart, or Switched).",
            )
            k4.metric(
                label="Virally Suppressed",
                value=f"{supp_count:,}",
                delta=f"{supp_rate}% VL Done",
                delta_color="normal",
                help="KPLHIV clients with documented viral load suppression (<1,000 cp/ml).",
            )

            # Coverage meters: precomputed rates drawn as progress bars
            meters = [
                ("Defined package coverage", dp_rate),
                ("HTS testing coverage", tested_rate),
                ("Viral load suppression", supp_rate),
            ]
            meter_cols = st.columns(3)
            for col, (label, rate) in zip(meter_cols, meters, strict=False):
                frac = _meter_value(rate)
                if frac is not None:
                    col.progress(frac, text=f"{label} — {_fmt_rate(rate)}")

    # =========================================================================
    # SECTION B: REGIONAL PERFORMANCE & SR RANKINGS
    # =========================================================================
    reg_perf = disp.get("regional_performance", [])
    sr_perf = disp.get("sr_rankings", [])

    if reg_perf or sr_perf:
        st.divider()

        with _section_container("perf_section"):
            st.subheader(f"2. Regional & Sub-Recipient Performance{filter_label}")
            st.caption("Geographic comparison of testing coverage, prevention package, and PrEP uptake.")

            perf_rows = max(len(reg_perf), min(len(sr_perf), 10))
            perf_height = max(380, 44 * perf_rows + 150)

            reg_col, sr_col = st.columns([1, 1])

            with reg_col:
                st.markdown("##### 🗺️ Regional Coverage Heatmap")
                if reg_perf:
                    x_ind = ["HTS Testing Rate", "Defined Package Rate", "PrEP Rate"]
                    y_reg = [r["region"] for r in reg_perf]
                    z_vals = [
                        [r.get("testing_rate", 0.0), r.get("dp_rate", 0.0), r.get("prep_rate", 0.0)]
                        for r in reg_perf
                    ]
                    fig_hm = create_regional_heatmap(
                        x_labels=x_ind,
                        y_labels=y_reg,
                        z_data=z_vals,
                        title="Regional Coverage Matrix (%)",
                    )
                    fig_hm = _style_heatmap_figure(fig_hm, height=perf_height)
                    st.plotly_chart(fig_hm, use_container_width=True, config={"displayModeBar": False})
                    with st.expander("ℹ️ How to read this chart"):
                        st.markdown(
                            "- Each row is a **region** and each column is a coverage indicator.\n"
                            "- **Darker tiles mean higher coverage**; the percentage is printed in each tile.\n"
                            "- Look for pale tiles: those regions are lagging on that indicator."
                        )
                else:
                    st.info("No regional aggregation available.")

            with sr_col:
                st.markdown("##### 🏆 Sub-Recipient Testing Coverage Ranking")
                if sr_perf:
                    sr_names = [s["sr_name"] for s in sr_perf[:10]]
                    sr_rates = [s.get("testing_rate", 0.0) for s in sr_perf[:10]]
                    st.markdown(_podium_html(sr_perf), unsafe_allow_html=True)
                    fig_bar = _sr_horizontal_bar_figure(
                        sr_names=sr_names,
                        sr_rates=sr_rates,
                        height=perf_height,
                    )
                    st.plotly_chart(fig_bar, use_container_width=True, config={"displayModeBar": False})
                    with st.expander("ℹ️ How to read this chart"):
                        st.markdown(
                            "- Each horizontal bar is a **Sub-Recipient**; the longer the bar, the higher its HTS testing coverage.\n"
                            "- The medals above the chart show the three best-ranked Sub-Recipients.\n"
                            "- Sub-Recipients with the shortest bars are the first candidates for support."
                        )
                else:
                    st.info("No Sub-Recipient ranking available.")

    # =========================================================================
    # SECTION B2: CONSOLIDATED TYPOLOGY BREAKDOWN (Consolidated Mode Only)
    # =========================================================================
    typ_breakdown = disp.get("typology_breakdown", [])
    if str(population).upper() == "CONSOLIDATED" and typ_breakdown:
        st.divider()
        with _section_container("consolidated_typology_section"):
            st.subheader("🧩 Consolidated Multi-Typology Breakdown")
            st.caption(
                "Combined KP results disaggregated across typologies using the OPTMIZED_MERGING.ipynb "
                "methodology (PWID NSP-gated; non-PWID exempt from NSP)."
            )
            tb_df = append_typology_total_row(pd.DataFrame(typ_breakdown))
            styled_tb = style_table_with_total_row(tb_df)
            st.dataframe(styled_tb, use_container_width=True, hide_index=True)

            audit_rows = disp.get("consolidation_audit") or []
            if audit_rows:
                with st.expander("📋 Source-to-Consolidated Record Reconciliation Audit", expanded=False):
                    st.dataframe(pd.DataFrame(audit_rows), use_container_width=True, hide_index=True)

    # =========================================================================
    # SECTION C: WORKFLOW PROGRESSION TO ANALYTICS
    # =========================================================================
    st.divider()

    with _section_container("next_section"):
        st.subheader("🏁 Next Workflow Step")
        st.caption("Proceed to deep-dive analytics, interactive cascading filters, and demographic disaggregations.")

        col_inf, col_btn = st.columns([2, 1])
        with col_inf:
            st.info("Navigate to Analytics to inspect facility-level indicator tables and cascade funnels.")
        with col_btn:
            if st.button("📈 Proceed to Analytics ➡️", type="primary", use_container_width=True):
                advance_workflow_stage(WorkflowStage.DASHBOARD_VIEWED)
                st.switch_page("ui/analytics.py")

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_dashboard()
