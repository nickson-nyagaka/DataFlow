"""TCS Regional Review — Multi-SR consolidation, Region assignment, validation, and summary generation."""

from __future__ import annotations

import streamlit as st

from core.tcs.consolidator import consolidate_tcs_batch
from core.tcs.inspector import inspect_tcs_workbook
from core.tcs.models import (
    TCS_MONTH_NAMES,
    TCS_REGION_OPTIONS,
    TCS_REPORTING_PERIOD_OPTIONS,
    TCSContext,
    TCSWorkflowMode,
)
from core.tcs.period_resolver import detect_available_periods
from core.tcs.processor import run_tcs_analysis
from core.tcs.validator import validate_tcs_batch
from core.upload_limits import (
    UPLOAD_LIMIT_CAPTION,
    get_widget_max_upload_mb,
    uploaded_file_size_bytes,
    validate_total_upload_size,
    validate_upload_size,
)
from ui.tcs.components import (
    persist_tcs_uploads,
    render_tcs_analysis_results,
    render_tcs_column_resolution_notices,
    render_tcs_html_table,
)
from ui.theme import footer_html, hero_html, inject_theme, section_container

_STATE_KEY = "tcs_regional_state"


def _get_state() -> dict:
    if _STATE_KEY not in st.session_state:
        st.session_state[_STATE_KEY] = {
            "files_fp": None,
            "saved_files": [],
            "header_maps": [],
            "ctx_key": None,
            "validation_report": None,
            "consolidation_result": None,
            "analysis_result": None,
        }
    return st.session_state[_STATE_KEY]


def render_tcs_regional_review() -> None:
    inject_theme()
    state = _get_state()

    st.markdown(
        hero_html(
            title="TCS — Regional Review (Multi-SR Consolidation)",
            subtitle="Select Region, upload multiple SR TCS trackers, validate independently, consolidate, and generate TCS Summary",
            eyebrow="TREATMENT CARE AND SUPPORT • REGIONAL REVIEW",
            badges=[
                ("🌍 Multi-SR Consolidation", "green"),
                ("📍 Auto-Populate Region", "red"),
                ("📅 Excel-Date Period Detection", "charcoal"),
            ],
        ),
        unsafe_allow_html=True,
    )

    # STEP 1 — Region Selection (SR datasets do not have a Region column; never pre-populated)
    with section_container("sec_tcs_reg_context"):
        st.subheader("Step 1 — Select Region")
        region_sel = st.selectbox(
            "Region (populated onto all SR datasets)",
            options=list(TCS_REGION_OPTIONS),
            index=None,
            placeholder="Select Region (COR, LER, NRR, NER, WKR)...",
            key="tcs_reg_region_sel",
            help="SR TCS submissions typically omit the Region column. Select the Region before uploading SR workbooks.",
        )
        if not region_sel:
            st.info("Select a **Region** above to unlock Step 2 (Upload SR TCS Workbooks).", icon="📍")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

    # STEP 2 — Upload Multiple SR TCS Workbooks
    with section_container("sec_tcs_reg_upload"):
        st.subheader("Step 2 — Upload SR TCS Workbooks")
        st.caption(UPLOAD_LIMIT_CAPTION)

        uploaded_list = st.file_uploader(
            f"Upload SR TCS workbooks for {region_sel}",
            type=["xlsb", "xlsx", "xlsm", "xls"],
            accept_multiple_files=True,
            key="tcs_reg_uploader",
            max_upload_size=get_widget_max_upload_mb(),
        )

        if not uploaded_list:
            state["files_fp"] = None
            state["saved_files"] = []
            state["header_maps"] = []
            state["validation_report"] = None
            state["consolidation_result"] = None
            state["analysis_result"] = None
            st.info("Upload one or more SR TCS workbooks above to detect reporting months and validate.")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        oversized = False
        size_pairs: list[tuple[str, int]] = []
        for uf in uploaded_list:
            sz = uploaded_file_size_bytes(uf)
            ok_sz, err_sz = validate_upload_size(uf.name, sz)
            if not ok_sz:
                st.error(err_sz, icon="🚫")
                oversized = True
            else:
                size_pairs.append((uf.name, sz))
        tot_ok, tot_err = validate_total_upload_size(size_pairs)
        if not tot_ok:
            st.error(tot_err, icon="🚫")
            oversized = True
        if oversized:
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        saved_files, fp = persist_tcs_uploads(list(uploaded_list))
        if state["files_fp"] != fp:
            state["files_fp"] = fp
            state["saved_files"] = saved_files
            state["validation_report"] = None
            state["consolidation_result"] = None
            state["analysis_result"] = None
            with st.spinner("Inspecting Excel month-date headers across uploaded SR workbooks..."):
                state["header_maps"] = [inspect_tcs_workbook(p) for _n, p, _s, _h in saved_files]

        render_tcs_html_table(
            [
                {
                    "Filename": name,
                    "Size": f"{sz / (1024 * 1024):.2f} MB",
                    "SHA-256 (prefix)": fh[:12],
                    "Detected Months": ", ".join(
                        f"{TCS_MONTH_NAMES[m]} {y}" for y, m in hm.detected_month_years[:4]
                    )
                    + (f" (+{len(hm.detected_month_years) - 4} more)" if len(hm.detected_month_years) > 4 else ""),
                }
                for (name, _p, sz, fh), hm in zip(saved_files, state["header_maps"], strict=False)
            ],
            table_key="tcs_reg_inventory",
        )

    # STEP 3 — Select Reporting Period & Validate All SRs
    with section_container("sec_tcs_reg_validate"):
        st.subheader("Step 3 — Select Reporting Period & Validate All SR Workbooks")
        union_years: dict[str, set[int]] = {"July–December": set(), "January–June": set()}
        for hm in state["header_maps"]:
            av = detect_available_periods(hm)
            for k, yrs in av.items():
                union_years[k].update(yrs)

        c_p, c_y = st.columns(2)
        with c_p:
            period_sel = st.selectbox(
                "Reporting Period",
                options=list(TCS_REPORTING_PERIOD_OPTIONS),
                index=0,
                key="tcs_reg_period_sel",
            )
        years_for_p = sorted(union_years.get(period_sel, set()))
        with c_y:
            if not years_for_p:
                st.error(
                    f"No months belonging to **{period_sel}** were detected in the uploaded workbooks.",
                    icon="🚫",
                )
                st.markdown(footer_html(), unsafe_allow_html=True)
                return
            if len(years_for_p) == 1:
                year_sel = years_for_p[0]
                st.text_input(
                    "Reporting Year (auto-detected from workbook dates)",
                    value=str(year_sel),
                    disabled=True,
                    key="tcs_reg_year_auto",
                )
            else:
                year_sel = st.selectbox(
                    "Reporting Year",
                    options=years_for_p,
                    key="tcs_reg_year_sel",
                )

        ctx = TCSContext(
            mode=TCSWorkflowMode.REGIONAL,
            reporting_period=period_sel,
            reporting_year=int(year_sel),
            region=region_sel,
        )
        ctx_key = (fp, ctx.region, ctx.reporting_period, ctx.reporting_year)
        if state["ctx_key"] != ctx_key:
            state["ctx_key"] = ctx_key
            state["validation_report"] = None
            state["consolidation_result"] = None
            state["analysis_result"] = None

        if st.button(
            f"🔍 Validate All {len(saved_files)} SR Workbook(s)",
            type="primary",
            use_container_width=True,
            key="tcs_reg_btn_validate",
        ):
            with st.spinner("Validating each SR TCS workbook independently..."):
                pairs = [(n, p) for n, p, _s, _h in saved_files]
                hmap_lookup = {
                    n: hm
                    for (n, _p, _s, _h), hm in zip(saved_files, state["header_maps"], strict=False)
                }
                rep = validate_tcs_batch(pairs, ctx, precomputed_header_maps=hmap_lookup)
                state["validation_report"] = rep
                state["consolidation_result"] = None
                state["analysis_result"] = None
            st.rerun()

        rep = state.get("validation_report")
        if rep is None:
            st.info("Click **Validate All SR Workbooks** above to unlock consolidation.")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        render_tcs_html_table(
            [
                {
                    "Filename": fr.file_name,
                    "Status": "✅ PASS" if fr.passed else "❌ FAIL",
                    "SR Name(s)": ", ".join(fr.sr_names_detected) or "—",
                    "Has Region Col": "Yes" if (fr.period_plan and fr.period_plan.source_has_region_col) else f"No (→ {region_sel})",
                    "Unnamed Recovered": fr.total_recovered_unnamed_cols,
                    "Alien Dropped": fr.total_dropped_alien_cols,
                    "Valid CCC Rows": fr.valid_ccc_rows,
                    "Latest Status Month": fr.latest_populated_month or "None",
                    "Issues": len(fr.issues),
                }
                for fr in rep.file_results
            ],
            table_key="tcs_reg_validation",
        )

        render_tcs_column_resolution_notices(rep)

        if not rep.all_passed:
            st.error(
                "**Consolidation Blocked (All-or-Nothing Validation Gate):** "
                "Resolve or remove the failing SR workbook(s) below before proceeding.",
                icon="🚫",
            )
            render_tcs_html_table(
                [
                    {
                        "Filename": i.file_name,
                        "Failed Check": i.check_name,
                        "Expected": i.expected,
                        "Actual": i.actual,
                        "Recommended Action": i.corrective_action,
                    }
                    for i in rep.blocking_issues
                ],
                table_key="tcs_reg_errors",
            )
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        st.success(
            f"**All {len(rep.file_results)} SR workbook(s) passed validation** for **{region_sel} ({ctx.period_label})**.",
            icon="✅",
        )

    # STEP 4 — Consolidate, Reconcile & Generate Summary
    with section_container("sec_tcs_reg_consolidate"):
        st.subheader("Step 4 — Consolidate SR Datasets & Generate TCS Summary")
        if st.button(
            f"🧩 Consolidate & Generate {ctx.summary_title}",
            type="primary",
            use_container_width=True,
            key="tcs_reg_btn_consolidate",
        ):
            with st.spinner("Consolidating SR datasets, dropping CCC+DOB duplicates, and computing TCS Summary..."):
                pairs = [(n, p) for n, p, _s, _h in saved_files]
                cons = consolidate_tcs_batch(pairs, rep)
                res = run_tcs_analysis(
                    cons.consolidated_df,
                    cons.selected_blocks,
                    ctx,
                    prior_dqa_rows=cons.dqa_gap_rows,
                    reconciliation_rows=cons.reconciliation_rows,
                    advisories=cons.advisories,
                    source_files=[
                        {"file_name": n, "sha256": fh, "size_bytes": sz}
                        for n, _p, sz, fh in saved_files
                    ],
                    already_deduplicated=True,
                )
                state["consolidation_result"] = cons
                state["analysis_result"] = res
            st.rerun()

        cons = state.get("consolidation_result")
        if cons is not None:
            st.markdown("#### Per-SR Reconciliation Summary")
            render_tcs_html_table(cons.reconciliation_df(), table_key="tcs_reg_recon")

    res = state.get("analysis_result")
    if res is not None:
        render_tcs_analysis_results(res, key_prefix="tcs_reg")

    st.markdown(footer_html(), unsafe_allow_html=True)


render_tcs_regional_review()
