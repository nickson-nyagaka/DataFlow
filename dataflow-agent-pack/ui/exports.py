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
from ui.period_cache import (
    get_cached_display_analytics,
    get_cached_period_kpi,
    get_cached_period_summary,
    result_fingerprint,
)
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

    st.session_state["period_mode"] = selected_period

    fp = result_fingerprint(result)
    orig_period = (result.period_mode or "SEM").upper()

    # Seed initial export bundle cache for processed result so switching back is instant
    init_bundle_key = (
        f"_export_bundle_{fp}_{result.population}_{orig_period}_{mask_ident}"
    )
    if init_bundle_key not in st.session_state and result.package_paths:
        st.session_state[init_bundle_key] = (
            result.summary_df,
            result.package_paths,
            result.display_analytics,
        )

    # Lightweight period-specific summary & analytics (no automatic 186k Excel/ZIP rebuild on dropdown change)
    period_summary_df = get_cached_period_summary(result, selected_period)
    period_kpi_df = get_cached_period_kpi(result, selected_period)
    period_disp = get_cached_display_analytics(
        res=result,
        period_mode=selected_period,
        filtered_summary=period_summary_df,
        filtered_reg=result.cleaned_register,
        filtered_kp=result.cleaned_kplhiv,
        filtered_kpi=period_kpi_df,
        filtered_total_cohort=result.total_cohort,
        filtered_active_kplhiv=result.active_kplhiv,
    )

    bundle_key = f"_export_bundle_{fp}_{result.population}_{selected_period}_{mask_ident}"
    if bundle_key in st.session_state:
        _, active_package_paths, _ = st.session_state[bundle_key]
    else:
        # Prepare lightweight standalone summary workbook without rebuilding full Master/ZIP
        summary_wb_key = f"_export_summary_wb_{fp}_{result.population}_{selected_period}"
        if summary_wb_key not in st.session_state or not Path(st.session_state[summary_wb_key]).is_file():
            import openpyxl

            from reporting.excel_exporter import export_summary_sheet
            from reporting.template_manager import get_template_manager

            manager = get_template_manager()
            layout = manager.get_layout_for(result.population, selected_period)
            s_name = manager.get_sheet_name_for(result.population, selected_period)
            out_summary = Path("runtime/exports") / f"01_Summary_{result.population.upper()}_{selected_period}.xlsx"
            out_summary.parent.mkdir(parents=True, exist_ok=True)
            wb = openpyxl.Workbook()
            if wb.active is not None:
                wb.remove(wb.active)
            export_summary_sheet(wb, s_name, period_summary_df, layout, config=manager)
            wb.save(out_summary)
            wb.close()
            st.session_state[summary_wb_key] = out_summary

        active_package_paths = {
            "summary_workbook": st.session_state[summary_wb_key],
            "cleaned_data_workbook": (result.package_paths or {}).get("cleaned_data_workbook"),
            "dqa_workbook": (result.package_paths or {}).get("dqa_workbook"),
        }

    st.divider()
    if str(result.population).upper() == "CONSOLIDATED":
        st.info(
            "**Consolidated Multi-Typology KP Output:** All generated workbooks and ZIP archives are labeled "
            "`CONSOLIDATED` (covering FSW, MSM, PWID, TG, and VP) and include `Typology_Summary` & "
            "`Consolidation_Audit` tabs.",
            icon="🧩",
        )

    master_path = active_package_paths.get("master_workbook")
    zip_path = active_package_paths.get("zip_package")
    package_built = bool(master_path and Path(master_path).exists() and zip_path and Path(zip_path).exists())

    if package_built:
        st.success(f"**Ready for Export ({selected_period}):** Reporting package is available for download.", icon="🎉")
    else:
        st.info(
            f"**{selected_period} Summary Ready:** Period summary preview and Service Summary export updated instantly. "
            f"Click below to assemble the full `{selected_period}` Master Excel & ZIP package on demand.",
            icon="⚡",
        )
        if st.button(
            f"📦 Generate Full {selected_period} Master Excel & ZIP Package",
            type="primary",
            key=f"btn_generate_pkg_{selected_period}",
            use_container_width=True,
        ):
            with st.spinner(f"Assembling full {result.population} ({selected_period}) Master Excel & ZIP package..."):
                from reporting.package_builder import build_reporting_package

                dqa_exc_df = result.dqa_results.exceptions_df if result.dqa_results else None
                extra_sheets = None
                if str(result.population).upper() == "CONSOLIDATED":
                    extra_sheets = {}
                    if period_disp.get("typology_breakdown"):
                        import pandas as _pd

                        extra_sheets["Typology_Summary"] = _pd.DataFrame(period_disp["typology_breakdown"])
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
                    precomputed_summary=period_summary_df,
                    reuse_static_workbooks=True,
                )
                st.session_state[bundle_key] = (period_summary_df, new_package_paths, period_disp)
                st.rerun()

    # 5. Download Options
    st.subheader("2. Primary Export Packages")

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
                f"📘 Generate {selected_period} Package Above to Download Master Excel",
                disabled=True,
                use_container_width=True,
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
            st.button(
                f"🗜️ Generate {selected_period} Package Above to Download ZIP",
                disabled=True,
                use_container_width=True,
            )

    st.divider()

    # 6. Individual Component Downloads
    st.subheader("3. Individual Component Downloads")
    st.caption("Individual workbooks for targeted facility review.")

    c1, c2 = st.columns(2)
    c3, _ = st.columns(2)

    # Summary Report Workbook
    summary_path = active_package_paths.get("summary_workbook")
    disagg_path = active_package_paths.get("disaggregation_workbook")
    cleaned_path = active_package_paths.get("cleaned_data_workbook")
    dqa_path = active_package_paths.get("dqa_workbook")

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
                file_name=f"Summary_Report_{result.population}_{selected_period}.xlsx",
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
                file_name=f"Disaggregations_{result.population}_{selected_period}.xlsx",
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
                file_name=f"Cleaned_Register_{result.population}_{selected_period}.xlsx",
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
                file_name=f"Cleaned_KPLHIV_{result.population}_{selected_period}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="btn_clean_kp_master",
                use_container_width=True,
            )

    # 7. Publish to Power BI (Consolidated KVP SEM only)
    st.divider()
    st.subheader("4. Publish to Power BI")
    st.caption("Publish validated Consolidated KVP (SEM) Register & Summary to Power BI Desktop.")

    from core.powerbi import (
        DatasetLockError,
        PowerBIValidationError,
        PublicationError,
        PublicationFileLockError,
        check_kvp_publish_readiness,
        get_kvp_publication_status,
        publish_kvp_pipeline_result,
    )

    readiness = check_kvp_publish_readiness(result)
    pbi_status = get_kvp_publication_status()
    latest_manifest = pbi_status.get("manifest")

    col_pbi_1, col_pbi_2, col_pbi_3, col_pbi_4 = st.columns(4)
    with col_pbi_1:
        st.metric("Readiness", "Ready" if readiness.ready else "Not Eligible")
    with col_pbi_2:
        st.metric(
            "Latest Status",
            "Published" if pbi_status["has_latest"] else "None",
        )
    with col_pbi_3:
        st.metric(
            "Reporting Period",
            latest_manifest.reporting_period if latest_manifest else "SEM",
        )
    with col_pbi_4:
        sync_state = latest_manifest.onedrive_sync.status.upper() if latest_manifest else "N/A"
        st.metric("OneDrive Sync", sync_state)

    if latest_manifest:
        st.caption(
            f"**Last Publication:** `{latest_manifest.publication_timestamp}` | "
            f"**Version ID:** `{latest_manifest.publication_id}` | "
            f"**Validation:** `{latest_manifest.validation_status}` | "
            f"**Rows:** `{latest_manifest.register_row_count:,}`"
        )

    if pbi_status.get("is_locked"):
        st.warning("A KVP Power BI publication is currently active.", icon="⏳")

    if not readiness.ready:
        for reason in readiness.reasons:
            st.info(reason, icon="ℹ️")
    else:
        for warn in readiness.warnings:
            st.warning(warn, icon="⚠️")

        confirm_replace = True
        if pbi_status["has_latest"]:
            confirm_replace = st.checkbox(
                "Approve replacing the current Power BI Latest KVP dataset (previous version will be archived in Historical).",
                value=False,
                key="chk_confirm_kvp_pbi_replace",
            )

        if st.button(
            "🚀 Publish Consolidated KVP to Power BI",
            type="primary",
            disabled=(not confirm_replace or bool(pbi_status.get("is_locked"))),
            key="btn_publish_kvp_powerbi",
            use_container_width=True,
        ):
            with st.spinner("Validating, staging, and publishing Consolidated KVP to Power BI..."):
                try:
                    pub_res = publish_kvp_pipeline_result(result)
                    st.success(
                        f"**Published KVP to Power BI:** `{pub_res.publication_id}` "
                        f"({pub_res.manifest.register_row_count:,} register rows). "
                        "You may now refresh Power BI Desktop.",
                        icon="✅",
                    )
                except DatasetLockError as exc:
                    st.warning(f"Publication already in progress: {exc}", icon="🔒")
                except PublicationFileLockError as exc:
                    st.error(
                        f"File locked (`{exc.locked_file.name}`): {exc}\n\n"
                        "Close Power BI Desktop or Excel if open and retry.",
                        icon="🔒",
                    )
                except (PowerBIValidationError, PublicationError, ValueError) as exc:
                    st.error(f"Power BI publication failed: {exc}", icon="❌")

    from ui.powerbi_widgets import render_powerbi_history_section

    render_powerbi_history_section("KVP")

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_exports()
