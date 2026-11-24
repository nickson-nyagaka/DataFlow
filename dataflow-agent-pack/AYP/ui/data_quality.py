"""AYP Module - Stage 3: Data Quality Assurance (DQA) Review Page."""

from __future__ import annotations

import streamlit as st

from AYP.ui.session import (
    ayp_advance_workflow_stage,
    ayp_render_access_guard,
)
from core.theme_tokens import (
    CHARCOAL_600,
    GREEN_600,
    RED_600,
    ROSE_400,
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

dqa_accents = metric_card_accent_css(
    "sec_ayp_dqa_kpis",
    [RED_600, ROSE_400, CHARCOAL_600, GREEN_600],
)
inject_theme(extra_css=dqa_accents)

if not ayp_render_access_guard("Data Quality"):
    st.stop()

res = st.session_state.get("ayp_pipeline_result")
if res is None:
    st.warning("No active AYP pipeline result found. Please complete processing first.")
    st.stop()

dqa = res.dqa_results

st.markdown(
    hero_html(
        title="AYP Data Quality Assurance (DQA)",
        subtitle="Comprehensive audit of clinical consistency, demographic completeness, and age eligibility rules.",
        eyebrow="QUALITY AUDIT & CLINICAL INTEGRITY",
        badges=[
            (f"🚨 {dqa.critical_count} Critical", "red"),
            (f"⚠️ {dqa.major_count} Major", "charcoal"),
            (f"ℹ️ {dqa.minor_count} Minor", "green"),
        ],
    ),
    unsafe_allow_html=True,
)

with section_container("sec_ayp_dqa_kpis"):
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Critical Exceptions", f"{dqa.critical_count:,}", help="Blocking clinical inconsistencies (e.g. ARTPREP, ARTNegative).")
    m2.metric("Major Exceptions", f"{dqa.major_count:,}", help="Age out of bounds, missing core demographics, unmapped PrEP status.")
    m3.metric("Minor Exceptions", f"{dqa.minor_count:,}", help="Missing Peer Educator name.")
    m4.metric("Total DQA Findings", f"{dqa.total_exceptions:,}", help="Total exception records detected.")

with section_container("sec_ayp_dqa_table"):
    st.subheader("Exception Records Audit Table")

    col_f1, col_f2 = st.columns(2)
    with col_f1:
        sev_filter = st.multiselect(
            "Filter by Severity",
            options=["Critical", "Major", "Minor"],
            default=[],  # Zero pre-filtering: displays all records until user chooses to filter
            key="ayp_dqa_filter_sev",
            help="Select one or more severities to filter, or leave empty to view all exceptions.",
        )
    with col_f2:
        available_srs = sorted(list(set(dqa.exceptions_df["sr_name"].dropna().unique()))) if not dqa.exceptions_df.empty else []
        sr_filter = st.multiselect(
            "Filter by Sub-Recipient (SR)",
            options=available_srs,
            default=[],  # Zero pre-filtering: displays all records until user chooses to filter
            key="ayp_dqa_filter_sr",
            help="Select one or more Sub-Recipients to filter, or leave empty to view all exceptions.",
        )

    filtered_df = dqa.exceptions_df.copy()
    if sev_filter:
        filtered_df = filtered_df[filtered_df["severity"].isin(sev_filter)]
    if sr_filter and not filtered_df.empty:
        filtered_df = filtered_df[filtered_df["sr_name"].isin(sr_filter)]

    if not filtered_df.empty:
        st.dataframe(
            filtered_df[["row_index", "sr_name", "county", "severity", "rule_id", "problem", "remediation"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.success("Zero exceptions matching the selected criteria!")

with section_container("sec_ayp_dqa_next"):
    st.subheader("Next Workflow Step")
    st.caption("Acknowledge review of the DQA findings above to proceed to the Executive Performance Dashboard.")

    c1, c2 = st.columns([3, 1])
    with c1:
        st.info("Proceeding to Dashboard certifies that DQA findings have been inspected for this cohort.")
    with c2:
        if st.button("Continue to Dashboard ➡️", type="primary", use_container_width=True, key="ayp_btn_goto_dashboard"):
            st.session_state["ayp_dqa_reviewed"] = True
            ayp_advance_workflow_stage(WorkflowStage.DQA_REVIEWED)
            st.switch_page("AYP/ui/dashboard.py")

st.markdown(footer_html(), unsafe_allow_html=True)
