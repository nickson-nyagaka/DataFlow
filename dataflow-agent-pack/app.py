"""DATAFLOW — Automated Key Population Data Management, Cleaning, Analytics & Reporting System.

Main application entrypoint.
Implements:
- Master Brief §3 (Sidebar Reorganization: 6 Workflow pages + 2 System pages).
- Master Brief §4 & §5 (Strict sequential workflow & centralized access gating).
- Master Brief §17 & §18 (Active Session overview, checklist, and New Session reset).
- DataFlow Design System (.agents/rule.md) with pure Kenya Red Cross Society palette.
"""

from __future__ import annotations

import streamlit as st

from core.theme_tokens import CHARCOAL_400
from core.workflow_manager import WorkflowStage, can_access_page, get_workflow_checklist
from ui.session import get_current_workflow_stage, init_session_state, reset_session
from ui.theme import inject_theme
import analytics.visualizations.theme  # noqa: F401 - Register 'krcs' Plotly template globally

st.set_page_config(
    page_title="DATAFLOW — Automated Data Management System",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Initialize session state machine and universal theme
init_session_state()
inject_theme()

# Define navigation structure strictly ordered per Master Brief §3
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

# Sidebar Session Controls & Branding per Master Brief §3 & §17
with st.sidebar:
    st.markdown("### 📊 DATAFLOW")
    st.caption("Automated Data Management, Cleaning, Analytics & Reporting System\n\n**Kenya Red Cross Society**")

    # Light / Dark Theme Mode Toggle (☀️ Sun / 🌙 Moon)
    current_theme = st.session_state.get("theme_mode", "light")
    is_dark = (current_theme == "dark")
    toggle_icon = "☀️" if is_dark else "🌙"
    toggle_label = f"{toggle_icon} {'Light Mode' if is_dark else 'Dark Mode'}"
    toggle_help = "Switch to Light Mode" if is_dark else "Switch to Dark Mode"
    if st.button(toggle_label, use_container_width=True, key="theme_toggle_btn", help=toggle_help):
        st.session_state["theme_mode"] = "light" if is_dark else "dark"
        st.rerun()

    st.divider()

    # Independent RDQA workflow entry point — always accessible, no workflow prerequisite
    st.markdown("#### 🧪 Programme Verification")
    st.caption("Generate, review and manage programme-specific RDQA samples and verification indicators.")
    if st.button("RDQA Sampling", type="primary", use_container_width=True,
                 help="Open the independent RDQA sampling & indicator verification workflow"):
        st.switch_page("ui/rdqa_sampling.py")

    st.divider()

    st.markdown("#### 🧭 Active Session")
    current_stage = get_current_workflow_stage()
    pop = st.session_state.get("population")
    per = st.session_state.get("period_mode")
    fname = st.session_state.get("uploaded_file_name", "")
    has_active_session = current_stage != WorkflowStage.EMPTY or bool(fname)

    if not has_active_session:
        st.info("**NO ACTIVE SESSION**\n\nUpload a cohort register to begin.", icon="ℹ️")
    else:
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

        st.markdown(f"**Status:** :{badge_color}[{current_stage.value.upper()}]")
        st.markdown(f"**Population:** `{pop if pop else 'Not Selected'}`")
        st.markdown(f"**Period:** `{per if per else 'Not Selected'}`")

        if fname:
            short_name = f"{fname[:18]}..." if len(fname) > 18 else fname
            st.markdown(f"**File:** `{short_name}`")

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

    render_sidebar_powerbi_launcher("app")

    # Master Brief §18: New Session complete workflow reset
    if st.button(
        "🔄 New Session",
        use_container_width=True,
        type="secondary",
        help="Invalidates current session, purges memory & temporary files, and resets workflow to Upload Data.",
    ):
        reset_session()
        st.rerun()

    st.divider()
    st.caption("🔒 Kenya KP Data Standard\nLocalhost 127.0.0.1 Binding")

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

# Run navigation
pg = st.navigation(pages)
pg.run()
