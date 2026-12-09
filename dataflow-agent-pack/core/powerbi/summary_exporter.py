"""Dedicated flat, single-header-row Power BI summary exporters for KVP and AGYW.

STRICT EXPORT SEPARATION:
This module builds and exports wide flat tables EXCLUSIVELY for Power BI
publication (`Latest/KVP_Summary.xlsx` and `Latest/AGYW_Summary.xlsx`).
It does NOT modify DataFlow's existing Service Summary workbooks, grouped
templates, layouts, or calculation formulas.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from AYP.core.indicators import calculate_int_tracker_indicators
from core.powerbi.config import PowerBIPaths, normalize_dataset, resolve_powerbi_paths
from reporting.summary_builder import _standardize_geography_series

KVP_POWERBI_SHEET_NAME = "CONSOLIDATED_Summary"
AGYW_POWERBI_SHEET_NAME = "Sheet1"

KVP_POWERBI_KEY_COLUMNS: tuple[str, ...] = (
    "region",
    "sr_name",
    "county",
    "key_vulnerable_population_type",
)

KVP_POWERBI_SUMMARY_COLUMNS: tuple[str, ...] = (
    "region",
    "sr_name",
    "county",
    "key_vulnerable_population_type",
    "Below 15",
    "15-19",
    "20-24",
    "25+",
    "TotalCohort",
    "HTSQ1",
    "HTSQ2",
    "HTS_SEM",
    "HTS_SEM_ANY",
    "HTS_Negative",
    "HTS_Negative_Q2",
    "HTS_Negative_SEM",
    "HTS_Positive",
    "HTS_Positive_Q2",
    "Total_KPLHIV",
    "Suppressed",
    "HTS_Positive_SEM",
    "DefinedPackage_Q1",
    "DefinedPackage_Q2",
    "DefinedPackage_SEM",
    "TestedPositive_Q1",
    "TestedPositive_Q2",
    "TestedPositive_SEM",
    "New_on_ART",
    "New_on_ART_Q2",
    "New_on_ART_SEM",
    "CurrentArt_Q1",
    "CurrentArt_Q2",
    "CurrentArt_SEM",
    "ReceivedCondom_Q1",
    "ReceivedCondom_Q2",
    "ReceivedCondom_SEM",
    "STISCREENEDQ_1",
    "STISCREENEDQ_2",
    "STI_SCREENED_SEM",
    "STIDiagnosid_Q1",
    "STI_DIAGNOSED_Q2",
    "STI_DIAGNOSED_SEM",
    "STItreated_Q1",
    "STI_TREATED_Q2",
    "STI_TREATED_SEM",
    "TB_SCREENED_Q1",
    "TB_SCREENED_Q2",
    "TB_SCREENED_SEM",
    "PeerEducation_Q1",
    "PeerEducation_Q2",
    "PeerEducation_SEM",
    "HE_RRC_Q1",
    "HE_RRC_Q2",
    "HE_RRC_SEM",
    "PREP_Q1",
    "PREP_Q2",
    "PREP_SEM",
    "NSP_Q1",
    "NSP_Q2",
    "NSP_SEM",
    "total_condoms_Q1",
    "total_condoms_Q2",
    "total_condoms_SEM",
    "total_nsp_Q1",
    "total_nsp_Q2",
    "total_nsp_SEM",
)

AGYW_POWERBI_TEXT_COLUMNS: tuple[str, ...] = (
    "county",
    "sr_name",
    "region",
)

AGYW_POWERBI_SUMMARY_COLUMNS: tuple[str, ...] = (
    "index",
    "county",
    "sr_name",
    "region",
    "TotalCohort",
    "TotalPE",
    "New_ART",
    "ON_ART",
    "TotalPositive",
    "HTS",
    "STI_Screened",
    "TB_Screened",
    "SRHinfo",
    "SafeBehavior",
    "PeerEducation",
    "Received_condom",
    "PREP",
    "DefinedPackage",
    "Total_PLHIV",
    "ONART",
    "Suppressed",
    "Contacted",
    "Visited",
)


def _sort_hierarchical(df: pd.DataFrame, key_cols: tuple[str, ...]) -> pd.DataFrame:
    """Sorts cleanly by grouping keys, placing '(MISSING)' / 'MISSING' rows at the bottom."""
    if df.empty:
        return df.reset_index(drop=True)
    sort_cols = [c for c in key_cols if c in df.columns]
    if not sort_cols:
        return df.reset_index(drop=True)

    return df.sort_values(
        by=sort_cols,
        key=lambda col: col.map(lambda x: (1 if str(x) in ("(MISSING)", "MISSING") else 0, str(x).upper())),
        kind="mergesort",
    ).reset_index(drop=True)


def _standardize_kvp_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Standardizes KVP summary keys matching DATAFLOW geography conventions."""
    out = df.copy()
    for col in ("region", "sr_name", "county"):
        if col in out.columns:
            out[col] = _standardize_geography_series(out[col])
        else:
            out[col] = "(MISSING)"
    if "key_vulnerable_population_type" in out.columns:
        out["key_vulnerable_population_type"] = (
            out["key_vulnerable_population_type"]
            .fillna("MISSING")
            .astype(str)
            .str.strip()
            .str.upper()
            .replace({"": "MISSING", "NAN": "MISSING", "NONE": "MISSING", "(MISSING)": "MISSING"})
        )
    else:
        out["key_vulnerable_population_type"] = "MISSING"
    return out


def build_kvp_powerbi_summary_df(result: Any) -> pd.DataFrame:
    """Builds the exact 66-column flat KVP summary DataFrame for Power BI publication.

    Uses `result.precomputed_analytics["final_summary"]` when available (preserving
    all Cell 19 Q1/Q2/SEM indicators in exact notebook/Power BI column order), or
    falls back cleanly to `result.summary_df` without modifying Service Summaries.
    """
    precomputed = getattr(result, "precomputed_analytics", None)
    if isinstance(precomputed, dict) and isinstance(precomputed.get("final_summary"), pd.DataFrame):
        src = precomputed["final_summary"]
    else:
        src = getattr(result, "summary_df", None)

    if src is None or src.empty:
        return pd.DataFrame(columns=list(KVP_POWERBI_SUMMARY_COLUMNS))

    flat_df = pd.DataFrame(index=src.index)
    for col in KVP_POWERBI_SUMMARY_COLUMNS:
        if col in src.columns:
            flat_df[col] = src[col]
        elif col in KVP_POWERBI_KEY_COLUMNS:
            flat_df[col] = "(MISSING)"
        else:
            flat_df[col] = 0

    flat_df = _standardize_kvp_keys(flat_df)

    for col in KVP_POWERBI_SUMMARY_COLUMNS:
        if col not in KVP_POWERBI_KEY_COLUMNS:
            flat_df[col] = pd.to_numeric(flat_df[col], errors="coerce").fillna(0).astype(int)

    flat_df = flat_df[list(KVP_POWERBI_SUMMARY_COLUMNS)]
    return _sort_hierarchical(flat_df, KVP_POWERBI_KEY_COLUMNS)


def _compute_agyw_on_art_by_group(reg_df: pd.DataFrame | None) -> pd.DataFrame | None:
    """Computes AGYW Int_Tracker ON_ART (= New_ART + Current_On_ART) per (county, sr_name, region)."""
    if reg_df is None or reg_df.empty:
        return None

    work = reg_df.copy()
    if "ON_ART" not in work.columns:
        if "New_ART" in work.columns and "Current_On_ART" in work.columns:
            work["ON_ART"] = (
                pd.to_numeric(work["New_ART"], errors="coerce").fillna(0).astype(int)
                + pd.to_numeric(work["Current_On_ART"], errors="coerce").fillna(0).astype(int)
            )
        elif {"tested_for_hiv", "hiv_results", "sti_screening", "prep_status", "art_initiated"}.issubset(
            set(work.columns)
        ):
            for opt_col, default_val in (
                ("provided_with_peer_education", ""),
                ("provided_other_srh_information", ""),
                ("counseling_on_safe_behaviour", ""),
                ("tb_screened", ""),
                ("risk_assesment", ""),
                ("number_of_condoms_issued", 0),
            ):
                if opt_col not in work.columns:
                    work[opt_col] = default_val
            work = calculate_int_tracker_indicators(work)
        elif "art_initiated" in work.columns:
            art_l = work["art_initiated"].astype(str).str.strip().str.lower()
            work["ON_ART"] = art_l.isin(["yes", "on art"]).astype(int)
        else:
            return None

    for col in AGYW_POWERBI_TEXT_COLUMNS:
        if col in work.columns:
            work[col] = (
                work[col]
                .fillna("")
                .astype(str)
                .str.strip()
                .str.upper()
                .replace({"NAN": "", "NONE": ""})
            )
        else:
            work[col] = ""

    work["ON_ART"] = pd.to_numeric(work["ON_ART"], errors="coerce").fillna(0).astype(int)
    return work.groupby(list(AGYW_POWERBI_TEXT_COLUMNS), as_index=False).agg(ON_ART=("ON_ART", "sum"))


def build_agyw_powerbi_summary_df(result: Any) -> pd.DataFrame:
    """Builds the exact 23-column flat AGYW summary DataFrame for Power BI publication.

    Maps directly from `result.flat_summary_df` preserving all AYP calculations
    while reformatting into `index, county, sr_name, region, ..., Visited` without
    modifying `result.flat_summary_df` or Service Summary workbooks.
    """
    sum_df = getattr(result, "flat_summary_df", None)
    reg_df = getattr(result, "cleaned_int_tracker", None)

    if sum_df is None or sum_df.empty:
        return pd.DataFrame(columns=list(AGYW_POWERBI_SUMMARY_COLUMNS))

    src = sum_df.copy().rename(
        columns={"County": "county", "SR Name": "sr_name", "Region": "region"}
    )

    for col in AGYW_POWERBI_TEXT_COLUMNS:
        if col in src.columns:
            src[col] = (
                src[col]
                .fillna("")
                .astype(str)
                .str.strip()
                .str.upper()
                .replace({"NAN": "", "NONE": ""})
            )
        else:
            src[col] = ""

    # Derive ON_ART accurately from flat_summary_df (New_ART + Current_On_ART) or cleaned_int_tracker
    if "ON_ART" not in src.columns:
        if "New_ART" in src.columns or "Current_On_ART" in src.columns:
            new_art = (
                pd.to_numeric(src["New_ART"], errors="coerce").fillna(0).astype(int)
                if "New_ART" in src.columns
                else 0
            )
            curr_art = (
                pd.to_numeric(src["Current_On_ART"], errors="coerce").fillna(0).astype(int)
                if "Current_On_ART" in src.columns
                else 0
            )
            src["ON_ART"] = new_art + curr_art
        else:
            on_art_df = _compute_agyw_on_art_by_group(reg_df)
            if on_art_df is not None:
                src = src.merge(on_art_df, on=list(AGYW_POWERBI_TEXT_COLUMNS), how="left")

    src = _sort_hierarchical(src, AGYW_POWERBI_TEXT_COLUMNS)

    out = pd.DataFrame(index=src.index)
    out["index"] = range(len(src))
    for col in AGYW_POWERBI_SUMMARY_COLUMNS:
        if col == "index":
            continue
        if col in AGYW_POWERBI_TEXT_COLUMNS:
            out[col] = src[col]
        elif col in src.columns:
            out[col] = pd.to_numeric(src[col], errors="coerce").fillna(0).astype(int)
        else:
            out[col] = 0

    return out[list(AGYW_POWERBI_SUMMARY_COLUMNS)]


def _export_flat_powerbi_workbook(
    df: pd.DataFrame,
    dst_path: str | Path,
    *,
    sheet_name: str,
    text_columns: tuple[str, ...],
) -> Path:
    """Exports a strictly flat, 1-header-row, zero-merged-cell Power BI summary workbook."""
    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    columns = list(df.columns)
    if len(columns) != len(set(columns)):
        raise ValueError("Duplicate column names detected in Power BI flat summary DataFrame.")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.views.sheetView[0].showGridLines = True

    thin = Side(style="thin", color="D0D7DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill(start_color="1B3B2B", end_color="1B3B2B", fill_type="solid")
    header_font = Font(name="Candara", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Candara", size=11, bold=False, color="111827")
    zebra_fill = PatternFill(start_color="F6F8FA", end_color="F6F8FA", fill_type="solid")
    align_left = Alignment(horizontal="left", vertical="center")
    align_center = Alignment(horizontal="center", vertical="center")
    text_col_set = set(text_columns)

    # Row 1: Single flat header row (no grouped headers, no merged cells)
    ws.row_dimensions[1].height = 24
    col_widths: list[int] = []
    for c_idx, col_name in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=c_idx, value=str(col_name))
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = align_center
        cell.border = border
        col_widths.append(max(len(str(col_name)) + 4, 18 if col_name in text_col_set else 12))

    # Data rows start immediately at Row 2 (NO TOTAL footer row)
    for r_idx, row_vals in enumerate(df.itertuples(index=False, name=None), start=2):
        is_even = (r_idx % 2) == 0
        for c_idx, (col_name, val) in enumerate(zip(columns, row_vals), start=1):
            is_text = col_name in text_col_set
            if not is_text and val is not None:
                val = int(val)
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = body_font
            cell.border = border
            cell.alignment = align_left if is_text else align_center
            if is_even:
                cell.fill = zebra_fill
            val_len = len(str(val or "")) + 3
            if val_len > col_widths[c_idx - 1]:
                col_widths[c_idx - 1] = min(val_len, 42)

    for c_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = width

    ws.freeze_panes = "A2"
    last_col_letter = get_column_letter(len(columns))
    last_row = max(1, len(df) + 1)
    ws.auto_filter.ref = f"A1:{last_col_letter}{last_row}"

    wb.save(dst)
    wb.close()
    return dst


def export_kvp_powerbi_summary_workbook(summary_df: pd.DataFrame, dst_path: str | Path) -> Path:
    """Exports the dedicated flat wide-format KVP Power BI Summary workbook."""
    ordered = summary_df[list(KVP_POWERBI_SUMMARY_COLUMNS)]
    return _export_flat_powerbi_workbook(
        ordered,
        dst_path,
        sheet_name=KVP_POWERBI_SHEET_NAME,
        text_columns=KVP_POWERBI_KEY_COLUMNS,
    )


def export_agyw_powerbi_summary_workbook(summary_df: pd.DataFrame, dst_path: str | Path) -> Path:
    """Exports the dedicated flat wide-format AGYW Power BI Summary workbook."""
    ordered = summary_df[list(AGYW_POWERBI_SUMMARY_COLUMNS)]
    return _export_flat_powerbi_workbook(
        ordered,
        dst_path,
        sheet_name=AGYW_POWERBI_SHEET_NAME,
        text_columns=AGYW_POWERBI_TEXT_COLUMNS,
    )


def load_published_summary_preview(
    dataset: str,
    paths: PowerBIPaths | None = None,
    settings_path: str | Path = "config/settings.yaml",
    max_rows: int = 500,
) -> tuple[pd.DataFrame | None, dict[str, Any]]:
    """Loads a clean preview DataFrame + structural metadata from Latest/<DATASET>_Summary.xlsx.

    Supports the 1-header-row flat format directly and gracefully adapts any
    pre-existing legacy grouped workbook until republished.
    """
    ds = normalize_dataset(dataset)
    if paths is None:
        paths, _ = resolve_powerbi_paths(settings_path=settings_path)
    ds_paths = paths.for_dataset(ds)
    summary_path = ds_paths.latest_summary
    if not summary_path.is_file():
        return None, {"exists": False, "error": "No published Power BI summary found."}

    try:
        wb = openpyxl.load_workbook(summary_path, read_only=False, data_only=True)
    except Exception as exc:
        return None, {"exists": True, "error": f"Unable to open {summary_path.name}: {exc}"}

    try:
        preferred_sheet = KVP_POWERBI_SHEET_NAME if ds == "KVP" else AGYW_POWERBI_SHEET_NAME
        sheet_name = preferred_sheet if preferred_sheet in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sheet_name]
        merged_count = len(ws.merged_cells.ranges)
        all_rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not all_rows:
        return pd.DataFrame(), {
            "exists": True,
            "file_name": summary_path.name,
            "sheet_name": sheet_name,
            "format": "empty",
            "header_rows": 0,
            "rows": 0,
            "columns": 0,
        }

    # Flat single-header format
    if merged_count == 0:
        headers = [str(h).strip() if h is not None else f"Column_{i + 1}" for i, h in enumerate(all_rows[0])]
        data_rows = [
            r[: len(headers)]
            for r in all_rows[1:]
            if any(v is not None and str(v).strip() != "" for v in r)
        ]
        preview_df = pd.DataFrame(data_rows[:max_rows], columns=headers)
        return preview_df, {
            "exists": True,
            "file_name": summary_path.name,
            "sheet_name": sheet_name,
            "format": "flat_wide",
            "header_rows": 1,
            "rows": len(data_rows),
            "columns": len(headers),
            "truncated": len(data_rows) > max_rows,
        }

    # Graceful fallback for legacy grouped workbooks prior to republishing
    if len(all_rows) >= 3:
        row1 = list(all_rows[0])
        row2 = list(all_rows[1])
        active_group = ""
        headers = []
        seen: dict[str, int] = {}
        for g_val, s_val in zip(row1, row2):
            if g_val is not None and str(g_val).strip():
                active_group = str(g_val).strip()
            s_str = str(s_val).strip() if s_val is not None else ""
            raw_hdr = s_str if (not active_group or active_group.upper() == s_str.upper()) else f"{active_group}_{s_str}"
            cnt = seen.get(raw_hdr, 0)
            seen[raw_hdr] = cnt + 1
            headers.append(raw_hdr if cnt == 0 else f"{raw_hdr}_{cnt + 1}")
        body = [
            r[: len(headers)]
            for r in all_rows[2:]
            if any(v is not None and str(v).strip() != "" for v in r)
            and str(r[0] or "").strip().upper() != "TOTAL"
        ]
        preview_df = pd.DataFrame(body[:max_rows], columns=headers)
        return preview_df, {
            "exists": True,
            "file_name": summary_path.name,
            "sheet_name": sheet_name,
            "format": "legacy_grouped",
            "header_rows": 2,
            "rows": len(body),
            "columns": len(headers),
            "truncated": len(body) > max_rows,
        }

    return pd.DataFrame(), {
        "exists": True,
        "file_name": summary_path.name,
        "sheet_name": sheet_name,
        "format": "unknown",
        "header_rows": 0,
        "rows": 0,
        "columns": 0,
    }
