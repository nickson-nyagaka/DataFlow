"""Regional Review — KP Multi-SR Data Consolidation Streamlit Workflow.

Implements the approved 8-stage progressive workflow:
1. Consolidation Context (Reporting Period, Region, Typology — AGYW & TCS disabled)
2. Upload Multiple SR Workbooks (with Cloud/Local size guardrails)
3. All-or-Nothing Validation Gate (Schema, Month Blocks, Typology, Region, Formulas, 1-per-SR)
4. Period Transformation Preview (655 -> 337 Register + 72 -> 72 KPLHIV + Region assignment)
5. Consolidation & Reconciliation Preview (Per-SR counts, Dropped Duplicate UICs, DQA Gaps)
6. Approve & Process into Existing DataFlow Pipeline (snake_case cleaning, DQA, analytics)
7. DQA, Dashboard & Analytics (seamless handoff to existing DataFlow pages)
8. Export Consolidated Regional Workbook (<Region> <Typology> <Period>.xlsx in KP_TEMPLATE.xlsx)
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any

_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import streamlit as st  # noqa: E402

from core.runner import safe_upload_name  # noqa: E402
from core.sr_consolidation import (  # noqa: E402
    REGION_OPTIONS,
    REPORTING_PERIOD_OPTIONS,
    TYPOLOGY_OPTIONS,
    SRConsolidationContext,
    SRWorkflowState,
    consolidate_sr_batch,
    export_consolidated_sr_workbook,
    run_regional_review_pipeline,
    validate_sr_batch,
)
from core.upload_limits import (  # noqa: E402
    UPLOAD_LIMIT_CAPTION,
    get_widget_max_upload_mb,
    uploaded_file_size_bytes,
    validate_total_upload_size,
    validate_upload_size,
)
from core.workflow_manager import WorkflowStage  # noqa: E402
from ui.download_helpers import (  # noqa: E402
    format_file_size,
    render_deferred_download_button,
)
from ui.session import advance_workflow_stage  # noqa: E402
from ui.theme import (  # noqa: E402
    card_container,
    footer_html,
    hero_html,
    inject_theme,
    section_container,
)

_SR_TEMP_DIR = Path("runtime/temporary/sr_consolidation")


def _get_state() -> dict[str, Any]:
    state = st.session_state.get("sr_consolidation")
    if not isinstance(state, dict):
        state = {
            "workflow_state": SRWorkflowState.CONTEXT_SELECTED,
            "context_key": "",
            "files_fingerprint": "",
            "uploaded_paths": [],  # list[tuple[display_name, Path, size_bytes, sha256]]
            "validation_report": None,
            "consolidation_result": None,
            "exported_path": None,
        }
        st.session_state["sr_consolidation"] = state
    return state


def _invalidate_downstream(state: dict[str, Any], *, keep_files: bool = True) -> None:
    """Clear downstream validation, consolidation, and pipeline results when upstream changes."""
    if not keep_files:
        state["uploaded_paths"] = []
        state["files_fingerprint"] = ""
    state["validation_report"] = None
    state["consolidation_result"] = None
    state["exported_path"] = None
    state["workflow_state"] = (
        SRWorkflowState.FILES_UPLOADED
        if (keep_files and state.get("uploaded_paths"))
        else SRWorkflowState.CONTEXT_SELECTED
    )
    st.session_state["pipeline_result"] = None


def _persist_uploaded_files(uploaded_widgets: list[Any]) -> tuple[list[tuple[str, Path, int, str]], str]:
    """Save uploaded SR workbooks to temp storage and return metadata + batch fingerprint."""
    _SR_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    saved: list[tuple[str, Path, int, str]] = []
    fp_hasher = hashlib.sha256()
    for uf in uploaded_widgets:
        raw = uf.getvalue()
        fhash = hashlib.sha256(raw).hexdigest()
        safe = safe_upload_name(uf.name)
        dest = _SR_TEMP_DIR / f"{fhash[:10]}_{safe}"
        if not dest.is_file():
            dest.write_bytes(raw)
        saved.append((uf.name, dest, len(raw), fhash))
        fp_hasher.update(f"{uf.name}:{fhash}".encode())
    return saved, fp_hasher.hexdigest()


def render_sr_consolidation_page() -> None:
    """Render the complete 8-stage Regional Review (KP Multi-SR Consolidation) workflow."""
    inject_theme()
    state = _get_state()

    st.markdown(
        hero_html(
            title="Regional Review — Multi-SR Data Consolidation",
            subtitle=(
                "Consolidate multiple Sub-Recipient (SR) 12-month workbooks into one verified "
                "regional, typology-specific 337-column KP dataset for DQA, analytics, and export."
            ),
            eyebrow="REGIONAL REVIEW & SR CONSOLIDATION",
            badges=[
                ("🌍 Regional SR Consolidation", "green"),
                ("📅 Period-Aware 655 → 337", "charcoal"),
                ("🛡️ All-or-Nothing Validation Gate", "red"),
            ],
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    # =========================================================================
    # STAGE 1 — Consolidation Context
    # =========================================================================
    with section_container("sec_sr_stage1_context"):
        st.subheader("Step 1 — Select Consolidation Context")
        st.caption(
            "Select Reporting Period, Region, and Typology before uploading SR workbooks. "
            "Changing any selection automatically invalidates downstream validation and results."
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            sel_period = st.selectbox(
                "Reporting Period *",
                options=list(REPORTING_PERIOD_OPTIONS),
                index=None,
                placeholder="Select Reporting Period...",
                key="sr_cons_period",
                help="July–December retains Jul–Dec 2026; January–June retains Jan–Jun 2027.",
            )
        with c2:
            sel_region = st.selectbox(
                "Region *",
                options=list(REGION_OPTIONS),
                index=None,
                placeholder="Select Region...",
                key="sr_cons_region",
                help="Assigned to the inserted Region column for every retained record.",
            )
        with c3:
            sel_typology = st.selectbox(
                "Typology *",
                options=list(TYPOLOGY_OPTIONS),
                index=None,
                placeholder="Select Typology...",
                key="sr_cons_typology",
                help="All uploaded SR workbooks must contain records matching this typology only.",
            )

        if not (sel_period and sel_region and sel_typology):
            st.info(
                "Select **Reporting Period**, **Region**, and **Typology** above to unlock Step 2 (SR Workbook Upload)."
            )
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        ctx = SRConsolidationContext(
            reporting_period=str(sel_period),
            region=str(sel_region),
            typology=str(sel_typology),
        )

        # Invalidate downstream results if context changed
        new_ctx_key = f"{ctx.reporting_period}|{ctx.region}|{ctx.typology}"
        if state.get("context_key") and state["context_key"] != new_ctx_key:
            _invalidate_downstream(state, keep_files=True)
        state["context_key"] = new_ctx_key

        if not ctx.is_supported:
            st.warning(
                f"**{ctx.typology} Consolidation Not Yet Enabled:** "
                f"`{ctx.typology}` is included in the selector for roadmap alignment, but "
                "multi-SR consolidation for this typology is scheduled for a future release. "
                "Please select a supported KP typology (`FSW`, `MSM`, `TG`, `PWID`, `FFX`, or `TRUCKERS`).",
                icon="🚧",
            )
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        if ctx.typology in {"FFX", "TRUCKERS"}:
            st.caption(
                f"ℹ️ `{ctx.typology}` is part of the **VP** typology and uses `vp.yaml` indicator rules "
                f"(export filename: `{ctx.export_filename}`)."
            )

    # =========================================================================
    # STAGE 2 — Upload Multiple SR Workbooks
    # =========================================================================
    with section_container("sec_sr_stage2_upload"):
        st.subheader("Step 2 — Upload SR Workbooks")
        st.caption(UPLOAD_LIMIT_CAPTION)

        uploaded_list = st.file_uploader(
            f"Upload {ctx.typology} SR workbooks for {ctx.region} ({ctx.reporting_period})",
            type=["xlsx", "xlsb", "xlsm", "xls"],
            accept_multiple_files=True,
            key="sr_cons_file_uploader",
            max_upload_size=get_widget_max_upload_mb(),
            help="Upload one workbook per SR for the selected typology (KP SR 655-column template).",
        )

        if not uploaded_list:
            if state.get("uploaded_paths"):
                _invalidate_downstream(state, keep_files=False)
            st.info("Upload one or more SR workbooks above to unlock Step 3 (Validation).")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        # Size guardrails (per-file and combined)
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

        saved_files, batch_fp = _persist_uploaded_files(list(uploaded_list))
        if state.get("files_fingerprint") != batch_fp:
            _invalidate_downstream(state, keep_files=True)
            state["uploaded_paths"] = saved_files
            state["files_fingerprint"] = batch_fp
            state["workflow_state"] = SRWorkflowState.FILES_UPLOADED

        # File inventory table
        inv_rows = [
            {
                "Filename": name,
                "Size": f"{sz / (1024 * 1024):.2f} MB",
                "SHA-256 (prefix)": fhash[:12],
                "Status": "Ready for validation",
            }
            for name, _p, sz, fhash in saved_files
        ]
        st.dataframe(inv_rows, use_container_width=True, hide_index=True)

    # =========================================================================
    # STAGE 3 — All-or-Nothing Validation Gate
    # =========================================================================
    with section_container("sec_sr_stage3_validate"):
        st.subheader("Step 3 — Validate All SR Workbooks")
        if st.button(
            "🔍 Validate All Uploaded SR Workbooks",
            type="primary",
            use_container_width=True,
            key="sr_cons_btn_validate",
        ):
            with st.spinner("Validating structure, reporting months, typology, formulas, and SR uniqueness..."):
                pairs = [(name, path) for name, path, _sz, _h in state["uploaded_paths"]]
                report = validate_sr_batch(pairs, ctx)
                state["validation_report"] = report
                state["consolidation_result"] = None
                state["exported_path"] = None
                state["workflow_state"] = (
                    SRWorkflowState.FILES_VALIDATED
                    if report.all_passed
                    else SRWorkflowState.FILES_UPLOADED
                )
            st.rerun()

        report = state.get("validation_report")
        if report is None:
            st.info("Click **Validate All Uploaded SR Workbooks** above to unlock Step 4.")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        # Per-file validation summary table
        val_summary = [
            {
                "Filename": fr.file_name,
                "Status": "✅ PASS" if fr.passed else "❌ FAIL",
                "SR Name(s)": ", ".join(fr.sr_names_detected) or "—",
                "Source Register Cols": fr.source_register_cols,
                "Unnamed Cols Recovered": fr.total_recovered_unnamed_cols,
                "Alien Cols Dropped": fr.total_dropped_alien_cols,
                "Valid Register Rows": fr.valid_register_rows,
                "Valid KPLHIV Rows": fr.valid_kplhiv_rows,
                "Detected Typology": ", ".join(fr.typologies_detected) or "—",
                "Issues": len(fr.issues),
            }
            for fr in report.file_results
        ]
        st.dataframe(val_summary, use_container_width=True, hide_index=True)

        # Prominent auto-resolution notices for unnamed required columns & dropped alien columns
        recovered_notes: list[str] = []
        alien_notes: list[str] = []
        for fr in report.file_results:
            if fr.period_plan and fr.period_plan.recovered_unnamed_cols:
                cols_txt = ", ".join(
                    f"Col {c} → **{hdr}**" for c, hdr in fr.period_plan.recovered_unnamed_cols
                )
                recovered_notes.append(f"- `{fr.file_name}` (**Register**): {cols_txt}")
            if fr.kplhiv_plan and fr.kplhiv_plan.recovered_unnamed_cols:
                cols_txt = ", ".join(
                    f"Col {c} → **{hdr}**" for c, hdr in fr.kplhiv_plan.recovered_unnamed_cols
                )
                recovered_notes.append(f"- `{fr.file_name}` (**KPLHIV**): {cols_txt}")

            dropped_all = []
            if fr.period_plan and fr.period_plan.dropped_alien_cols:
                dropped_all.extend(fr.period_plan.dropped_alien_cols)
            if fr.kplhiv_plan and fr.kplhiv_plan.dropped_alien_cols:
                dropped_all.extend(fr.kplhiv_plan.dropped_alien_cols)
            if dropped_all:
                preview = ", ".join(d.display_label() for d in dropped_all[:6])
                extra = f" (+{len(dropped_all) - 6} more)" if len(dropped_all) > 6 else ""
                alien_notes.append(f"- `{fr.file_name}` ({len(dropped_all)} dropped): {preview}{extra}")

        if recovered_notes:
            st.info(
                "**Unnamed Required Columns Automatically Recovered:**\n\n"
                "The system detected required template column(s) with blank/missing headers, "
                "verified their data observations and template position, and automatically mapped "
                "and restored their official template headers for consolidation:\n"
                + "\n".join(recovered_notes),
                icon="🛠️",
            )
        if alien_notes:
            st.info(
                "**Non-Template (Alien) Columns Automatically Dropped:**\n\n"
                "Extra unnamed or non-template columns were removed so canonical template alignment "
                "is preserved:\n"
                + "\n".join(alien_notes),
                icon="🧹",
            )

        if not report.all_passed:
            st.error(
                "**Consolidation Blocked (All-or-Nothing Validation Gate):** "
                "Fix or remove the failing workbook(s) below before proceeding.",
                icon="🚫",
            )
            err_rows = [
                {
                    "Filename": iss.file_name,
                    "Failed Check": iss.check_name,
                    "Expected": iss.expected,
                    "Actual Detected": iss.actual,
                    "Recommended Action": iss.corrective_action,
                }
                for iss in report.blocking_issues
            ]
            st.dataframe(err_rows, use_container_width=True, hide_index=True)
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        st.success(
            f"**All {len(report.file_results)} SR workbook(s) passed validation** for "
            f"**{ctx.region} — {ctx.typology} ({ctx.reporting_period})**.",
            icon="✅",
        )

    # =========================================================================
    # STAGE 4 — Period Transformation Preview
    # =========================================================================
    with section_container("sec_sr_stage4_preview"):
        st.subheader("Step 4 — Period Transformation Preview")
        first_plan = next((fr.period_plan for fr in report.file_results if fr.period_plan), None)
        if first_plan is not None:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Source Register Columns", f"{report.file_results[0].source_register_cols}")
            m2.metric("Target Canonical Columns", f"{first_plan.output_column_count}")
            m3.metric("Inserted Region", ctx.region)
            m4.metric("Serial Col (`S No.`)", "Removed")

            sel_months = ", ".join(b.month_name for b in first_plan.selected_blocks)
            rem_months = ", ".join(b.month_name for b in first_plan.removed_blocks) or "None"
            st.markdown(
                f"- **Retained 6 Months ({ctx.reporting_period}):** `{sel_months}`\n"
                f"- **Removed 6 Months:** `{rem_months}`\n"
                f"- **KPLHIV Sheet:** `72 columns` (`S/N` replaced with `Region = {ctx.region}`)"
            )
            for fr in report.file_results:
                for adv in fr.advisories:
                    prefix = f"[{fr.file_name}] " if len(report.file_results) > 1 else ""
                    st.caption(f"ℹ️ {prefix}{adv}")

    # =========================================================================
    # STAGE 5 — Consolidation & Reconciliation Preview
    # =========================================================================
    with section_container("sec_sr_stage5_consolidate"):
        st.subheader("Step 5 — Consolidate & Reconcile SR Datasets")
        if st.button(
            "🧩 Build Consolidation & Reconciliation Preview",
            type="primary",
            use_container_width=True,
            key="sr_cons_btn_consolidate",
        ):
            with st.spinner("Transforming selected period, excluding duplicate UICs, and reconciling SRs..."):
                pairs = [(name, path) for name, path, _sz, _h in state["uploaded_paths"]]
                cons_res = consolidate_sr_batch(pairs, report)
                state["consolidation_result"] = cons_res
                state["workflow_state"] = SRWorkflowState.CONSOLIDATION_PREVIEWED
            st.rerun()

        cons_res = state.get("consolidation_result")
        if cons_res is None:
            st.info("Click **Build Consolidation & Reconciliation Preview** above to inspect totals before processing.")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        total_within_dup = sum(r.within_sr_duplicate_uics_dropped for r in cons_res.reconciliation_rows)
        total_cross_dup = sum(r.cross_sr_duplicate_uics_dropped for r in cons_res.reconciliation_rows)
        active_gaps_df = cons_res.dqa_gap_rows
        if active_gaps_df is not None and not active_gaps_df.empty and "rule_id" in active_gaps_df.columns:
            active_gaps_df = active_gaps_df[active_gaps_df["rule_id"] != "SR_UNPARSEABLE_DATE"]
        total_gaps = len(active_gaps_df) if active_gaps_df is not None else 0

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Consolidated SR Workbooks", f"{len(cons_res.reconciliation_rows)}")
        k2.metric("Final Register Records", f"{len(cons_res.consolidated_register):,}")
        k3.metric("Final KPLHIV Records", f"{len(cons_res.consolidated_kplhiv):,}")
        k4.metric("Dropped Dup UICs / DQA Gaps", f"{total_within_dup + total_cross_dup:,} / {total_gaps:,}")

        st.dataframe(cons_res.reconciliation_df(), use_container_width=True, hide_index=True)

        if active_gaps_df is not None and not active_gaps_df.empty:
            with st.expander(
                f"View Regional Review DQA Gaps ({total_gaps:,} flagged — will be carried into Data Quality)",
                expanded=False,
            ):
                st.dataframe(active_gaps_df, use_container_width=True, hide_index=True)

    # =========================================================================
    # STAGE 6 & 8 — Approve, Process into DataFlow Pipeline & Export
    # =========================================================================
    with section_container("sec_sr_stage6_process"):
        st.subheader("Step 6 — Approve, Process & Export Consolidated Regional Dataset")
        col_proc, col_exp = st.columns(2)

        with col_proc:
            with card_container("card_sr_process"):
                st.markdown("#### 🚀 Run Full DataFlow Analytics & DQA")
                st.caption(
                    f"Hands the consolidated `{ctx.export_filename}` dataset into the standard DataFlow "
                    "pipeline (snake_case cleaning, DQA, Dashboard, Analytics, and Reports)."
                )
                if st.button(
                    "Approve & Process Consolidated Dataset",
                    type="primary",
                    use_container_width=True,
                    key="sr_cons_btn_process",
                ):
                    with st.spinner(f"Running full DataFlow pipeline for {ctx.region} {ctx.typology}..."):
                        pipe_res = run_regional_review_pipeline(
                            cons_res,
                            mask_identifiers=bool(st.session_state.get("mask_identifiers", False)),
                        )
                        st.session_state["pipeline_result"] = pipe_res
                        st.session_state["population"] = ctx.population_config_code
                        st.session_state["period_mode"] = "SEM"
                        st.session_state["uploaded_file_name"] = ctx.export_filename
                        st.session_state["uploaded_file_hash"] = pipe_res.input_file_hash
                        state["exported_path"] = cons_res.exported_workbook_path
                        state["workflow_state"] = SRWorkflowState.PROCESSED
                        advance_workflow_stage(WorkflowStage.PROCESSED)
                    st.toast("🎉 Regional consolidated dataset processed!", icon="✅")
                    st.rerun()

        with col_exp:
            with card_container("card_sr_export"):
                st.markdown(f"#### 📥 Export `{ctx.export_filename}`")
                st.caption(
                    "Canonical 337-column Register + 72-column KPLHIV workbook in official "
                    "`KP_TEMPLATE.xlsx` format (Candara font, auto-fitted headers, DD/MM/YYYY dates)."
                )
                exp_path = state.get("exported_path")
                if exp_path is None or not Path(exp_path).is_file():
                    if st.button(
                        f"Generate {ctx.export_filename}",
                        use_container_width=True,
                        key="sr_cons_btn_gen_export",
                    ):
                        with st.spinner(f"Generating {ctx.export_filename}..."):
                            exp_path = export_consolidated_sr_workbook(cons_res)
                            state["exported_path"] = exp_path
                            state["workflow_state"] = SRWorkflowState.EXPORTED
                        st.rerun()
                else:
                    render_deferred_download_button(
                        label=f"Download {ctx.export_filename} 📥",
                        file_path=exp_path,
                        file_name=ctx.export_filename,
                        button_type="primary",
                        key="sr_cons_dl_consolidated",
                    )
                    st.caption(f"Ready on disk: `{Path(exp_path).name}` ({format_file_size(Path(exp_path))})")

        if st.session_state.get("pipeline_result") is not None and state.get("workflow_state") in {
            SRWorkflowState.PROCESSED,
            SRWorkflowState.EXPORTED,
        }:
            st.success(
                f"**Processed & Ready:** `{ctx.region} {ctx.typology} ({ctx.reporting_period})` "
                "is ready for review. Choose a destination below:",
                icon="🎉",
            )
            nav1, nav2, nav3, nav4 = st.columns(4)
            with nav1:
                if st.button(
                    "📋 Data Quality",
                    type="primary",
                    use_container_width=True,
                    key="sr_cons_nav_dqa",
                ):
                    advance_workflow_stage(WorkflowStage.PROCESSED)
                    st.switch_page("ui/data_quality.py")
            with nav2:
                if st.button(
                    "📊 Dashboard",
                    use_container_width=True,
                    key="sr_cons_nav_dashboard",
                ):
                    advance_workflow_stage(WorkflowStage.DQA_REVIEWED)
                    st.switch_page("ui/dashboard.py")
            with nav3:
                if st.button(
                    "📈 Analytics",
                    use_container_width=True,
                    key="sr_cons_nav_analytics",
                ):
                    advance_workflow_stage(WorkflowStage.DASHBOARD_VIEWED)
                    st.switch_page("ui/analytics.py")
            with nav4:
                if st.button(
                    "📥 Export Reports",
                    use_container_width=True,
                    key="sr_cons_nav_exports",
                ):
                    advance_workflow_stage(WorkflowStage.ANALYTICS_VIEWED)
                    st.switch_page("ui/exports.py")

    st.markdown(footer_html(), unsafe_allow_html=True)


if __name__ == "__main__" or st.runtime.exists():
    render_sr_consolidation_page()
