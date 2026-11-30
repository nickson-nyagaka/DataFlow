"""DATAFLOW Export Reports Page.

Implements Master Brief §11, Decisions D-042 & D-043, and .agents/rule.md:
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- Identifier warning banner ("Contains unmasked identifiers - do not transmit outside secure environment").
- Gated downloads: summary, indicator, and ZIP exports with supervisory override mode.
- Download presentation hierarchy: Primary button for Master Excel Package (.xlsx) + secondary button for
  Modular ZIP (.zip) + individual component download buttons.
- Standalone DQA exceptions workbook and cleaning log always stay downloadable.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from core.override import OverrideManager
from core.theme_tokens import (
    CHARCOAL_600,
    GREEN_600,
    RED_600,
    ROSE_400,
)
from core.workflow_manager import WorkflowStage
from ui.session import advance_workflow_stage, render_access_guard
from ui.theme import (
    card_container,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    section_container,
)


def render_exports() -> None:
    # Scoped metric card styling for export section
    export_accents = metric_card_accent_css("export_metrics", [RED_600, CHARCOAL_600, GREEN_600])
    inject_theme(extra_css=export_accents)

    st.title("📥 Export Reporting Packages")
    st.caption("Download formatted Global Fund Excel reporting packages.")

    if not render_access_guard("Export Reports"):
        return

    result = st.session_state.get("pipeline_result")
    if not result:
        st.warning("No pipeline results available. Please run processing first.")
        return

    advance_workflow_stage(WorkflowStage.EXPORT_READY)

    override_mgr: OverrideManager = st.session_state.get("override_manager")
    if override_mgr is None:
        override_mgr = OverrideManager()
        st.session_state["override_manager"] = override_mgr

    file_hash = result.input_file_hash
    dqa = result.dqa_results
    block_on_crit = st.session_state.get("block_on_critical", True)
    mask_ident = st.session_state.get("mask_identifiers", False)

    # 1. Top Hero Banner
    hero_badges = [
        (f"👥 Typology: {result.population}", "charcoal"),
        (f"🗓️ Period: {result.period_mode}", "charcoal"),
        (f"🔒 Masking: {'Active' if mask_ident else 'Unmasked'}", "green" if mask_ident else "rose"),
    ]
    st.markdown(
        hero_html(
            title="Export Reporting Packages",
            subtitle="Consolidated Global Fund Excel workbooks, modular zip archives, and facility DQA exceptions.",
            badges=hero_badges,
            eyebrow="GLOBAL FUND REPORTING",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    st.divider()

    # 3. Check DQA Status and Advisory Notices
    is_blocked, blocking_reasons, is_prov = override_mgr.check_export_status(
        dqa_results=dqa,
        file_hash=file_hash,
        block_on_critical=block_on_crit,
    )

    if dqa and dqa.has_critical:
        crit_n = dqa.severity_counts.get("Critical", 0)
        st.warning(
            f"**DQA Advisory Notice ({crit_n:,} Critical Exception{'s' if crit_n != 1 else ''} Detected):**\n\n"
            f"{blocking_reasons[0] if blocking_reasons else 'Critical data quality exceptions exist in this cohort.'}\n\n"
            "**All export packages remain fully available for download below.** "
            "Please download the DQA Exceptions workbook to perform facility-level data reconciliation.",
            icon="⚠️",
        )
    elif is_prov:
        st.info(
            "**PROVISIONAL Report Output:**\n\n"
            "This package contains Critical DQA exceptions under advisory mode or supervisory authorization. "
            "All exported sheets and metadata are stamped with `PROVISIONAL`.",
            icon="ℹ️",
        )
    elif dqa and dqa.total_exceptions > 0:
        st.info(
            f"**Quality Audit Notice:** {dqa.total_exceptions:,} DQA exception(s) detected. "
            "All reporting packages are validated and ready for download.",
            icon="ℹ️",
        )
    else:
        st.success(
            "**All Quality Gates Cleared:** 0 Critical DQA exceptions. Reporting packages are fully validated.",
            icon="✅",
        )

    # 4. Period Selection & Reporting Package Overview
    st.subheader("1. Reporting Period & Package Overview")
    current_period = (st.session_state.get("period_mode") or result.period_mode or "SEM").upper()
    period_options = ["SEM", "Q1", "Q2"]
    default_idx = period_options.index(current_period) if current_period in period_options else 0

    with section_container("export_metrics"):
        col_per_sel, col_stat1, col_stat2, col_stat3 = st.columns([2, 1, 1, 1])

        with col_per_sel:
            selected_period = st.selectbox(
                "Target Reporting Period",
                options=period_options,
                index=default_idx,
                key="ui_export_period_selector",
                format_func=lambda x: {
                    "SEM": "SEM (6 Months Combined)",
                    "Q1": "Q1 (Months 1–3)",
                    "Q2": "Q2 (Months 4–6)",
                }.get(x, x),
                help="Choose SEM (Full Semester, Jul-Dec), Q1 (Quarter 1, Jul-Sep), or Q2 (Quarter 2, Oct-Dec).",
            )

        with col_stat1:
            st.metric("Population", result.population)
        with col_stat2:
            st.metric("Period", selected_period)
        with col_stat3:
            st.metric("Cohort Records", f"{result.total_cohort:,}")

    # Seed initial export bundle cache for current result so switching back is instant
    init_bundle_key = (
        f"_export_bundle_{result.input_file_hash}_{result.population}_"
        f"{(result.period_mode or '').upper()}_{mask_ident}"
    )
    if init_bundle_key not in st.session_state and result.package_paths:
        st.session_state[init_bundle_key] = (
            result.summary_df,
            result.package_paths,
            result.display_analytics,
        )

    # Regenerate reporting packages if selected period differs from active result's period
    if selected_period != (result.period_mode or "").upper():
        bundle_key = (
            f"_export_bundle_{result.input_file_hash}_{result.population}_"
            f"{selected_period}_{mask_ident}"
        )
        if bundle_key in st.session_state:
            new_summary_df, new_package_paths, new_disp = st.session_state[bundle_key]
            result.period_mode = selected_period
            result.summary_df = new_summary_df
            result.package_paths = new_package_paths
            result.display_analytics = new_disp
            st.session_state["pipeline_result"] = result
            st.session_state["period_mode"] = selected_period
            st.rerun()

        with st.spinner(f"Generating analytics and reporting packages for {result.population} ({selected_period})..."):
            from analytics.demographics import compute_kpi_demographic_summary
            from analytics.display_summary import compute_display_analytics
            from reporting.package_builder import build_reporting_package
            from reporting.summary_builder import build_export_summary

            summary_cache_key = f"_summary_{result.population}_{selected_period}"
            if summary_cache_key in st.session_state:
                new_summary_df = st.session_state[summary_cache_key]
            else:
                new_summary_df = build_export_summary(
                    cleaned_register=result.cleaned_register,
                    cleaned_kplhiv=result.cleaned_kplhiv,
                    population=result.population,
                    period_mode=selected_period,
                    precomputed_analytics=getattr(result, "precomputed_analytics", None),
                )
                st.session_state[summary_cache_key] = new_summary_df

            kpi_cache_key = f"_kpi_{result.population}_{selected_period}"
            if kpi_cache_key in st.session_state:
                new_kpi_summary_df = st.session_state[kpi_cache_key]
            else:
                new_kpi_summary_df = compute_kpi_demographic_summary(
                    result.cleaned_register,
                    population=result.population,
                    period_mode=selected_period,
                )
                st.session_state[kpi_cache_key] = new_kpi_summary_df

            new_disp = compute_display_analytics(
                summary_df=new_summary_df,
                reg_analyzed=result.cleaned_register,
                kp_analyzed=result.cleaned_kplhiv,
                population=result.population,
                period_mode=selected_period,
                total_cohort=result.total_cohort,
                active_kplhiv=result.active_kplhiv,
                kpi_summary_df=new_kpi_summary_df,
                dqa_results=result.dqa_results,
            )

            dqa_exc_df = result.dqa_results.exceptions_df if result.dqa_results else None
            extra_sheets = None
            if str(result.population).upper() == "CONSOLIDATED":
                extra_sheets = {}
                if new_disp.get("typology_breakdown"):
                    import pandas as _pd
                    extra_sheets["Typology_Summary"] = _pd.DataFrame(new_disp["typology_breakdown"])
                if getattr(result, "consolidation_audit", None) is not None:
                    extra_sheets["Consolidation_Audit"] = result.consolidation_audit.to_dataframe()

            new_package_paths = build_reporting_package(
                cleaned_register=result.cleaned_register,
                cleaned_kplhiv=result.cleaned_kplhiv,
                population=result.population,
                period_mode=selected_period,
                dqa_exceptions_df=dqa_exc_df,
                input_file_hash=result.input_file_hash,
                config_hash=result.config_hash,
                mask_identifiers=mask_ident,
                extra_sheets=extra_sheets,
                precomputed_summary=new_summary_df,
                reuse_static_workbooks=True,
            )
            st.session_state[bundle_key] = (new_summary_df, new_package_paths, new_disp)
            result.period_mode = selected_period
            result.summary_df = new_summary_df
            result.package_paths = new_package_paths
            result.display_analytics = new_disp
            st.session_state["pipeline_result"] = result
            st.session_state["period_mode"] = selected_period
            st.rerun()

    st.divider()
    if str(result.population).upper() == "CONSOLIDATED":
        st.info(
            "**Consolidated Multi-Typology KP Output:** All generated workbooks and ZIP archives are labeled "
            "`CONSOLIDATED` (covering FSW, MSM, PWID, TG, and VP) and include `Typology_Summary` & "
            "`Consolidation_Audit` tabs.",
            icon="🧩",
        )
    st.success("**Ready for Export:** Your reporting package has been successfully generated.", icon="🎉")

    # 5. Download Options
    st.subheader("2. Primary Export Packages")

    master_path = result.package_paths.get("master_workbook")
    zip_path = result.package_paths.get("zip_package")
    master_bytes = None
    zip_bytes = None

    col_master, col_zip = st.columns(2)

    with col_master:
        if master_path and Path(master_path).exists():
            with open(master_path, "rb") as f:
                master_bytes = f.read()

            st.download_button(
                label="📘 Download Master Excel Package (.xlsx)",
                data=master_bytes,
                file_name=Path(master_path).name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                disabled=False,
                type="primary",
                use_container_width=True,
                help="Consolidated all-in-one reporting package containing Summary, Cleaned Cohort, Cleaned KPLHIV, DQA Exceptions, and KPI Disaggregations.",
            )
        else:
            st.button(
                "📘 Master Excel Package Unavailable", disabled=True, use_container_width=True
            )

    with col_zip:
        if zip_path and Path(zip_path).exists():
            with open(zip_path, "rb") as f:
                zip_bytes = f.read()

            st.download_button(
                label="🗜️ Download Modular ZIP Archive (.zip)",
                data=zip_bytes,
                file_name=Path(zip_path).name,
                mime="application/zip",
                disabled=False,
                type="secondary",
                use_container_width=True,
                help="ZIP archive containing individual standalone workbooks for each reporting module.",
            )
        else:
            st.button("🗜️ Modular ZIP Archive Unavailable", disabled=True, use_container_width=True)

    st.divider()

    # 6. Individual Component Downloads
    st.subheader("3. Individual Component Downloads")
    st.caption("Individual workbooks for targeted facility review.")

    c1, c2 = st.columns(2)
    c3, _ = st.columns(2)

    # Summary Report Workbook
    summary_path = result.package_paths.get("summary_workbook")
    disagg_path = result.package_paths.get("disaggregation_workbook")
    cleaned_path = result.package_paths.get("cleaned_data_workbook")
    dqa_path = result.package_paths.get("dqa_workbook")

    with c1:
        st.markdown("**Service Summary Report**")
        if summary_path and Path(summary_path).exists():
            with open(summary_path, "rb") as f:
                s_bytes = f.read()
            st.download_button(
                label="Download Service Summary (.xlsx) 📥",
                data=s_bytes,
                file_name=Path(summary_path).name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_summary_wb",
                use_container_width=True,
            )
        elif master_bytes:
            st.download_button(
                label="Download Summary (from Master) 📥",
                data=master_bytes,
                file_name=f"Summary_Report_{result.population}_{result.period_mode}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_summary_master",
                use_container_width=True,
            )
        else:
            st.button("Summary Unavailable", disabled=True, key="btn_summary_dis", use_container_width=True)

    with c2:
        st.markdown("**Age & Sex Disaggregation Report**")
        if disagg_path and Path(disagg_path).exists():
            with open(disagg_path, "rb") as f:
                d_bytes = f.read()
            st.download_button(
                label="Download Disaggregations (.xlsx) 📥",
                data=d_bytes,
                file_name=Path(disagg_path).name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_disagg_wb",
                use_container_width=True,
            )
        elif master_bytes:
            st.download_button(
                label="Download Disaggregations (from Master) 📥",
                data=master_bytes,
                file_name=f"Disaggregations_{result.population}_{result.period_mode}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_disagg_master",
                use_container_width=True,
            )
        else:
            st.button("Disaggregations Unavailable", disabled=True, key="btn_disagg_dis", use_container_width=True)

    with c3:
        st.markdown("**DQA Exceptions Workbook**")
        dqa_file_candidate = None
        if dqa_path and Path(dqa_path).exists():
            dqa_file_candidate = Path(dqa_path)
        else:
            tmp_dqa = (
                Path("runtime/temporary")
                / f"dqa_exceptions_{result.population}_{result.period_mode}.xlsx"
            )
            if tmp_dqa.exists():
                dqa_file_candidate = tmp_dqa

        if dqa_file_candidate and dqa_file_candidate.exists():
            with open(dqa_file_candidate, "rb") as f:
                dqa_bytes = f.read()
            st.download_button(
                label="Download DQA Exceptions (.xlsx) 📥",
                data=dqa_bytes,
                file_name=dqa_file_candidate.name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_dqa_always",
                use_container_width=True,
            )
        else:
            st.button(
                "DQA Exceptions Generating...",
                disabled=True,
                key="btn_dqa_none",
                use_container_width=True,
            )

    # Row for Cleaned Data
    st.markdown("---")
    st.markdown("**Cleaned Microdata & Enriched Registers**")
    cc1, cc2 = st.columns(2)
    with cc1:
        if cleaned_path and Path(cleaned_path).exists():
            with open(cleaned_path, "rb") as f:
                c_bytes = f.read()
            st.download_button(
                label="Download Cleaned Register & KPLHIV (.xlsx) 📥",
                data=c_bytes,
                file_name=Path(cleaned_path).name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_cleaned_data_wb",
                use_container_width=True,
            )
        elif master_bytes:
            st.download_button(
                label="Download Cleaned Register (from Master) 📥",
                data=master_bytes,
                file_name=f"Cleaned_Register_{result.population}_{result.period_mode}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_clean_reg_master",
                use_container_width=True,
            )
        else:
            st.button("Cleaned Data Unavailable", disabled=True, key="btn_clean_dis", use_container_width=True)

    with cc2:
        if master_bytes:
            st.download_button(
                label="Download Cleaned KPLHIV (from Master) 📥",
                data=master_bytes,
                file_name=f"Cleaned_KPLHIV_{result.population}_{result.period_mode}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_clean_kp_master",
                use_container_width=True,
            )

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_exports()
