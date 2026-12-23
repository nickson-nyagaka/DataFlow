"""Comprehensive unit, notebook-equivalence, regional consolidation, and Gateway tests for TCS."""

from __future__ import annotations

import datetime
import re
from pathlib import Path

import openpyxl
import pytest

from core.tcs import (
    TCSContext,
    TCSWorkflowMode,
    build_tcs_cleaned_excel_bytes,
    build_tcs_dqa_excel_bytes,
    consolidate_tcs_batch,
    detect_available_periods,
    export_tcs_summary_workbook,
    extract_canonical_tcs_frame,
    inspect_tcs_workbook,
    parse_month_header_value,
    resolve_tcs_period_plan,
    run_tcs_analysis,
    validate_tcs_batch,
)
from core.tcs.models import (
    TCS_DEMOGRAPHIC_HEADERS,
    TCS_MONTHLY_FIELD_LABELS,
    TCS_TRACING_HEADERS,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TCS_SAMPLE_XLSB = PROJECT_ROOT / "reference" / "TCS conphak.xlsb"
DMY_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def _make_synthetic_tcs_xlsx(
    dest: Path,
    rows: list[dict[str, object]],
    *,
    include_region_col: bool = False,
    months: list[datetime.date] | None = None,
    insert_alien_col: bool = False,
    blank_typology_header: bool = False,
) -> Path:
    """Create a realistic synthetic TCS SR workbook (.xlsx) with Row 5 Excel dates & Row 6 headers."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Register"
    ws.cell(1, 1, value="GLOBAL FUND PROGRAM MANAGEMENT UNIT")
    ws.cell(2, 1, value="PLHIV_RETENTION_ADHERENCE TRACKER")

    fixed_hdrs = list(TCS_DEMOGRAPHIC_HEADERS) if include_region_col else list(TCS_DEMOGRAPHIC_HEADERS[1:])
    fixed_hdrs.extend(TCS_TRACING_HEADERS)

    col_cursor = 1
    header_to_col: dict[str, int] = {}
    for h in fixed_hdrs:
        if blank_typology_header and h == "Typology":
            ws.cell(6, col_cursor, value="")
        else:
            ws.cell(6, col_cursor, value=h)
        header_to_col[h] = col_cursor
        col_cursor += 1
        if insert_alien_col and h == "County":
            ws.cell(6, col_cursor, value="Quick Check Col")
            col_cursor += 1

    month_list = months or [
        datetime.date(2026, 7, 1),
        datetime.date(2026, 8, 1),
        datetime.date(2026, 9, 1),
        datetime.date(2026, 10, 1),
        datetime.date(2026, 11, 1),
        datetime.date(2026, 12, 1),
        datetime.date(2027, 1, 1),
        datetime.date(2027, 2, 1),
        datetime.date(2027, 3, 1),
        datetime.date(2027, 4, 1),
        datetime.date(2027, 5, 1),
        datetime.date(2027, 6, 1),
    ]
    month_col_starts: dict[tuple[int, int], int] = {}
    for m_dt in month_list:
        ws.cell(5, col_cursor, value=m_dt)
        ws.cell(5, col_cursor).number_format = "mmm-yy"
        month_col_starts[(m_dt.year, m_dt.month)] = col_cursor
        for lbl in TCS_MONTHLY_FIELD_LABELS:
            ws.cell(6, col_cursor, value=lbl)
            col_cursor += 1

    for r_i, row_data in enumerate(rows, start=7):
        for k, v in row_data.items():
            if k in header_to_col:
                ws.cell(r_i, header_to_col[k], value=v)
            elif isinstance(k, tuple) and len(k) == 3:
                yr, mon, offset = k
                if (yr, mon) in month_col_starts:
                    ws.cell(r_i, month_col_starts[(yr, mon)] + offset, value=v)

    wb.save(dest)
    wb.close()
    return dest


class TestTCSDateAndPeriodParsing:
    def test_parse_excel_dates_and_text_month_headers(self) -> None:
        assert parse_month_header_value(datetime.date(2027, 2, 1)) == (2027, 2)
        assert parse_month_header_value(datetime.datetime(2026, 11, 1, 0, 0)) == (2026, 11)
        # Excel serial 46419 == 2027-02-01
        assert parse_month_header_value(46419) == (2027, 2)
        assert parse_month_header_value("Feb-27") == (2027, 2)
        assert parse_month_header_value("February 2027") == (2027, 2)
        assert parse_month_header_value("2027-02") == (2027, 2)
        assert parse_month_header_value("01-02-2027") == (2027, 2)
        assert parse_month_header_value("Not a month") is None


@pytest.mark.skipif(not TCS_SAMPLE_XLSB.is_file(), reason="reference/TCS conphak.xlsb not present")
class TestTCSNotebookEquivalence:
    def test_golden_reference_matches_consolidated_tcs_notebook_cell40(self, tmp_path: Path) -> None:
        """Exact numerical parity with ConsolidatedTCS.ipynb on reference/TCS conphak.xlsb."""
        hmap = inspect_tcs_workbook(TCS_SAMPLE_XLSB)
        assert hmap.register_sheet == "Register"
        assert hmap.header_row_1based == 6
        assert hmap.max_col == 135

        avail = detect_available_periods(hmap)
        assert avail["July–December"] == [2026]
        assert avail["January–June"] == [2027]

        # 1. July–December 2026 -> dynamically resolves November 2026 (Dec is empty)
        ctx_jd = TCSContext(TCSWorkflowMode.NATIONAL, "July–December", 2026)
        assert ctx_jd.summary_title == "TCS Summary_Jul-Dec 2026"
        assert ctx_jd.summary_filename == "TCS Summary_Jul-Dec 2026.xlsx"

        plan_jd = resolve_tcs_period_plan(hmap, "July–December", 2026)
        assert plan_jd.is_valid and len(plan_jd.selected_blocks) == 6

        df_jd, _raw_n, blank_excl = extract_canonical_tcs_frame(TCS_SAMPLE_XLSB, hmap, plan_jd)
        assert len(df_jd) == 599
        assert blank_excl > 0
        # Verify DD/MM/YYYY date standardization
        assert DMY_RE.match(df_jd.iloc[0]["date_of_birth"])

        res_jd = run_tcs_analysis(df_jd, plan_jd.selected_blocks, ctx_jd)
        assert res_jd.retention_month_used == "November 2026"
        assert res_jd.retention_halted_reason is None
        assert res_jd.total_linelisted == 599
        assert res_jd.total_rtbc == 599
        assert res_jd.total_retention == 455

        # Verify exact Cell 40 summary_table rows & column order
        st_df = res_jd.summary_table
        assert list(st_df.columns) == ["region", "county", "srname", "typology", "linelisted", "RTBC", "Retention"]
        by_typ = {r["typology"]: (r["linelisted"], r["RTBC"], r["Retention"]) for _, r in st_df.iloc[:-1].iterrows()}
        assert by_typ == {
            "AYP": (73, 73, 57),
            "GP": (518, 518, 392),
            "PMTCT": (8, 8, 6),
        }
        assert st_df.iloc[-1]["region"] == "TOTAL"
        assert int(st_df.iloc[-1]["Retention"]) == 455

        # Verify Cell 14 DQA date check (2 Enrolment > Missed Appointment rows) with real CCC numbers & actual dates
        dqa_cols = list(res_jd.dqa_exceptions_df.columns)
        assert dqa_cols == ["Region", "SR Name", "CCC Number", "Message"]
        enr_errs = res_jd.dqa_exceptions_df[
            res_jd.dqa_exceptions_df["Message"].str.contains("Missed Appointment Date")
        ]
        assert len(enr_errs) == 2
        assert set(enr_errs["CCC Number"].tolist()) == {"1654701931", "1188000484"}
        assert all("11/09/2026" in m or "14/09/2026" in m for m in enr_errs["Message"].tolist())
        assert len(res_jd.date_dqa_summary) == 4
        assert int(res_jd.date_dqa_summary.iloc[0]["Flagged Records"]) == 2

        # Verify standalone DQA Excel export has ONLY 'DQA Exceptions' sheet with 4 cols & auto-fit width
        dqa_xlsx = tmp_path / "TCS_DQA_Jul-Dec_2026.xlsx"
        dqa_xlsx.write_bytes(build_tcs_dqa_excel_bytes(res_jd))
        wb_d = openpyxl.load_workbook(dqa_xlsx)
        assert wb_d.sheetnames == ["DQA Exceptions"]
        assert [c.value for c in wb_d["DQA Exceptions"][1]] == ["Region", "SR Name", "CCC Number", "Message"]
        assert wb_d["DQA Exceptions"].column_dimensions["D"].width >= 60
        wb_d.close()

        # Verify styled summary Excel export (including National Reached by Typology & Sex 3-row merged sheet)
        nd_df = res_jd.national_disagg_summary
        assert len(nd_df) == 2  # CONPHAK Kwale + TOTAL
        assert int(nd_df.iloc[0]["Cummulative Cohort"]) == 599
        assert int(nd_df.iloc[0]["Cummulative Total"]) == 598
        assert int(nd_df.iloc[0]["GP — Male"]) + int(nd_df.iloc[0]["GP — Female"]) == 518
        assert int(nd_df.iloc[0]["AYP — Male"]) + int(nd_df.iloc[0]["AYP — Female"]) == 73
        assert int(nd_df.iloc[0]["PMTCT — Female"]) == 7

        out_path = export_tcs_summary_workbook(res_jd, tmp_path / "out")
        assert out_path.name == "TCS Summary_Jul-Dec 2026.xlsx"
        wb = openpyxl.load_workbook(out_path)
        assert "TCS Summary" in wb.sheetnames
        assert "Reached by Typology & Sex" in wb.sheetnames
        assert wb["TCS Summary"].cell(2, 1).font.name == "Candara"
        ws_nd = wb["Reached by Typology & Sex"]
        assert ws_nd.max_column == 17
        assert ws_nd.cell(1, 5).value == "Cummulative Cohort"
        assert ws_nd.cell(1, 6).value == "Reached (Return to Care + Self TO)"
        assert ws_nd.cell(1, 17).value == "Cummulative Total"
        assert ws_nd.cell(4, 17).value == "=SUM(F4:P4)"
        assert ws_nd.cell(5, 5).value == "=SUM(E4:E4)"
        assert ws_nd.cell(5, 17).value == "=SUM(Q4:Q4)"
        wb.close()

        # Verify cleaned TCS export uses official reference/TCS Template.xlsx formatting
        cleaned_bytes = build_tcs_cleaned_excel_bytes(res_jd)
        cleaned_path = tmp_path / "TCS_Cleaned_Jul-Dec_2026.xlsx"
        cleaned_path.write_bytes(cleaned_bytes)
        wb_c = openpyxl.load_workbook(cleaned_path)
        assert wb_c.sheetnames[0] == "Register"
        assert "DQA Exceptions" in wb_c.sheetnames
        ws_cr = wb_c["Register"]
        assert ws_cr.max_column == 135
        assert ws_cr.max_row == 6 + 599
        assert len(ws_cr.merged_cells.ranges) == 25
        assert ws_cr.cell(7, 1).value == "COR"
        assert ws_cr.cell(7, 1).font.name == "Candara"
        assert DMY_RE.match(str(ws_cr.cell(7, 9).value))  # DOB standardized to DD/MM/YYYY
        wb_c.close()

        # Round-trip check: exported cleaned workbook is cleanly readable by inspect_tcs_workbook
        rt_hmap = inspect_tcs_workbook(cleaned_path)
        assert rt_hmap.register_sheet == "Register"
        assert rt_hmap.max_col == 135

        # 2. January–June 2027 -> all empty -> halts Retention cleanly (never falls back to Nov 2026)
        ctx_jj = TCSContext(TCSWorkflowMode.NATIONAL, "January–June", 2027)
        plan_jj = resolve_tcs_period_plan(hmap, "January–June", 2027)
        assert plan_jj.is_valid
        df_jj, _, _ = extract_canonical_tcs_frame(TCS_SAMPLE_XLSB, hmap, plan_jj)
        res_jj = run_tcs_analysis(df_jj, plan_jj.selected_blocks, ctx_jj)
        assert res_jj.retention_month_used is None
        assert res_jj.retention_halted_reason is not None
        assert res_jj.total_retention == 0


class TestTCSRegionalConsolidation:
    def test_multi_sr_without_region_col_dedup_ccc_dob_and_dynamic_per_sr_month(self, tmp_path: Path) -> None:
        """SR files lacking Region get user-selected Region; CCC+DOB dups dropped; differing months handled."""
        f_sr1 = _make_synthetic_tcs_xlsx(
            tmp_path / "sr_alpha.xlsx",
            [
                {
                    "SR Name": "SR_ALPHA",
                    "County": "Uasin Gishu",
                    "Sub-County": "Soy",
                    "Health Facility": "Ziwa",
                    "CCC Number (10 digits)": "1000000001",
                    "Date of Birth (ddmmyyyy)": datetime.date(1995, 5, 10),
                    "Age\n(Yrs)": 31,
                    "Sex (M/F)": "F",
                    "Date of enrolment on ART": datetime.date(2020, 1, 10),
                    "Typology": "GP",
                    "Missed Appointment Date (dd/mm/yyyy)": datetime.date(2026, 9, 1),
                    "Final Outcome": "Returned to Care",
                    (2026, 11, 6): "Active",  # Nov 2026 populated, Dec empty
                },
                # Exact duplicate (same CCC + same DOB) -> should be DROPPED
                {
                    "SR Name": "SR_ALPHA",
                    "County": "Uasin Gishu",
                    "Sub-County": "Soy",
                    "Health Facility": "Ziwa",
                    "CCC Number (10 digits)": "1000000001",
                    "Date of Birth (ddmmyyyy)": datetime.date(1995, 5, 10),
                    "Age\n(Yrs)": 31,
                    "Sex (M/F)": "F",
                    "Date of enrolment on ART": datetime.date(2020, 1, 10),
                    "Typology": "GP",
                    "Missed Appointment Date (dd/mm/yyyy)": datetime.date(2026, 9, 1),
                    "Final Outcome": "Returned to Care",
                    (2026, 11, 6): "Active",
                },
            ],
            include_region_col=False,
            insert_alien_col=True,
            blank_typology_header=True,
        )

        f_sr2 = _make_synthetic_tcs_xlsx(
            tmp_path / "sr_beta.xlsx",
            [
                # Cross-SR exact dup (same CCC + same DOB) -> DROPPED
                {
                    "SR Name": "SR_BETA",
                    "County": "Nandi",
                    "Sub-County": "Chesumei",
                    "Health Facility": "Kapsabet",
                    "CCC Number (10 digits)": "1000000001",
                    "Date of Birth (ddmmyyyy)": datetime.date(1995, 5, 10),
                    "Age\n(Yrs)": 31,
                    "Sex (M/F)": "F",
                    "Date of enrolment on ART": datetime.date(2020, 1, 10),
                    "Typology": "GP",
                    "Missed Appointment Date (dd/mm/yyyy)": datetime.date(2026, 9, 1),
                    "Final Outcome": "Returned to Care",
                    (2026, 12, 6): "Active",
                },
                # Same CCC, DIFFERENT DOB -> flagged as TCS_CCC_DOB_CONFLICT (kept for review)
                {
                    "SR Name": "SR_BETA",
                    "County": "Nandi",
                    "Sub-County": "Chesumei",
                    "Health Facility": "Kapsabet",
                    "CCC Number (10 digits)": "1000000001",
                    "Date of Birth (ddmmyyyy)": datetime.date(1988, 3, 20),
                    "Age\n(Yrs)": 38,
                    "Sex (M/F)": "M",
                    "Date of enrolment on ART": datetime.date(2021, 2, 1),
                    "Typology": "AYP",
                    "Missed Appointment Date (dd/mm/yyyy)": datetime.date(2026, 10, 1),
                    "Final Outcome": "Returned to Care",
                    (2026, 12, 6): "Active",  # SR_BETA populated through Dec 2026!
                },
            ],
            include_region_col=False,
        )

        ctx = TCSContext(TCSWorkflowMode.REGIONAL, "July–December", 2026, region="NRR")
        files = [("sr_alpha.xlsx", f_sr1), ("sr_beta.xlsx", f_sr2)]
        rep = validate_tcs_batch(files, ctx)
        assert rep.all_passed, f"Unexpected validation errors: {rep.blocking_issues}"
        assert rep.file_results[0].total_dropped_alien_cols == 1
        assert rep.file_results[0].total_recovered_unnamed_cols == 1

        cons = consolidate_tcs_batch(files, rep)
        # 2 rows remain (1 in SR_ALPHA + 1 conflict row in SR_BETA; 2 exact CCC+DOB dups dropped)
        assert len(cons.consolidated_df) == 2
        assert (cons.consolidated_df["region"] == "NRR").all()

        assert list(cons.dqa_gap_rows.columns) == [
            "Region", "SR Name", "CCC Number", "Message"
        ]
        msgs = " | ".join(cons.dqa_gap_rows["Message"].tolist())
        assert "duplicate (matching CCC + DOB) dropped" in msgs
        assert "conflict with different DOB" in msgs
        assert "1000000001" in set(cons.dqa_gap_rows["CCC Number"].tolist())

        res = run_tcs_analysis(
            cons.consolidated_df,
            cons.selected_blocks,
            ctx,
            prior_dqa_rows=cons.dqa_gap_rows,
            reconciliation_rows=cons.reconciliation_rows,
            already_deduplicated=True,
        )
        # SR_ALPHA used Nov 2026 (1 Active), SR_BETA used Dec 2026 (1 Active) -> total Retention = 2
        assert res.sr_retention_months == {"SR_ALPHA": "November 2026", "SR_BETA": "December 2026"}
        assert res.total_retention == 2
        assert res.total_rtbc == 2


def test_gateway_exposes_tcs_module() -> None:
    """Two-card Home Page routes National Review -> TCS National directly and Switch Module returns to National."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    # Stage 1: Click Open National Review
    open_nat = next((b for b in at.button if "Open National Review" in b.label), None)
    assert open_nat is not None, f"Open National Review button missing from {[b.label for b in at.button]}"
    open_nat.click()
    at.run()
    assert not at.exception
    assert at.session_state.get("gateway_scope") == "NATIONAL"
    # RDQA must NOT be in National Review
    assert not any("RDQA" in b.label for b in at.button)

    # Stage 2: Launch TCS directly into National Review workflow
    tcs_btn = next((b for b in at.button if "Launch TCS Module" in b.label), None)
    assert tcs_btn is not None, f"TCS launch button missing from {[b.label for b in at.button]}"
    tcs_btn.click()
    at.run()
    assert not at.exception
    assert at.session_state.get("active_module") == "TCS"
    assert at.session_state.get("tcs_scope") == "NATIONAL"

    # Switch Module returns to National Review module picker (gateway_scope preserved)
    sw_btn = next((b for b in at.button if "Switch Module" in b.label), None)
    assert sw_btn is not None
    sw_btn.click()
    at.run()
    conf_btn = next((b for b in at.button if b.label == "Confirm"), None)
    assert conf_btn is not None
    conf_btn.click()
    at.run()
    assert not at.exception
    assert at.session_state.get("active_module") is None
    assert at.session_state.get("gateway_scope") == "NATIONAL"
