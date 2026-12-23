"""Excel & zero-PII audit exporters for the TCS (Treatment Care and Support) module.

Produces:
1. ``TCS Summary_<period selected>.xlsx`` (Candara 10pt, styled headers & TOTAL row, auto-fit).
2. Cleaned/Consolidated TCS workbook with all dates standardized to ``DD/MM/YYYY``.
3. Zero-PII JSON audit trail.
"""

from __future__ import annotations

import datetime
import io
import json
import tempfile
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.tcs.models import (
    TCS_MONTHLY_FIELD_KEYS,
    TCSAnalysisResult,
    TCSWorkflowMode,
)
from core.tcs.period_resolver import FIXED_FIELD_SPECS
from reporting.cleaned_data_exporter import (
    inject_sheets_xml_bytes,
    write_sheet_xml_rows_to_file,
)

DEFAULT_TCS_TEMPLATE: Path = (
    Path(__file__).resolve().parents[2] / "rdqa" / "templates" / "TCS_TEMPLATE.xlsx"
)

_HEADER_FILL = PatternFill(start_color="1B4332", end_color="1B4332", fill_type="solid")
_HEADER_FONT = Font(name="Candara", size=11, bold=True, color="FFFFFF")
_TOTAL_FILL = PatternFill(start_color="D8F3DC", end_color="D8F3DC", fill_type="solid")
_TOTAL_FONT = Font(name="Candara", size=10, bold=True, color="1B4332")
_BODY_FONT = Font(name="Candara", size=10, bold=False, color="111827")
_THIN_BORDER = Border(
    left=Side(style="thin", color="D1D5DB"),
    right=Side(style="thin", color="D1D5DB"),
    top=Side(style="thin", color="D1D5DB"),
    bottom=Side(style="thin", color="D1D5DB"),
)


def _write_styled_sheet(
    wb: openpyxl.Workbook,
    sheet_name: str,
    df: pd.DataFrame,
    *,
    is_first: bool = False,
    max_col_width: int = 48,
) -> None:
    ws = wb.active if is_first else wb.create_sheet(title=sheet_name)
    ws.title = sheet_name

    cols = list(df.columns)
    for c_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(1, c_idx, value=str(col_name))
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _THIN_BORDER
    ws.row_dimensions[1].height = 26

    n_rows = len(df)
    for r_i in range(n_rows):
        excel_r = r_i + 2
        first_val = str(df.iloc[r_i, 0]).strip().upper() if len(cols) > 0 else ""
        is_total = first_val in {"TOTAL", "ALL"}
        for c_i in range(len(cols)):
            val = df.iloc[r_i, c_i]
            if pd.isna(val):
                val = ""
            cell = ws.cell(excel_r, c_i + 1, value=val)
            cell.font = _TOTAL_FONT if is_total else _BODY_FONT
            if is_total:
                cell.fill = _TOTAL_FILL
            cell.border = _THIN_BORDER
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = "#,##0"
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Auto-fit column widths to longest header or cell value
    for c_idx, col_name in enumerate(cols, start=1):
        max_len = len(str(col_name))
        for r_i in range(min(n_rows, 500)):
            v = df.iloc[r_i, c_idx - 1]
            if pd.notna(v):
                max_len = max(max_len, len(str(v)))
        ws.column_dimensions[get_column_letter(c_idx)].width = min(max(max_len + 5, 14), max_col_width)
    ws.freeze_panes = "A2"
    ws.views.sheetView[0].showGridLines = False


def _write_national_disagg_sheet(
    wb: openpyxl.Workbook,
    sheet_name: str,
    df: pd.DataFrame,
) -> None:
    """Write the exact 3-row merged National TCS Summary (Reached: Return to Care + Self TO)."""
    ws = wb.create_sheet(title=sheet_name)
    sub_hdr_fill = PatternFill(start_color="2D6A4F", end_color="2D6A4F", fill_type="solid")
    sex_hdr_fill = PatternFill(start_color="D8F3DC", end_color="D8F3DC", fill_type="solid")
    sex_hdr_font = Font(name="Candara", size=10, bold=True, color="1B4332")
    acct_fmt = '#,##0;(#,##0);"-"'

    # Row 1..3 vertical merges for A..E and Q
    vertical_hdrs = [
        (1, "No"),
        (2, "Region"),
        (3, "SR"),
        (4, "County"),
        (5, "Cummulative Cohort"),
        (17, "Cummulative Total"),
    ]
    for c_i, title in vertical_hdrs:
        ws.merge_cells(start_row=1, start_column=c_i, end_row=3, end_column=c_i)
        cell = ws.cell(1, c_i, value=title)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for rr in range(1, 4):
            ws.cell(rr, c_i).border = _THIN_BORDER

    # F1:P1 Reached (Return to Care + Self TO)
    ws.merge_cells(start_row=1, start_column=6, end_row=1, end_column=16)
    c_reach = ws.cell(1, 6, value="Reached (Return to Care + Self TO)")
    c_reach.fill = _HEADER_FILL
    c_reach.font = _HEADER_FONT
    c_reach.alignment = Alignment(horizontal="center", vertical="center")
    for cc in range(6, 17):
        ws.cell(1, cc).border = _THIN_BORDER

    # Row 2 typology group headers (Cols F..P -> 6..16)
    typ_groups = [
        (6, 7, "GP"),
        (8, 9, "AYP"),
        (10, 10, "FSW"),
        (11, 11, "MSM"),
        (12, 13, "PWID"),
        (14, 14, "PMTCT"),
        (15, 16, "VP"),
    ]
    for s_c, e_c, lbl in typ_groups:
        if e_c > s_c:
            ws.merge_cells(start_row=2, start_column=s_c, end_row=2, end_column=e_c)
        c_t = ws.cell(2, s_c, value=lbl)
        c_t.fill = sub_hdr_fill
        c_t.font = _HEADER_FONT
        c_t.alignment = Alignment(horizontal="center", vertical="center")
        for cc in range(s_c, e_c + 1):
            ws.cell(2, cc).border = _THIN_BORDER

    # Row 3 sex headers (Cols F..P -> 6..16)
    sex_hdrs = [
        "Male", "Female",  # GP
        "Male", "Female",  # AYP
        "Female",          # FSW
        "Male",            # MSM
        "Male", "Female",  # PWID
        "Female",          # PMTCT
        "Male", "Female",  # VP
    ]
    for offset, s_lbl in enumerate(sex_hdrs):
        c_s = ws.cell(3, 6 + offset, value=s_lbl)
        c_s.fill = sex_hdr_fill
        c_s.font = sex_hdr_font
        c_s.alignment = Alignment(horizontal="center", vertical="center")
        c_s.border = _THIN_BORDER

    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 22
    ws.row_dimensions[3].height = 20

    # Data rows (start at Row 4; exclude TOTAL row from df so we write live Excel SUM formulas)
    data_df = df[df["Region"].astype(str).str.upper() != "TOTAL"].reset_index(drop=True)
    col_order = [
        "No", "Region", "SR", "County", "Cummulative Cohort",
        "GP — Male", "GP — Female", "AYP — Male", "AYP — Female",
        "FSW — Female", "MSM — Male", "PWID — Male", "PWID — Female",
        "PMTCT — Female", "VP — Male", "VP — Female",
        "Cummulative Total",
    ]
    n_data = len(data_df)
    for r_i in range(n_data):
        excel_r = 4 + r_i
        for c_i, col_name in enumerate(col_order, start=1):
            if c_i == 17:
                val: Any = f"=SUM(F{excel_r}:P{excel_r})"
            else:
                val = data_df.at[r_i, col_name] if col_name in data_df.columns else 0
            cell = ws.cell(excel_r, c_i, value=val)
            cell.font = Font(name="Candara", size=10, bold=(c_i in (5, 17)))
            cell.border = _THIN_BORDER
            if c_i >= 5:
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = acct_fmt
            elif c_i == 1:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Bottom TOTAL row with live Excel =SUM(...) formulas
    tot_r = 4 + n_data
    last_data_r = tot_r - 1
    for c_i in range(1, 18):
        cell = ws.cell(tot_r, c_i)
        cell.fill = _TOTAL_FILL
        cell.font = _TOTAL_FONT
        cell.border = _THIN_BORDER
        if c_i == 2:
            cell.value = "TOTAL"
            cell.alignment = Alignment(horizontal="left", vertical="center")
        elif c_i >= 5 and n_data > 0:
            col_l = get_column_letter(c_i)
            cell.value = f"=SUM({col_l}4:{col_l}{last_data_r})"
            cell.alignment = Alignment(horizontal="right", vertical="center")
            cell.number_format = acct_fmt

    # Auto-fit column widths
    fixed_widths = {1: 7, 2: 11, 3: 18, 4: 20, 5: 18, 17: 18}
    for c_i in range(1, 18):
        col_l = get_column_letter(c_i)
        if c_i in fixed_widths:
            max_len = fixed_widths[c_i]
            if c_i in (3, 4) and n_data > 0:
                col_nm = "SR" if c_i == 3 else "County"
                max_len = max(max_len, int(data_df[col_nm].astype(str).str.len().max()) + 4)
            ws.column_dimensions[col_l].width = min(max_len, 32)
        else:
            ws.column_dimensions[col_l].width = 11

    ws.freeze_panes = "F4"
    ws.views.sheetView[0].showGridLines = False


def build_tcs_summary_excel_bytes(result: TCSAnalysisResult) -> bytes:
    """Build ``TCS Summary_<period selected>.xlsx`` in memory."""
    wb = openpyxl.Workbook()
    _write_styled_sheet(wb, "TCS Summary", result.summary_table, is_first=True)
    if (
        result.context.mode == TCSWorkflowMode.NATIONAL
        and not result.national_disagg_summary.empty
    ):
        _write_national_disagg_sheet(wb, "Reached by Typology & Sex", result.national_disagg_summary)
    if not result.typology_status_summary.empty:
        _write_styled_sheet(wb, "Status by Typology", result.typology_status_summary)
    if not result.region_status_summary.empty:
        _write_styled_sheet(wb, "Status by Region", result.region_status_summary)
    if not result.age_sex_summary.empty:
        _write_styled_sheet(wb, "By Age Group", result.age_sex_summary)
    if result.reconciliation_rows:
        recon_df = pd.DataFrame(
            [
                {
                    "SR Name": r.sr_name,
                    "Source File": r.file_name,
                    "Raw Rows": r.raw_rows,
                    "Blank CCC Excluded": r.blank_ccc_excluded,
                    "Valid CCC Rows": r.valid_ccc_rows,
                    "Dup (CCC+DOB) Dropped": r.within_sr_dup_dropped + r.cross_sr_dup_dropped,
                    "CCC/DOB Conflicts": r.ccc_dob_conflicts,
                    "Final Rows": r.final_rows,
                    "Latest Status Month": r.latest_populated_month or "None",
                }
                for r in result.reconciliation_rows
            ]
        )
        _write_styled_sheet(wb, "SR Reconciliation", recon_df)

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def export_tcs_summary_workbook(
    result: TCSAnalysisResult,
    output_dir: str | Path,
) -> Path:
    """Write ``TCS Summary_<period selected>.xlsx`` to ``output_dir``."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / result.context.summary_filename
    dest.write_bytes(build_tcs_summary_excel_bytes(result))
    result.exported_summary_path = dest
    return dest


def build_tcs_cleaned_excel_bytes(
    result: TCSAnalysisResult,
    *,
    template_path: Path | None = None,
) -> bytes:
    """Build cleaned/consolidated TCS workbook using official ``TCS_TEMPLATE.xlsx``.

    - Preserves ``Source``, ``Instructions``, and ``Register`` Rows 1-6 template formatting,
      section banners, and Row 5 Excel date headers.
    - Writes cleaned records starting at Row 7 of ``Register`` with ``DD/MM/YYYY`` dates
      and Candara 10pt font.
    - Maps selected-period monthly blocks into their exact calendar-month columns (Jul..Jun).
    - Appends ``DQA Exceptions`` sheet when exceptions are present.
    """
    tpl = template_path or DEFAULT_TCS_TEMPLATE
    df = result.cleaned_df

    if not tpl.is_file():
        wb = openpyxl.Workbook()
        _write_styled_sheet(wb, "TCS Cleaned Register", df, is_first=True)
        if not result.dqa_exceptions_df.empty:
            _write_styled_sheet(wb, "DQA Exceptions", result.dqa_exceptions_df)
        buf = io.BytesIO()
        wb.save(buf)
        wb.close()
        return buf.getvalue()

    wb = openpyxl.load_workbook(tpl)
    ws = wb["Register"]

    # Populate Row 3 SR / Region context label (only if cell is not part of a merged range)
    sr_label = (
        f"{result.context.region} — Multi-SR Consolidated ({result.context.period_label})"
        if result.context.region
        else f"National TCS Cleaned ({result.context.period_label})"
    )
    c_sr = ws.cell(3, 7)
    if not isinstance(c_sr, openpyxl.cell.cell.MergedCell):
        c_sr.value = sr_label
        c_sr.font = Font(name="Candara", size=10, bold=True, color="1B4332")

    # Map calendar month (7..12, 1..6) -> 1-based starting column in TCS_TEMPLATE (Cols 28..135)
    template_month_order = (7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6)
    month_to_start_col: dict[int, int] = {
        mon: 28 + idx * 9 for idx, mon in enumerate(template_month_order)
    }

    # Discover which (year, month) blocks exist in cleaned_df and align Row 5 year to actual data
    df_cols = set(df.columns)
    present_month_keys: dict[int, str] = {}
    for col in df.columns:
        if col.startswith("plhiv_status_in_care__"):
            ym_tag = col.split("__", 1)[1]  # e.g. "2026_11"
            parts = ym_tag.split("_")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                yr_i, mon_i = int(parts[0]), int(parts[1])
                present_month_keys[mon_i] = ym_tag
                if mon_i in month_to_start_col:
                    s_c = month_to_start_col[mon_i]
                    ws.cell(5, s_c, value=datetime.date(yr_i, mon_i, 1))
                    ws.cell(5, s_c).number_format = "mmm-yy"

    # Build 135-column projected DataFrame aligned to TCS_TEMPLATE.xlsx
    n_rows = len(df)
    n_tpl_cols = max(ws.max_column, 135)
    target_to_src: dict[int, str] = {}
    for pos_1b, (fkey, _lbl, _pats, _req) in enumerate(FIXED_FIELD_SPECS, start=1):
        if fkey in df_cols:
            target_to_src[pos_1b] = fkey
    for mon_i, ym_tag in sorted(present_month_keys.items()):
        if mon_i not in month_to_start_col:
            continue
        start_c = month_to_start_col[mon_i]
        for offset, f_prefix in enumerate(TCS_MONTHLY_FIELD_KEYS):
            src_col = f"{f_prefix}__{ym_tag}"
            if src_col in df_cols:
                target_to_src[start_c + offset] = src_col

    # Auto-fit populated columns while never shrinking below the official template width
    sample_n = min(n_rows, 250)
    for target_c, src_col in target_to_src.items():
        hdr_val = str(ws.cell(6, target_c).value or ws.cell(5, target_c).value or "")
        max_len = max((len(line) for line in hdr_val.splitlines()), default=10)
        for r_i in range(sample_n):
            v = df.at[r_i, src_col]
            if pd.notna(v):
                max_len = max(max_len, len(str(v)))
        col_letter = get_column_letter(target_c)
        existing_w = ws.column_dimensions[col_letter].width or 0
        ws.column_dimensions[col_letter].width = max(existing_w, min(max(max_len + 4, 14), 34))

    # Register Candara 10pt prototype style in Row 7 so XML injector applies it to all streamed rows
    if n_rows > 0:
        proto = ws.cell(7, 1, value="")
        proto.font = _BODY_FONT
        proto.border = _THIN_BORDER

    if not result.dqa_exceptions_df.empty:
        keep_cols = [c for c in ["Region", "SR Name", "CCC Number", "Message"] if c in result.dqa_exceptions_df.columns]
        dqa_clean = result.dqa_exceptions_df[keep_cols] if keep_cols else result.dqa_exceptions_df
        _write_styled_sheet(wb, "DQA Exceptions", dqa_clean, max_col_width=115)

    with tempfile.TemporaryDirectory(prefix="dataflow_tcs_exp_") as tmpdir:
        tmp_xlsx = Path(tmpdir) / "tcs_cleaned.xlsx"
        wb.save(tmp_xlsx)
        wb.close()

        if n_rows > 0:
            empty_s = pd.Series([""] * n_rows, index=df.index, dtype="object")
            proj_cols = {
                f"__c{c_i}": (df[target_to_src[c_i]] if c_i in target_to_src else empty_s)
                for c_i in range(1, n_tpl_cols + 1)
            }
            proj_df = pd.DataFrame(proj_cols, index=df.index)
            xml_tmp = Path(tmpdir) / "register_rows.xml"
            total_rows, last_col = write_sheet_xml_rows_to_file(
                proj_df,
                xml_tmp,
                mask_identifiers=False,
                start_row=7,
                cell_style_token="@@BODY_S@@",
            )
            inject_sheets_xml_bytes(
                tmp_xlsx,
                {
                    "Register": {
                        "xml_rows_path": xml_tmp,
                        "total_rows": total_rows,
                        "last_col_letter": last_col,
                        "prototype_style_row": 7,
                        "style_token": b"@@BODY_S@@",
                    }
                },
            )

        return tmp_xlsx.read_bytes()


def build_tcs_dqa_excel_bytes(result: TCSAnalysisResult) -> bytes:
    """Build standalone TCS DQA Exceptions workbook (single 'DQA Exceptions' sheet, auto-fit widths)."""
    wb = openpyxl.Workbook()
    target_cols = ["Region", "SR Name", "CCC Number", "Message"]
    if not result.dqa_exceptions_df.empty:
        keep = [c for c in target_cols if c in result.dqa_exceptions_df.columns]
        dqa_df = result.dqa_exceptions_df[keep] if keep else result.dqa_exceptions_df
    else:
        dqa_df = pd.DataFrame(columns=target_cols)
    _write_styled_sheet(wb, "DQA Exceptions", dqa_df, is_first=True, max_col_width=115)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def write_tcs_audit_json(result: TCSAnalysisResult, output_dir: str | Path) -> Path:
    """Write zero-PII JSON audit trail for a TCS run."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "run_id": result.run_id,
        "timestamp_utc": result.timestamp_utc,
        "mode": str(result.context.mode),
        "reporting_period": result.context.reporting_period,
        "reporting_year": result.context.reporting_year,
        "region": result.context.region,
        "summary_title": result.context.summary_title,
        "retention_month_used": result.retention_month_used,
        "sr_retention_months": result.sr_retention_months,
        "retention_halted_reason": result.retention_halted_reason,
        "totals": {
            "linelisted": result.total_linelisted,
            "RTBC": result.total_rtbc,
            "Retention": result.total_retention,
            "dropped_duplicates_ccc_dob": result.dropped_duplicates_count,
            "dqa_exceptions": len(result.dqa_exceptions_df),
        },
        "source_files": result.source_files,
        "advisories": result.advisories,
    }
    dest = out_dir / f"TCS_Audit_{result.run_id}.json"
    dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    result.audit_json_path = dest
    return dest
