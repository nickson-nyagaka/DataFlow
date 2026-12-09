"""AYP Module - Stage 6: Export Reports & Download Center."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parents[2])
if not sys.path or sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import streamlit as st  # noqa: E402

from AYP.ui.session import (  # noqa: E402
    ayp_advance_workflow_stage,
    ayp_render_access_guard,
)
from core.workflow_manager import WorkflowStage
from ui.download_helpers import (
    ZIP_MIME,
    existing_file_path,
    format_file_size,
    render_deferred_download_button,
)
from ui.powerbi_widgets import (
    render_powerbi_history_section,
    render_powerbi_publish_section,
    render_powerbi_targets_section,
)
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
            flat_file = existing_file_path(paths.get("flat_summary"))
            if flat_file is not None:
                render_deferred_download_button(
                    label="Download Summary_AGYW (.xlsx) 📥",
                    file_path=flat_file,
                    file_name="Summary_AGYW.xlsx",
                    key="ayp_dl_flat_btn",
                )
                st.caption(f"Ready on disk: `{flat_file.name}` ({format_file_size(flat_file)})")

        with card_container("card_export_dqa"):
            st.markdown("#### 🚨 DQA Exceptions Workbook")
            st.caption("Full audit record of clinical exceptions and data quality findings for remediation.")
            dqa_file = existing_file_path(paths.get("dqa_exceptions"))
            if dqa_file is not None:
                render_deferred_download_button(
                    label="Download DQA Exceptions (.xlsx) 📥",
                    file_path=dqa_file,
                    file_name="AYP_DQA_Exceptions.xlsx",
                    key="ayp_dl_dqa_btn",
                )
                st.caption(f"Ready on disk: `{dqa_file.name}` ({format_file_size(dqa_file)})")

    with col2:
        with card_container("card_export_pivot"):
            st.markdown("#### 📊 AGYW KPI Summary (2-Cohort Disaggregation)")
            st.caption("Multi-tier header matrix disaggregated by Defined Package, HTS, and PREP across 15–19 and 20–24.")
            pivot_file = existing_file_path(paths.get("agyw_pivot"))
            if pivot_file is not None:
                render_deferred_download_button(
                    label="Download AGYW_KPI_Summary (.xlsx) 📥",
                    file_path=pivot_file,
                    file_name="AGYW_KPI_Summary.xlsx",
                    key="ayp_dl_pivot_btn",
                )
                st.caption(f"Ready on disk: `{pivot_file.name}` ({format_file_size(pivot_file)})")

        with card_container("card_export_zip"):
            st.markdown("#### 📦 Consolidated Reporting Package")
            st.caption("All-in-one ZIP archive containing all workbooks and exception audits.")
            zip_file = existing_file_path(paths.get("master_zip"))
            if zip_file is not None:
                render_deferred_download_button(
                    label="Download Master ZIP Bundle (.zip) 📦",
                    file_path=zip_file,
                    file_name="AYP_Master_Reporting_Package.zip",
                    mime=ZIP_MIME,
                    key="ayp_dl_zip_btn",
                )
                st.caption(f"Ready on disk: `{zip_file.name}` ({format_file_size(zip_file)})")

with section_container("sec_ayp_powerbi_publish"):
    render_powerbi_publish_section("AGYW", res, key_prefix="ayp_exports")
    render_powerbi_targets_section("AGYW", key_prefix="ayp_exports")
    st.divider()
    render_powerbi_history_section("AGYW")

st.markdown(footer_html(), unsafe_allow_html=True)
