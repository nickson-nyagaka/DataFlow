"""DATAFLOW — Multi-Module Analytical Platform Launcher.

Root entrypoint providing dynamic module selection between Key Populations (KP)
and Adolescents & Young People (AYP/AGYW), with complete session and workflow isolation.
Leaves app.py 100% untouched.
"""

from __future__ import annotations

import importlib
import sys

# Ensure core design tokens are refreshed across running Streamlit sessions
if "core.theme_tokens" in sys.modules:
    import core.theme_tokens
    if not hasattr(core.theme_tokens, "CHART_PALETTE_12"):
        importlib.reload(core.theme_tokens)

import streamlit as st

import analytics.visualizations.theme  # noqa: F401 - Register 'krcs' Plotly template globally
from core.theme_tokens import CHARCOAL_400
from core.workflow_manager import WorkflowStage, can_access_page, get_workflow_checklist
from ui.theme import (
    card_container,
    footer_html,
    hero_html,
    inject_theme,
    section_container,
)


def _gateway_card(key: str):
    """Render an equal-height Gateway card using native Streamlit stretch + distribute."""
    try:
        return st.container(
            border=True,
            key=key,
            height="stretch",
            vertical_alignment="distribute",
        )
    except TypeError:
        return card_container(key)


def main() -> None:
    """Render the DATAFLOW Multi-Module Gateway and active module."""
    st.set_page_config(
        page_title="DATAFLOW Multi-Module Data Management System",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # Ensure universal theme is injected
    inject_theme()

    # Global session defaults
    if "theme_mode" not in st.session_state:
        st.session_state["theme_mode"] = "light"
    if "active_module" not in st.session_state:
        st.session_state["active_module"] = None
    if "gateway_scope" not in st.session_state:
        st.session_state["gateway_scope"] = None
    if "tcs_scope" not in st.session_state:
        st.session_state["tcs_scope"] = "NATIONAL"

    active_module = st.session_state.get("active_module")
    gateway_scope = st.session_state.get("gateway_scope")

    # -----------------------------------------------------------------------------
    # 1. TWO-STAGE PROGRESSIVE GATEWAY (when active_module is None)
    # -----------------------------------------------------------------------------
    if active_module is None:
        with st.sidebar:
            st.markdown("### 📊 DATAFLOW Gateway")
            st.caption("Kenya Red Cross Society")
            is_dark = (st.session_state.get("theme_mode", "light") == "dark")
            toggle_label = f"{'☀️ Light Mode' if is_dark else '🌙 Dark Mode'}"
            if st.button(toggle_label, use_container_width=True, key="gateway_theme_toggle"):
                st.session_state["theme_mode"] = "light" if is_dark else "dark"
                st.rerun()
            if gateway_scope is not None:
                st.divider()
                scope_lbl = "National Review" if gateway_scope == "NATIONAL" else "Regional Review"
                st.caption(f"Current Review Level: **{scope_lbl}**")
                if st.button("← Back to Home", use_container_width=True, key="sidebar_gateway_back_home"):
                    st.session_state["gateway_scope"] = None
                    st.rerun()

        st.markdown(
            """
            <style>
            /* Stretch all Gateway card columns to equal height at any viewport / sidebar width */
            [class*="st-key-sec_review_level_chooser"] [data-testid="stHorizontalBlock"],
            [class*="st-key-sec_national_module_chooser"] [data-testid="stHorizontalBlock"],
            [class*="st-key-sec_regional_module_chooser"] [data-testid="stHorizontalBlock"] {
                align-items: stretch !important;
            }
            [class*="st-key-sec_review_level_chooser"] [data-testid="stColumn"],
            [class*="st-key-sec_national_module_chooser"] [data-testid="stColumn"],
            [class*="st-key-sec_regional_module_chooser"] [data-testid="stColumn"] {
                display: flex !important;
                flex-direction: column !important;
            }
            [class*="st-key-sec_review_level_chooser"] [data-testid="stColumn"] > div,
            [class*="st-key-sec_national_module_chooser"] [data-testid="stColumn"] > div,
            [class*="st-key-sec_regional_module_chooser"] [data-testid="stColumn"] > div,
            [class*="st-key-card_scope_"],
            [class*="st-key-card_choose_"],
            [class*="st-key-card_scope_"] > [data-testid="stVerticalBlockBorderWrapper"],
            [class*="st-key-card_choose_"] > [data-testid="stVerticalBlockBorderWrapper"],
            [class*="st-key-card_scope_"] [data-testid="stVerticalBlock"],
            [class*="st-key-card_choose_"] [data-testid="stVerticalBlock"] {
                display: flex !important;
                flex-direction: column !important;
                flex: 1 1 auto !important;
                height: 100% !important;
            }
            /* Pin the launch button cleanly to the bottom baseline of every card */
            [class*="st-key-card_scope_"] [data-testid="stElementContainer"]:last-child,
            [class*="st-key-card_choose_"] [data-testid="stElementContainer"]:last-child {
                margin-top: auto !important;
                padding-top: 0.5rem;
            }
            .df-gateway-card-body,
            .df-gateway-card-body-lg {
                display: flex;
                flex-direction: column;
                flex: 1 1 auto;
            }
            .df-gateway-card-title {
                font-size: 1.2rem;
                font-weight: 700;
                line-height: 1.3;
                margin: 0 0 0.5rem 0;
            }
            .df-gateway-card-sub {
                font-size: 0.92rem;
                line-height: 1.45;
                margin: 0 0 0.65rem 0;
            }
            .df-gateway-card-list {
                margin: 0 0 0.75rem 1.15rem;
                padding: 0;
                font-size: 0.91rem;
                line-height: 1.5;
            }
            .df-gateway-card-list li {
                margin-bottom: 0.35rem;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        # ---- STAGE 1: Clean 2-Card Home Page (National Review vs Regional Review) ----
        if gateway_scope is None:
            st.markdown(
                hero_html(
                    title="DATAFLOW Multi-Module Gateway",
                    subtitle="Automated cohort ingestion, indicator derivation, Reporting & Analytical Outputs",
                    eyebrow="MULTI-MODULE DATA MANAGEMENT PLATFORM",
                    badges=[
                        ("🏥 Kenya Red Cross Society", "red"),
                        ("📊 National & Regional Reviews", "green"),
                    ],
                ),
                unsafe_allow_html=True,
            )

            with section_container("sec_review_level_chooser"):
                st.subheader("Select Review Level")
                st.caption("Choose whether you are conducting a National Review or a Regional Review.")

                col_nat, col_reg = st.columns(2, gap="large")

                with col_nat:
                    with _gateway_card("card_scope_national"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body-lg">
                                <div class="df-gateway-card-title">🇰🇪 National Review</div>
                                <p class="df-gateway-card-sub"><strong>National cohort analysis, multi-typology consolidation &amp; reporting.</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li><strong>Key Populations (KP)</strong> — Individual typology &amp; 5-dataset Multi-Typology Consolidation.</li>
                                    <li><strong>Adolescents &amp; Young People (AYP / AGYW)</strong> — Dual-tracker &amp; flat summary analytics.</li>
                                    <li><strong>Treatment Care and Support (TCS)</strong> — National defaulter tracing &amp; PLHIV retention summary.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Open National Review ➡️",
                            type="primary",
                            use_container_width=True,
                            key="btn_open_national_review",
                        ):
                            st.session_state["gateway_scope"] = "NATIONAL"
                            st.rerun()

                with col_reg:
                    with _gateway_card("card_scope_regional"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body-lg">
                                <div class="df-gateway-card-title">🌍 Regional Review</div>
                                <p class="df-gateway-card-sub"><strong>Regional multi-SR consolidation, cohort review &amp; RDQA verification.</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li><strong>Key Populations (KP)</strong> — Multi-SR 12-month workbook consolidation (655 → 337 cols).</li>
                                    <li><strong>Adolescents &amp; Young People (AYP / AGYW)</strong> — Regional cohort review &amp; summary exports.</li>
                                    <li><strong>Treatment Care and Support (TCS)</strong> — Multi-SR consolidation with Region assignment.</li>
                                    <li><strong>RDQA Sampling &amp; Verification</strong> — Stratified PE sampling &amp; RDQA template export.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Open Regional Review ➡️",
                            type="primary",
                            use_container_width=True,
                            key="btn_open_regional_review",
                        ):
                            st.session_state["gateway_scope"] = "REGIONAL"
                            st.rerun()

        # ---- STAGE 2A: National Review Module Picker (KP, AGYW, TCS National) ----
        elif gateway_scope == "NATIONAL":
            st.markdown(
                hero_html(
                    title="National Review — Select Program Module",
                    subtitle="National cohort analytics, multi-typology consolidation, and programme reporting",
                    eyebrow="DATAFLOW • NATIONAL REVIEW",
                    badges=[
                        ("🏥 Kenya Red Cross Society", "red"),
                        ("🇰🇪 National Review", "green"),
                    ],
                ),
                unsafe_allow_html=True,
            )

            with section_container("sec_national_module_chooser"):
                hdr_l, hdr_r = st.columns([4, 1], vertical_alignment="center")
                with hdr_l:
                    st.subheader("National Review Modules")
                    st.caption("Select a programme module to launch.")
                with hdr_r:
                    if st.button("← Back to Home", use_container_width=True, key="btn_nat_back_home"):
                        st.session_state["gateway_scope"] = None
                        st.rerun()

                col1, col2, col3 = st.columns(3, gap="medium")

                with col1:
                    with _gateway_card("card_choose_kp"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">👥 Key Populations (KP)</div>
                                <p class="df-gateway-card-sub"><strong>Target Cohorts:</strong> FSW, MSM, PWID, TG, VP.</p>
                                <ul class="df-gateway-card-list">
                                    <li>Full Global Fund Kenya KP register parsing.</li>
                                    <li>Clinical encounter validation &amp; KPLHIV cascades.</li>
                                    <li>Quarterly (Q1/Q2) and Semi-Annual (SEM) reporting cycles.</li>
                                    <li>Individual typology OR 5-dataset Multi-Typology Consolidation.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button("Launch Key Populations Module ➡️", type="primary", use_container_width=True, key="btn_launch_kp"):
                            st.session_state["active_module"] = "KP"
                            st.session_state["kp_processing_mode"] = None
                            st.rerun()

                with col2:
                    with _gateway_card("card_choose_ayp"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">🌸 Adolescents &amp; Young People (AYP / AGYW)</div>
                                <p class="df-gateway-card-sub"><strong>Target Cohorts:</strong> Adolescents &amp; Young People, AGYW.</p>
                                <ul class="df-gateway-card-list">
                                    <li>Dual-tracker ingestion: Integrated Tracker &amp; AYPLHIV.</li>
                                    <li>Defined Package, HTS, PrEP, and SRH service derivation.</li>
                                    <li>Full AGYW 3-indicator demographic disaggregated pivot.</li>
                                    <li>Standalone flat SR summary export with dynamic formulas.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button("Launch AYP / AGYW Module ➡️", type="primary", use_container_width=True, key="btn_launch_ayp"):
                            st.session_state["active_module"] = "AYP"
                            st.rerun()

                with col3:
                    with _gateway_card("card_choose_tcs_national"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">💊 Treatment Care and Support (TCS)</div>
                                <p class="df-gateway-card-sub"><strong>National Defaulter Tracing &amp; PLHIV Retention.</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li>Single consolidated TCS workbook ingestion &amp; validation.</li>
                                    <li>Excel-date reporting-period detection (<code>Jan–Jun</code> / <code>Jul–Dec</code>).</li>
                                    <li>Dynamic latest-populated-month retention &amp; RTBC summary.</li>
                                    <li>Exports <code>TCS Summary_&lt;period&gt;.xlsx</code> &amp; cleaned dataset.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button("Launch TCS Module ➡️", type="primary", use_container_width=True, key="btn_launch_tcs_nat"):
                            st.session_state["tcs_scope"] = "NATIONAL"
                            st.session_state["active_module"] = "TCS"
                            st.rerun()

        # ---- STAGE 2B: Regional Review Module Picker (KP Multi-SR, AGYW, TCS Regional, RDQA) ----
        elif gateway_scope == "REGIONAL":
            st.markdown(
                hero_html(
                    title="Regional Review — Select Program Module",
                    subtitle="Regional multi-SR consolidation, cohort review, and RDQA verification",
                    eyebrow="DATAFLOW • REGIONAL REVIEW",
                    badges=[
                        ("🏥 Kenya Red Cross Society", "red"),
                        ("🌍 Regional Review", "green"),
                    ],
                ),
                unsafe_allow_html=True,
            )

            with section_container("sec_regional_module_chooser"):
                hdr_l, hdr_r = st.columns([4, 1], vertical_alignment="center")
                with hdr_l:
                    st.subheader("Regional Review Modules")
                    st.caption("Select a regional programme module to launch.")
                with hdr_r:
                    if st.button("← Back to Home", use_container_width=True, key="btn_reg_back_home"):
                        st.session_state["gateway_scope"] = None
                        st.rerun()

                r1_col1, r1_col2 = st.columns(2, gap="medium")

                with r1_col1:
                    with _gateway_card("card_choose_regional_kp"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">👥 Key Populations (KP) — Multi-SR Consolidation</div>
                                <p class="df-gateway-card-sub"><strong>Consolidate 12-Month KP SR Workbooks (655 → 337 cols).</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li>All-or-nothing SR validation, alien-column dropping &amp; unnamed-column recovery.</li>
                                    <li>Duplicate-UIC exclusion &amp; Register ↔ KPLHIV reconciliation.</li>
                                    <li>Full DataFlow DQA, Dashboard, Analytics &amp; official template exports.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Launch Regional KP Module ➡️",
                            type="primary",
                            use_container_width=True,
                            key="btn_launch_regional_review",
                        ):
                            st.session_state["active_module"] = "REGIONAL_REVIEW"
                            st.rerun()

                with r1_col2:
                    with _gateway_card("card_choose_regional_ayp"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">🌸 Adolescents &amp; Young People (AYP / AGYW)</div>
                                <p class="df-gateway-card-sub"><strong>Regional AGYW Cohort Ingestion, Analytics &amp; Exports.</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li>Dual-tracker ingestion: Integrated Tracker &amp; AYPLHIV.</li>
                                    <li>Defined Package, HTS, PrEP, and SRH service derivation.</li>
                                    <li>AGYW demographic pivot, flat SR summary &amp; cleaned template exports.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Launch AYP / AGYW Module ➡️",
                            type="primary",
                            use_container_width=True,
                            key="btn_launch_regional_ayp",
                        ):
                            st.session_state["active_module"] = "AYP"
                            st.rerun()

                st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
                r2_col1, r2_col2 = st.columns(2, gap="medium")

                with r2_col1:
                    with _gateway_card("card_choose_regional_tcs"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">💊 Treatment Care and Support (TCS) — Multi-SR</div>
                                <p class="df-gateway-card-sub"><strong>Regional Multi-SR Defaulter Tracing &amp; PLHIV Retention.</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li>Select Region (<code>COR</code>, <code>LER</code>, <code>NRR</code>, <code>NER</code>, <code>WKR</code>) — auto-populated onto SR files.</li>
                                    <li>Independent per-SR validation, CCC + DOB deduplication &amp; reconciliation.</li>
                                    <li>Dynamic latest-month retention, <code>TCS Summary</code> &amp; official template export.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Launch Regional TCS Module ➡️",
                            type="primary",
                            use_container_width=True,
                            key="btn_launch_tcs_reg",
                        ):
                            st.session_state["tcs_scope"] = "REGIONAL"
                            st.session_state["active_module"] = "TCS"
                            st.rerun()

                with r2_col2:
                    with _gateway_card("card_choose_rdqa"):
                        st.markdown(
                            """
                            <div class="df-gateway-card-body">
                                <div class="df-gateway-card-title">🧪 RDQA Sampling &amp; Verification</div>
                                <p class="df-gateway-card-sub"><strong>Regional Rapid Data Quality Assessment &amp; Sampling.</strong></p>
                                <ul class="df-gateway-card-list">
                                    <li>Independent typology-first &amp; multi-module workflow (FSW, MSM, PWID, TG, AGYW, VP).</li>
                                    <li>Stratified PE cluster sampling &amp; manual AG Grid selection.</li>
                                    <li>Locked sample versions, indicator verification &amp; official RDQA template export.</li>
                                </ul>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Launch RDQA Sampling ➡️",
                            type="primary",
                            use_container_width=True,
                            key="btn_launch_rdqa",
                        ):
                            st.session_state["active_module"] = "RDQA"
                            st.rerun()

        st.markdown(footer_html(), unsafe_allow_html=True)
        st.stop()

    # -----------------------------------------------------------------------------
    # 2. ACTIVE MODULE: KEY POPULATIONS (KP)
    # -----------------------------------------------------------------------------
    elif active_module == "KP":
        from ui.session import get_current_workflow_stage, init_session_state, reset_session

        init_session_state()

        pages = {
            "Workflow": [
                st.Page("ui/upload.py", title="Upload Data", icon=":material/upload_file:", default=True),
                st.Page("ui/processing.py", title="Processing", icon=":material/sync:"),
                st.Page("ui/data_quality.py", title="Data Quality", icon=":material/fact_check:"),
                st.Page("ui/dashboard.py", title="Dashboard", icon=":material/dashboard:"),
                st.Page("ui/analytics.py", title="Analytics", icon=":material/analytics:"),
                st.Page("ui/exports.py", title="Export Reports", icon=":material/download:"),
            ],
            "RDQA": [
                st.Page("ui/rdqa_sampling.py", title="RDQA Sampling", icon=":material/fact_check:"),
            ],
            "Reporting": [
                st.Page("ui/powerbi_dashboard.py", title="Power BI Dashboard", icon=":material/query_stats:"),
            ],
            "System": [
                st.Page("ui/configuration.py", title="Configuration", icon=":material/settings:"),
                st.Page("ui/about.py", title="About", icon=":material/info:"),
            ],
        }

        with st.sidebar:
            st.markdown("### 📊 DATAFLOW — KP")
            st.caption("Key Populations Module (FSW, MSM, PWID, TG, VP)\n\n**Kenya Red Cross Society**")

            # Theme toggle
            is_dark = (st.session_state.get("theme_mode", "light") == "dark")
            toggle_label = f"{'☀️ Light Mode' if is_dark else '🌙 Dark Mode'}"
            if st.button(toggle_label, use_container_width=True, key="kp_launcher_theme_toggle"):
                st.session_state["theme_mode"] = "light" if is_dark else "dark"
                st.rerun()

            st.divider()

            # Switch Module Control with Confirmation
            st.markdown("#### 🔀 Active Module: **Key Populations**")
            if st.session_state.get("confirm_switch_module"):
                st.warning("Switching modules will clear unsaved cohort data.", icon="⚠️")
                c_yes, c_no = st.columns(2)
                with c_yes:
                    if st.button("Confirm", type="primary", use_container_width=True, key="kp_btn_confirm_switch"):
                        reset_session()
                        st.session_state["active_module"] = None
                        st.session_state["confirm_switch_module"] = False
                        st.rerun()
                with c_no:
                    if st.button("Cancel", use_container_width=True, key="kp_btn_cancel_switch"):
                        st.session_state["confirm_switch_module"] = False
                        st.rerun()
            else:
                if st.button("Switch Module 🔀", use_container_width=True, key="kp_btn_switch_module"):
                    st.session_state["confirm_switch_module"] = True
                    st.rerun()

            st.divider()

            # Active Session Overview
            current_stage = get_current_workflow_stage()
            pop = st.session_state.get("population")
            per = st.session_state.get("period_mode")
            fname = st.session_state.get("uploaded_file_name", "")
            has_active = current_stage != WorkflowStage.EMPTY or bool(fname)

            badge_color = {
                WorkflowStage.EMPTY: "gray",
                WorkflowStage.UPLOADED: "red",
                WorkflowStage.PROCESSING: "red",
                WorkflowStage.PROCESSED: "green",
                WorkflowStage.DQA_REVIEWED: "green",
                WorkflowStage.DASHBOARD_VIEWED: "green",
                WorkflowStage.ANALYTICS_VIEWED: "green",
                WorkflowStage.EXPORT_READY: "green",
                WorkflowStage.COMPLETED: "green",
            }.get(current_stage, "gray")

            if not has_active:
                st.info("**NO ACTIVE SESSION**\n\nUpload a cohort register to begin.", icon="ℹ️")
            else:
                st.markdown(f"**Status:** :{badge_color}[{current_stage.value.upper()}]")
                st.markdown(f"**Population:** `{pop if pop else 'Not Selected'}`")
                st.markdown(f"**Period:** `{per if per else 'Not Selected'}`")
                if fname:
                    st.markdown(f"**File:** `{fname[:18]}...`")

                # Display progress percentage
                overall_pct = st.session_state.get("overall_progress", 0)
                if current_stage in (
                    WorkflowStage.PROCESSED,
                    WorkflowStage.DQA_REVIEWED,
                    WorkflowStage.DASHBOARD_VIEWED,
                    WorkflowStage.ANALYTICS_VIEWED,
                    WorkflowStage.EXPORT_READY,
                    WorkflowStage.COMPLETED,
                ):
                    overall_pct = 100
                elif current_stage == WorkflowStage.EMPTY:
                    overall_pct = 0
                st.markdown(f"**Progress:** `{int(overall_pct)}%`")

                st.markdown("---")
                st.markdown("**Workflow Stage:**")
                checklist = get_workflow_checklist(current_stage)
                for item in checklist:
                    icon = item["icon"]
                    title = item["title"]
                    if icon == "✓":
                        st.markdown(f"&nbsp;&nbsp;`{icon}` **{title}**")
                    elif icon == "●":
                        st.markdown(f"&nbsp;&nbsp;:{badge_color}[`{icon}` **{title}**]")
                    else:
                        st.markdown(f"&nbsp;&nbsp;`{icon}` <span style='color:{CHARCOAL_400}'>{title}</span>", unsafe_allow_html=True)

            st.divider()
            from ui.powerbi_widgets import render_sidebar_powerbi_launcher

            render_sidebar_powerbi_launcher("kp")

            if st.button("🔄 New Session", use_container_width=True, key="kp_new_ses_btn"):
                reset_session()
                st.rerun()

        # Visually disable locked navigation links in the sidebar per Master Brief §4 & §5
        workflow_page_rules = [
            ("Processing", "processing"),
            ("Data Quality", "data_quality"),
            ("Dashboard", "dashboard"),
            ("Analytics", "analytics"),
            ("Export Reports", "exports"),
        ]
        locked_selectors = []
        for p_title, file_slug in workflow_page_rules:
            if not can_access_page(p_title, current_stage):
                locked_selectors.append(
                    'a[data-testid="stSidebarNavLink"]'
                    f'[href*="{file_slug}"]:not([href*="powerbi_dashboard"])'
                )

        if locked_selectors:
            css_rules = ",\n".join(locked_selectors)
            st.markdown(
                f"""
                <style>
                {css_rules} {{
                    opacity: 0.35 !important;
                    pointer-events: none !important;
                    cursor: not-allowed !important;
                    filter: grayscale(80%) !important;
                }}
                </style>
                """,
                unsafe_allow_html=True,
            )

        pg = st.navigation(pages)
        pg.run()

    # -----------------------------------------------------------------------------
    # 3. ACTIVE MODULE: RDQA SAMPLING & VERIFICATION (independent workflow)
    # -----------------------------------------------------------------------------
    elif active_module == "RDQA":
        from ui.session import init_session_state, reset_session

        init_session_state()

        pages = {
            "RDQA": [
                st.Page("ui/rdqa_sampling.py", title="RDQA Sampling", icon=":material/fact_check:", default=True),
            ],
            "System": [
                st.Page("ui/configuration.py", title="Configuration", icon=":material/settings:"),
                st.Page("ui/about.py", title="About", icon=":material/info:"),
            ],
        }

        with st.sidebar:
            st.markdown("### 🧪 DATAFLOW — RDQA")
            st.caption("Rapid Data Quality Assessment — Sampling & Indicator Verification\n\n**Kenya Red Cross Society**")

            # Theme toggle
            is_dark = (st.session_state.get("theme_mode", "light") == "dark")
            toggle_label = f"{'☀️ Light Mode' if is_dark else '🌙 Dark Mode'}"
            if st.button(toggle_label, use_container_width=True, key="rdqa_launcher_theme_toggle"):
                st.session_state["theme_mode"] = "light" if is_dark else "dark"
                st.rerun()

            st.divider()

            # Independent RDQA workflow entry — always accessible
            st.markdown("#### 🧪 RDQA Sampling")
            st.caption("Generate, review and manage programme-specific RDQA samples and verification indicators.")
            if st.button("Open RDQA Sampling", type="primary", use_container_width=True,
                         key="rdqa_sidebar_open"):
                st.switch_page("ui/rdqa_sampling.py")

            st.divider()

            # Switch Module Control with Confirmation
            st.markdown("#### 🔀 Active Module: **RDQA**")
            if st.session_state.get("rdqa_confirm_switch_module"):
                st.warning("Switching modules will clear unsaved RDQA working state.", icon="⚠️")
                c_yes, c_no = st.columns(2)
                with c_yes:
                    if st.button("Confirm", type="primary", use_container_width=True, key="rdqa_btn_confirm_switch"):
                        reset_session()
                        st.session_state["active_module"] = None
                        st.session_state["rdqa_confirm_switch_module"] = False
                        st.rerun()
                with c_no:
                    if st.button("Cancel", use_container_width=True, key="rdqa_btn_cancel_switch"):
                        st.session_state["rdqa_confirm_switch_module"] = False
                        st.rerun()
            else:
                if st.button("Switch Module 🔀", use_container_width=True, key="rdqa_btn_switch_module"):
                    st.session_state["rdqa_confirm_switch_module"] = True
                    st.rerun()

            st.divider()

            # RDQA session summary (namespaced state only — no Reporting deps)
            rdqa_state = st.session_state.get("rdqa") or {}
            rdqa_ds = st.session_state.get("rdqa_dataset") or {}
            locked = rdqa_state.get("locked")
            if rdqa_ds.get("typology") or locked is not None:
                st.markdown("**RDQA Session:**")
                if rdqa_ds.get("typology"):
                    st.markdown(f"**Typology:** `{rdqa_ds['typology']}`")
                if rdqa_ds.get("file_name"):
                    st.markdown(f"**File:** `{str(rdqa_ds['file_name'])[:18]}...`")
                if locked is not None:
                    st.markdown(f"**Locked sample:** `{locked.version_id}`")
            else:
                st.info("**RDQA READY**\n\nSelect a typology and upload a register to begin.", icon="ℹ️")

            st.divider()
            from ui.powerbi_widgets import render_sidebar_powerbi_launcher

            render_sidebar_powerbi_launcher("rdqa")

            if st.button("🔄 New Session", use_container_width=True, key="rdqa_new_ses_btn"):
                reset_session()
                st.rerun()

        pg = st.navigation(pages)
        pg.run()

    # -----------------------------------------------------------------------------
    # 4. ACTIVE MODULE: ADOLESCENTS & YOUNG PEOPLE (AYP / AGYW)
    # -----------------------------------------------------------------------------
    elif active_module == "AYP":
        from AYP.ui.session import (
            ayp_get_current_workflow_stage,
            ayp_init_session_state,
            ayp_reset_session,
        )

        ayp_init_session_state()

        pages = {
            "Workflow": [
                st.Page("AYP/ui/upload.py", title="Upload Data", icon=":material/upload_file:", default=True),
                st.Page("AYP/ui/processing.py", title="Processing", icon=":material/sync:"),
                st.Page("AYP/ui/data_quality.py", title="Data Quality", icon=":material/fact_check:"),
                st.Page("AYP/ui/dashboard.py", title="Dashboard", icon=":material/dashboard:"),
                st.Page("AYP/ui/analytics.py", title="Analytics", icon=":material/analytics:"),
                st.Page("AYP/ui/exports.py", title="Export Reports", icon=":material/download:"),
            ],
            "Reporting": [
                st.Page("ui/powerbi_dashboard.py", title="Power BI Dashboard", icon=":material/query_stats:"),
            ],
            "System": [
                st.Page("AYP/ui/configuration.py", title="Configuration", icon=":material/settings:"),
                st.Page("AYP/ui/about.py", title="About", icon=":material/info:"),
            ],
        }

        with st.sidebar:
            st.markdown("### 🌸 DATAFLOW — AYP")
            st.caption("Adolescents & Young People (AYP / AGYW)\n\n**Kenya Red Cross Society**")

            # Theme toggle
            is_dark = (st.session_state.get("theme_mode", "light") == "dark")
            toggle_label = f"{'☀️ Light Mode' if is_dark else '🌙 Dark Mode'}"
            if st.button(toggle_label, use_container_width=True, key="ayp_launcher_theme_toggle"):
                st.session_state["theme_mode"] = "light" if is_dark else "dark"
                st.rerun()

            st.divider()

            # Switch Module Control with Confirmation
            st.markdown("#### 🔀 Active Module: **AYP / AGYW**")
            if st.session_state.get("ayp_confirm_switch_module"):
                st.warning("Switching modules will clear unsaved cohort data.", icon="⚠️")
                c_yes, c_no = st.columns(2)
                with c_yes:
                    if st.button("Confirm", type="primary", use_container_width=True, key="ayp_btn_confirm_switch"):
                        ayp_reset_session()
                        st.session_state["active_module"] = None
                        st.session_state["ayp_confirm_switch_module"] = False
                        st.rerun()
                with c_no:
                    if st.button("Cancel", use_container_width=True, key="ayp_btn_cancel_switch"):
                        st.session_state["ayp_confirm_switch_module"] = False
                        st.rerun()
            else:
                if st.button("Switch Module 🔀", use_container_width=True, key="ayp_btn_switch_module"):
                    st.session_state["ayp_confirm_switch_module"] = True
                    st.rerun()

            st.divider()

            # Active Session Overview
            current_stage = ayp_get_current_workflow_stage()
            int_fname = st.session_state.get("ayp_int_tracker_name", "")
            plhiv_fname = st.session_state.get("ayp_ayplhiv_name", "")
            has_active = current_stage != WorkflowStage.EMPTY or bool(int_fname)

            badge_color = {
                WorkflowStage.EMPTY: "gray",
                WorkflowStage.UPLOADED: "red",
                WorkflowStage.PROCESSING: "red",
                WorkflowStage.PROCESSED: "green",
                WorkflowStage.DQA_REVIEWED: "green",
                WorkflowStage.DASHBOARD_VIEWED: "green",
                WorkflowStage.ANALYTICS_VIEWED: "green",
                WorkflowStage.EXPORT_READY: "green",
                WorkflowStage.COMPLETED: "green",
            }.get(current_stage, "gray")

            if not has_active:
                st.info("**NO ACTIVE SESSION**\n\nUpload an AYP tracker to begin.", icon="ℹ️")
            else:
                st.markdown(f"**Status:** :{badge_color}[{current_stage.value.upper()}]")
                st.markdown("**Module:** `AYP / AGYW`")
                st.markdown("**Period:** `SEM`")
                if int_fname:
                    st.markdown(f"**Int Tracker:** `{int_fname[:16]}...`")
                if plhiv_fname:
                    st.markdown(f"**PLHIV Tracker:** `{plhiv_fname[:16]}...`")

                # Display progress percentage
                overall_pct = 100 if current_stage in (
                    WorkflowStage.PROCESSED,
                    WorkflowStage.DQA_REVIEWED,
                    WorkflowStage.DASHBOARD_VIEWED,
                    WorkflowStage.ANALYTICS_VIEWED,
                    WorkflowStage.EXPORT_READY,
                    WorkflowStage.COMPLETED,
                ) else (0 if current_stage == WorkflowStage.EMPTY else 50)
                st.markdown(f"**Progress:** `{int(overall_pct)}%`")

                st.markdown("---")
                st.markdown("**Workflow Stage:**")
                checklist = get_workflow_checklist(current_stage)
                for item in checklist:
                    icon = item["icon"]
                    title = item["title"]
                    if icon == "✓":
                        st.markdown(f"&nbsp;&nbsp;`{icon}` **{title}**")
                    elif icon == "●":
                        st.markdown(f"&nbsp;&nbsp;:{badge_color}[`{icon}` **{title}**]")
                    else:
                        st.markdown(f"&nbsp;&nbsp;`{icon}` <span style='color:{CHARCOAL_400}'>{title}</span>", unsafe_allow_html=True)

            st.divider()
            from ui.powerbi_widgets import render_sidebar_powerbi_launcher

            render_sidebar_powerbi_launcher("ayp")

            if st.button("🔄 New Session", use_container_width=True, key="ayp_new_ses_btn"):
                ayp_reset_session()
                st.rerun()

        # Visually disable locked navigation links in the sidebar per Master Brief §4 & §5
        workflow_page_rules = [
            ("Processing", "processing"),
            ("Data Quality", "data_quality"),
            ("Dashboard", "dashboard"),
            ("Analytics", "analytics"),
            ("Export Reports", "exports"),
        ]
        locked_selectors = []
        for p_title, file_slug in workflow_page_rules:
            if not can_access_page(p_title, current_stage):
                locked_selectors.append(
                    'a[data-testid="stSidebarNavLink"]'
                    f'[href*="{file_slug}"]:not([href*="powerbi_dashboard"])'
                )

        if locked_selectors:
            css_rules = ",\n".join(locked_selectors)
            st.markdown(
                f"""
                <style>
                {css_rules} {{
                    opacity: 0.35 !important;
                    pointer-events: none !important;
                    cursor: not-allowed !important;
                    filter: grayscale(80%) !important;
                }}
                </style>
                """,
                unsafe_allow_html=True,
            )

        pg = st.navigation(pages)
        pg.run()

    # -----------------------------------------------------------------------------
    # 4. ACTIVE MODULE: REGIONAL REVIEW (MULTI-SR CONSOLIDATION)
    # -----------------------------------------------------------------------------
    elif active_module == "REGIONAL_REVIEW":
        from ui.session import get_current_workflow_stage, init_session_state, reset_session

        init_session_state()

        pages = {
            "Regional Review": [
                st.Page(
                    "ui/sr_consolidation.py",
                    title="Regional Review",
                    icon=":material/public:",
                    default=True,
                ),
                st.Page("ui/data_quality.py", title="Data Quality", icon=":material/fact_check:"),
                st.Page("ui/dashboard.py", title="Dashboard", icon=":material/dashboard:"),
                st.Page("ui/analytics.py", title="Analytics", icon=":material/analytics:"),
                st.Page("ui/exports.py", title="Export Reports", icon=":material/download:"),
            ],
            "System": [
                st.Page("ui/configuration.py", title="Configuration", icon=":material/settings:"),
                st.Page("ui/about.py", title="About", icon=":material/info:"),
            ],
        }

        with st.sidebar:
            st.markdown("### 🌍 DATAFLOW — Regional Review")
            st.caption("Multi-SR KP Data Consolidation & Regional Review\n\n**Kenya Red Cross Society**")

            is_dark = (st.session_state.get("theme_mode", "light") == "dark")
            toggle_label = f"{'☀️ Light Mode' if is_dark else '🌙 Dark Mode'}"
            if st.button(toggle_label, use_container_width=True, key="rr_launcher_theme_toggle"):
                st.session_state["theme_mode"] = "light" if is_dark else "dark"
                st.rerun()

            st.divider()

            st.markdown("#### 🔀 Active Module: **Regional Review**")
            if st.session_state.get("rr_confirm_switch_module"):
                st.warning("Switching modules will clear unsaved consolidation state.", icon="⚠️")
                c_yes, c_no = st.columns(2)
                with c_yes:
                    if st.button("Confirm", type="primary", use_container_width=True, key="rr_btn_confirm_switch"):
                        reset_session()
                        st.session_state["active_module"] = None
                        st.session_state["rr_confirm_switch_module"] = False
                        st.rerun()
                with c_no:
                    if st.button("Cancel", use_container_width=True, key="rr_btn_cancel_switch"):
                        st.session_state["rr_confirm_switch_module"] = False
                        st.rerun()
            else:
                if st.button("Switch Module 🔀", use_container_width=True, key="rr_btn_switch_module"):
                    st.session_state["rr_confirm_switch_module"] = True
                    st.rerun()

            st.divider()

            current_stage = get_current_workflow_stage()
            res = st.session_state.get("pipeline_result")
            if res is not None:
                st.success(
                    f"**REGIONAL DATASET READY**\n\n"
                    f"File: `{res.input_file_name}`\n\n"
                    f"Cohort: **{res.total_cohort:,}** | KPLHIV: **{res.active_kplhiv:,}**"
                )
            else:
                st.info("**REGIONAL REVIEW**\n\nSelect Period, Region & Typology, upload SR workbooks, validate, and consolidate.")

            if st.button("🔄 New Session", use_container_width=True, key="rr_new_ses_btn"):
                reset_session()
                st.rerun()

        # Visually disable downstream pages until consolidated dataset is processed
        workflow_page_rules = [
            ("Data Quality", "data_quality"),
            ("Dashboard", "dashboard"),
            ("Analytics", "analytics"),
            ("Export Reports", "exports"),
        ]
        locked_selectors = []
        for p_title, file_slug in workflow_page_rules:
            if not can_access_page(p_title, current_stage):
                locked_selectors.append(
                    'a[data-testid="stSidebarNavLink"]'
                    f'[href*="{file_slug}"]:not([href*="powerbi_dashboard"])'
                )
        if locked_selectors:
            css_rules = ",\n".join(locked_selectors)
            st.markdown(
                f"""
                <style>
                {css_rules} {{
                    opacity: 0.35 !important;
                    pointer-events: none !important;
                    cursor: not-allowed !important;
                    filter: grayscale(80%) !important;
                }}
                </style>
                """,
                unsafe_allow_html=True,
            )

        pg = st.navigation(pages)
        pg.run()

    # -----------------------------------------------------------------------------
    # 5. ACTIVE MODULE: TREATMENT CARE AND SUPPORT (TCS)
    # -----------------------------------------------------------------------------
    elif active_module == "TCS":
        tcs_scope = st.session_state.get("tcs_scope") or (
            "REGIONAL" if gateway_scope == "REGIONAL" else "NATIONAL"
        )
        if tcs_scope == "REGIONAL":
            tcs_pages = [
                st.Page(
                    "ui/tcs/regional_review.py",
                    title="TCS Regional Review",
                    icon=":material/public:",
                    default=True,
                ),
            ]
            tcs_scope_label = "Regional Review"
        else:
            tcs_pages = [
                st.Page(
                    "ui/tcs/national_review.py",
                    title="TCS National Review",
                    icon=":material/flag:",
                    default=True,
                ),
            ]
            tcs_scope_label = "National Review"

        pages = {
            "Treatment Care and Support": tcs_pages,
            "System": [
                st.Page("ui/about.py", title="About", icon=":material/info:"),
            ],
        }

        with st.sidebar:
            st.markdown(f"### 💊 DATAFLOW — TCS ({tcs_scope_label})")
            st.caption("Treatment Care and Support\n\n**Kenya Red Cross Society**")

            is_dark = (st.session_state.get("theme_mode", "light") == "dark")
            toggle_label = f"{'☀️ Light Mode' if is_dark else '🌙 Dark Mode'}"
            if st.button(toggle_label, use_container_width=True, key="tcs_launcher_theme_toggle"):
                st.session_state["theme_mode"] = "light" if is_dark else "dark"
                st.rerun()

            st.divider()

            st.markdown("#### 🔀 Active Module: **TCS**")
            if st.session_state.get("tcs_confirm_switch_module"):
                st.warning("Switching modules will clear unsaved TCS session data.", icon="⚠️")
                c_yes, c_no = st.columns(2)
                with c_yes:
                    if st.button("Confirm", type="primary", use_container_width=True, key="tcs_btn_confirm_switch"):
                        st.session_state.pop("tcs_national_state", None)
                        st.session_state.pop("tcs_regional_state", None)
                        st.session_state["active_module"] = None
                        st.session_state["tcs_confirm_switch_module"] = False
                        st.rerun()
                with c_no:
                    if st.button("Cancel", use_container_width=True, key="tcs_btn_cancel_switch"):
                        st.session_state["tcs_confirm_switch_module"] = False
                        st.rerun()
            else:
                if st.button("Switch Module 🔀", use_container_width=True, key="tcs_btn_switch_module"):
                    st.session_state["tcs_confirm_switch_module"] = True
                    st.rerun()

            st.divider()
            if st.button("🔄 New TCS Session", use_container_width=True, key="tcs_new_ses_btn"):
                st.session_state.pop("tcs_national_state", None)
                st.session_state.pop("tcs_regional_state", None)
                st.rerun()

        pg = st.navigation(pages)
        pg.run()


if __name__ == "__main__":
    main()
