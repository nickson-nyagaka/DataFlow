"""TCS National Review — Single-workbook ingestion, dynamic period detection, and summary generation."""

from __future__ import annotations

import streamlit as st

from core.tcs.inspector import inspect_tcs_workbook
from core.tcs.models import (
    TCS_MONTH_NAMES,
    TCS_REPORTING_PERIOD_OPTIONS,
    TCSContext,
    TCSWorkflowMode,
)
from core.tcs.period_resolver import detect_available_periods
from core.tcs.processor import extract_canonical_tcs_frame, run_tcs_analysis
from core.tcs.validator import validate_tcs_batch
from core.upload_limits import (
    UPLOAD_LIMIT_CAPTION,
    get_widget_max_upload_mb,
    uploaded_file_size_bytes,
    validate_upload_size,
)
from ui.tcs.components import (
    persist_tcs_uploads,
    render_tcs_analysis_results,
    render_tcs_column_resolution_notices,
    render_tcs_html_table,
)
from ui.theme import footer_html, hero_html, inject_theme, section_container

_STATE_KEY = "tcs_national_state"


def _get_state() -> dict:
    if _STATE_KEY not in st.session_state:
        st.session_state[_STATE_KEY] = {
            "file_fp": None,
            "saved_file": None,
            "header_map": None,
            "ctx_key": None,
            "validation_report": None,
            "analysis_result": None,
        }
    return st.session_state[_STATE_KEY]


def render_tcs_national_review() -> None:
    inject_theme()
    state = _get_state()

    st.markdown(
        hero_html(
            title="TCS — National Review",
            subtitle="Inspect Excel date headers, select reporting period, validate, and generate TCS Summary",
            eyebrow="TREATMENT CARE AND SUPPORT • NATIONAL REVIEW",
            badges=[
                ("🇰🇪 National Review", "red"),
                ("📅 Dynamic Excel-Date Detection", "green"),
                ("📈 Latest Populated Month Retention", "charcoal"),
            ],
        ),
        unsafe_allow_html=True,
    )

    # STEP 1 — Upload TCS Workbook
    with section_container("sec_tcs_nat_upload"):
        st.subheader("Step 1 — Upload TCS Dataset")
        st.caption(UPLOAD_LIMIT_CAPTION)

        uploaded = st.file_uploader(
            "Upload TCS workbook (.xlsb, .xlsx, .xlsm, .xls)",
            type=["xlsb", "xlsx", "xlsm", "xls"],
            accept_multiple_files=False,
            key="tcs_nat_uploader",
            max_upload_size=get_widget_max_upload_mb(),
        )

        if uploaded is None:
            state["file_fp"] = None
            state["saved_file"] = None
            state["header_map"] = None
            state["validation_report"] = None
            state["analysis_result"] = None
            st.info("Upload a TCS workbook above to inspect its reporting-month headers.")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        sz = uploaded_file_size_bytes(uploaded)
        ok_sz, err_sz = validate_upload_size(uploaded.name, sz)
        if not ok_sz:
            st.error(err_sz, icon="🚫")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        saved_list, fp = persist_tcs_uploads([uploaded])
        if state["file_fp"] != fp:
            state["file_fp"] = fp
            state["saved_file"] = saved_list[0]
            state["validation_report"] = None
            state["analysis_result"] = None
            with st.spinner("Inspecting Excel month-date headers and Register structure..."):
                state["header_map"] = inspect_tcs_workbook(saved_list[0][1])

        hmap = state["header_map"]
        if hmap is None or not hmap.register_sheet:
            st.error(
                f"Could not find the `Register` worksheet in `{uploaded.name}` "
                f"(sheets found: {hmap.sheet_names if hmap else 'none'}).",
                icon="🚫",
            )
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        detected_str = ", ".join(
            f"{TCS_MONTH_NAMES[m]} {y}" for y, m in hmap.detected_month_years
        ) or "None detected"
        st.success(
            f"**Workbook Inspected:** `{uploaded.name}` (`{hmap.register_sheet}`, "
            f"Header Row {hmap.header_row_1based}, {hmap.max_col} columns)\n\n"
            f"**Detected Reporting Months (from Excel date headers):** `{detected_str}`",
            icon="📅",
        )

    # STEP 2 — Select Reporting Period (year auto-resolved from actual workbook dates)
    with section_container("sec_tcs_nat_period"):
        st.subheader("Step 2 — Select Reporting Period")
        avail = detect_available_periods(hmap)
        period_sel = st.selectbox(
            "Reporting Period",
            options=list(TCS_REPORTING_PERIOD_OPTIONS),
            index=0,
            key="tcs_nat_period_sel",
        )
        years_for_p = avail.get(period_sel, [])
        if not years_for_p:
            st.error(
                f"No months belonging to **{period_sel}** were found in this workbook.",
                icon="🚫",
            )
            st.markdown(footer_html(), unsafe_allow_html=True)
            return
        if len(years_for_p) == 1:
            year_sel = years_for_p[0]
        else:
            year_sel = st.selectbox(
                "Multiple years detected for this period — select Reporting Year",
                options=years_for_p,
                key="tcs_nat_year_sel",
            )

        ctx = TCSContext(
            mode=TCSWorkflowMode.NATIONAL,
            reporting_period=period_sel,
            reporting_year=int(year_sel),
        )
        ctx_key = (fp, ctx.reporting_period, ctx.reporting_year)
        if state["ctx_key"] != ctx_key:
            state["ctx_key"] = ctx_key
            state["validation_report"] = None
            state["analysis_result"] = None

        st.caption(f"Target summary output: **`{ctx.summary_filename}`**")

    # STEP 3 — Validate & Process
    with section_container("sec_tcs_nat_validate"):
        st.subheader("Step 3 — Validate & Generate TCS Summary")
        if st.button(
            f"🔍 Validate & Run TCS Analysis ({ctx.period_label})",
            type="primary",
            use_container_width=True,
            key="tcs_nat_btn_run",
        ):
            fname, fpath, fsz, fhash = state["saved_file"]
            with st.spinner(f"Validating workbook and computing {ctx.summary_title}..."):
                rep = validate_tcs_batch(
                    [(fname, fpath)],
                    ctx,
                    precomputed_header_maps={fname: hmap},
                )
                state["validation_report"] = rep
                if rep.all_passed:
                    fr = rep.file_results[0]
                    assert fr.header_map is not None and fr.period_plan is not None
                    df_canon = (
                        fr.extracted_df
                        if fr.extracted_df is not None
                        else extract_canonical_tcs_frame(fpath, fr.header_map, fr.period_plan)[0]
                    )
                    res = run_tcs_analysis(
                        df_canon,
                        fr.period_plan.selected_blocks,
                        ctx,
                        advisories=fr.advisories,
                        source_files=[{"file_name": fname, "sha256": fhash, "size_bytes": fsz}],
                    )
                    state["analysis_result"] = res
                else:
                    state["analysis_result"] = None
            st.rerun()

        rep = state.get("validation_report")
        if rep is None:
            st.info("Click **Validate & Run TCS Analysis** above to validate and generate the summary.")
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

        render_tcs_column_resolution_notices(rep)

        if not rep.all_passed:
            st.error("Validation failed. Resolve the issue(s) below before processing.", icon="🚫")
            render_tcs_html_table(
                [
                    {
                        "Filename": i.file_name,
                        "Check": i.check_name,
                        "Expected": i.expected,
                        "Actual": i.actual,
                        "Recommended Action": i.corrective_action,
                    }
                    for i in rep.blocking_issues
                ],
                table_key="tcs_nat_errors",
            )
            st.markdown(footer_html(), unsafe_allow_html=True)
            return

    res = state.get("analysis_result")
    if res is not None:
        render_tcs_analysis_results(res, key_prefix="tcs_nat")

    st.markdown(footer_html(), unsafe_allow_html=True)


render_tcs_national_review()
