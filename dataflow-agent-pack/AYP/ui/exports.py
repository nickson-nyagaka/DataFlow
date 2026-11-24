"""AYP Module - Stage 6: Export Reports & Download Center."""

from __future__ import annotations

import streamlit as st

from AYP.ui.session import (
    ayp_advance_workflow_stage,
    ayp_render_access_guard,
)
from core.workflow_manager import WorkflowStage
from ui.theme import (
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    section_container,
)

inject_theme()

if not ayp_render_access_guard("Export Reports"):
    st.stop()

res = st.session_state.get("ayp_pipeline_result")
if res is None:
    st.warning("No active AYP pipeline result found. Please complete processing first.")
    st.stop()

paths = res.package_paths
ayp_advance_workflow_stage(WorkflowStage.COMPLETED)

st.markdown(
    hero_html(
        title="AYP & AGYW Report Download Center",
        subtitle="Download official, audit-verified Global Fund Excel summaries and DQA remediation packages.",
        eyebrow="REPORTING & COMPLIANCE PACKAGES",
        badges=[
            ("📥 Summary_AGYW (Flat)", "green"),
            ("📊 AGYW KPI Pivot (2 Cohorts)", "charcoal"),
            ("📦 All-in-One ZIP Package", "red"),
        ],
    ),
    unsafe_allow_html=True,
)

with section_container("sec_ayp_exports_downloads"):
    st.subheader("Official Reporting Deliverables")

    col1, col2 = st.columns(2)

    with col1:
        with card_container("card_export_flat"):
            st.markdown("#### 📄 Summary_AGYW (Flat Master Matrix)")
            st.caption("Master flat summary with demographic age columns, service indicators, and care cascade.")
            flat_file = paths.get("flat_summary")
            if flat_file and flat_file.exists():
                st.download_button(
                    label="Download Summary_AGYW (.xlsx) 📥",
                    data=flat_file.read_bytes(),
                    file_name="Summary_AGYW.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="ayp_dl_flat_btn",
                )

        with card_container("card_export_dqa"):
            st.markdown("#### 🚨 DQA Exceptions Workbook")
            st.caption("Full audit record of clinical exceptions and data quality findings for remediation.")
            dqa_file = paths.get("dqa_exceptions")
            if dqa_file and dqa_file.exists():
                st.download_button(
                    label="Download DQA Exceptions (.xlsx) 📥",
                    data=dqa_file.read_bytes(),
                    file_name="AYP_DQA_Exceptions.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="ayp_dl_dqa_btn",
                )

    with col2:
        with card_container("card_export_pivot"):
            st.markdown("#### 📊 AGYW KPI Summary (2-Cohort Disaggregation)")
            st.caption("Multi-tier header matrix disaggregated by Defined Package, HTS, and PREP across 15–19 and 20–24.")
            pivot_file = paths.get("agyw_pivot")
            if pivot_file and pivot_file.exists():
                st.download_button(
                    label="Download AGYW_KPI_Summary (.xlsx) 📥",
                    data=pivot_file.read_bytes(),
                    file_name="AGYW_KPI_Summary.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="ayp_dl_pivot_btn",
                )

        with card_container("card_export_zip"):
            st.markdown("#### 📦 Consolidated Reporting Package")
            st.caption("All-in-one ZIP archive containing all workbooks and exception audits.")
            zip_file = paths.get("master_zip")
            if zip_file and zip_file.exists():
                st.download_button(
                    label="Download Master ZIP Bundle (.zip) 📦",
                    data=zip_file.read_bytes(),
                    file_name="AYP_Master_Reporting_Package.zip",
                    mime="application/zip",
                    use_container_width=True,
                    key="ayp_dl_zip_btn",
                )

st.markdown(footer_html(), unsafe_allow_html=True)
