"""RDQA Excel exporter — 4-sheet workbook per approved spec.

Sheets: Sampled Records | Sampling Summary | Quarterly Indicator Results |
Audit Metadata. Follows reporting/ openpyxl conventions; existing exporters
are untouched.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from rdqa.indicators import IndicatorRow, results_to_frame
from rdqa.sampling import SampleVersion

HEADER_FILL = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
TITLE_FONT = Font(bold=True, size=13)
GRAND_FILL = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")

# Spreadsheet formula-injection prefixes (OWASP). openpyxl writes a string
# starting with "=" as a live formula; "+", "-", "@", tab and CR are also
# interpreted as formulas by some spreadsheet applications.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_cell(v: Any) -> Any:
    """Neutralize formula injection in text cells; leave non-strings untouched."""
    if isinstance(v, str) and v and v[0] in _FORMULA_PREFIXES:
        return "'" + v
    return v


def _style_header(ws, row: int = 1, max_col: int | None = None) -> None:
    max_col = max_col or ws.max_column
    for c in range(1, max_col + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    # String form avoids creating a real cell that would shift ws.append rows.
    ws.freeze_panes = f"A{row + 1}"


def _autosize(ws, max_width: int = 60) -> None:
    for col_cells in ws.columns:
        length = 0
        col_letter = get_column_letter(col_cells[0].column)
        for cell in col_cells:
            v = cell.value
            if v is None:
                continue
            length = max(length, min(len(str(v)), max_width))
        ws.column_dimensions[col_letter].width = min(max(length + 2, 10), max_width)


def _write_frame(ws, df: pd.DataFrame, title: str | None = None, start_row: int = 1) -> int:
    r = start_row
    if title:
        ws.cell(row=r, column=1, value=title).font = TITLE_FONT
        r += 2
    for j, col in enumerate(df.columns, start=1):
        ws.cell(row=r, column=j, value=_safe_cell(str(col)))
    _style_header(ws, row=r, max_col=len(df.columns))
    header_row = r
    r += 1

    # Fast path: emit rows via ws.append (C-level) instead of per-cell writes.
    # Only object/string columns need per-value sanitization; numeric and
    # datetime columns are appended raw after a one-pass NaN->None conversion.
    sanitize_idx = [
        i for i, c in enumerate(df.columns)
        if df[c].dtype == object
        or pd.api.types.is_string_dtype(df[c])
        or str(df[c].dtype) in ("string", "str")
    ]
    nan_cols = [
        c for c in df.columns
        if c not in {df.columns[i] for i in sanitize_idx}
        and df[c].isna().any()
    ]
    if nan_cols:
        df = df.copy()
        for c in nan_cols:
            df[c] = df[c].astype(object).where(df[c].notna(), None)

    for tup in df.itertuples(index=False, name=None):
        vals = list(tup)
        for i in sanitize_idx:
            v = vals[i]
            if isinstance(v, (list, dict, tuple, set)):
                vals[i] = _safe_cell(json.dumps(v, default=str))
            elif v is None:
                vals[i] = None
            else:
                try:
                    is_na = bool(pd.isna(v))
                except (TypeError, ValueError):
                    is_na = False
                vals[i] = None if is_na else _safe_cell(v)
        ws.append(vals)
        r += 1
    if len(df.columns) > 0 and len(df) > 0:
        ws.auto_filter.ref = (
            f"A{header_row}:{get_column_letter(len(df.columns))}{r - 1}"
        )
    return r


def build_rdqa_workbook(
    sample_df: pd.DataFrame,
    version: SampleVersion,
    indicator_rows: list[IndicatorRow],
    sampling_report: dict[str, Any],
    audit_metadata: dict[str, Any],
    display_columns: list[str] | None = None,
    educator_detail: list[dict[str, Any]] | None = None,
) -> Workbook:
    wb = Workbook()

    # ---- Sheet 1: Sampled Records ----
    ws1 = wb.active
    ws1.title = "Sampled Records"
    cols = display_columns or [c for c in sample_df.columns if not str(c).startswith("_")]
    if "_rdqa_record_id" in sample_df.columns and "_rdqa_record_id" not in cols:
        cols = ["_rdqa_record_id"] + cols
    out1 = sample_df[cols].copy()
    out1 = out1.rename(columns={"_rdqa_record_id": "Record ID"})
    title = f"RDQA Sample — {version.version_id or 'DRAFT'} ({version.method})"
    _write_frame(ws1, out1, title=title)
    _autosize(ws1)

    # ---- Sheet 2: Sampling Summary ----
    ws2 = wb.create_sheet("Sampling Summary")
    metric_rows = [
        {"Metric": "Population", "Value": version.population},
        {"Metric": "Sample Version", "Value": version.version_id or "DRAFT"},
        {"Metric": "Method", "Value": version.method},
        {"Metric": "Status", "Value": version.status},
        {"Metric": "Seed", "Value": version.seed},
        {"Metric": "Algorithm", "Value": version.algorithm_version},
        {"Metric": "Eligible Population", "Value": version.eligible_count},
        {"Metric": "Required Sample Size", "Value": version.required_n},
        {"Metric": "Actual Sample Size", "Value": version.actual_n},
        {"Metric": "Created At", "Value": version.created_at},
        {"Metric": "Confirmed At", "Value": version.confirmed_at or ""},
        {"Metric": "Frame Hash", "Value": version.frame_hash[:16]},
        {"Metric": "Source File", "Value": version.source_file_name},
    ]
    r = _write_frame(
        ws2,
        pd.DataFrame(metric_rows),
        title="Sampling Summary",
    )
    # Sizing results per domain
    if version.sizing_results:
        r += 1
        ws2.cell(row=r, column=1, value="Domain Sizing").font = TITLE_FONT
        r += 1
        size_df = pd.DataFrame(version.sizing_results)
        for j, col in enumerate(size_df.columns, start=1):
            ws2.cell(row=r, column=j, value=_safe_cell(str(col)))
        _style_header(ws2, row=r, max_col=len(size_df.columns))
        r += 1
        for _, row in size_df.iterrows():
            for j, col in enumerate(size_df.columns, start=1):
                v = row[col]
                if isinstance(v, (list, dict, tuple, set)):
                    v = json.dumps(v, default=str)
                elif pd.isna(v):
                    v = ""
                ws2.cell(row=r, column=j, value=_safe_cell(v))
            r += 1
    # Allocation table
    if version.allocation:
        r += 1
        ws2.cell(row=r, column=1, value="Educator Allocation").font = TITLE_FONT
        r += 1
        detail = {(d.get("group"), str(d.get("educator"))): d for d in (educator_detail or [])}
        alloc_rows = []
        for group, allocs in version.allocation.items():
            for educator, n in allocs.items():
                d = detail.get((group, str(educator)), {})
                alloc_rows.append({
                    "Group": group,
                    "Peer Educator": educator,
                    "Eligible": d.get("eligible", ""),
                    "Allocated": n,
                    "Selected": d.get("selected", ""),
                })
        alloc_df = pd.DataFrame(alloc_rows)
        if len(alloc_df):
            def _col_sum(col: str):
                nums = pd.to_numeric(alloc_df[col], errors="coerce")
                return float(nums.sum()) if nums.notna().any() else ""
            tot = {"Group": "GRAND TOTAL", "Peer Educator": "",
                   "Eligible": _col_sum("Eligible"),
                   "Allocated": int(alloc_df["Allocated"].sum()),
                   "Selected": _col_sum("Selected")}
            alloc_df = pd.concat([alloc_df, pd.DataFrame([tot])], ignore_index=True)
        for j, col in enumerate(alloc_df.columns, start=1):
            ws2.cell(row=r, column=j, value=_safe_cell(str(col)))
        _style_header(ws2, row=r, max_col=len(alloc_df.columns))
        r += 1
        for _, row in alloc_df.iterrows():
            for j, col in enumerate(alloc_df.columns, start=1):
                ws2.cell(row=r, column=j, value=_safe_cell(row[col]))
            r += 1
    _autosize(ws2)

    # ---- Sheet 3: Quarterly Indicator Results ----
    ws3 = wb.create_sheet("Quarterly Indicator Results")
    ind_df = results_to_frame(indicator_rows)
    # Rename peer educator '(all)' rows to GRAND TOTAL for export clarity.
    if "Peer Educator" in ind_df.columns:
        ind_df["Peer Educator"] = ind_df["Peer Educator"].replace("(all)", "GRAND TOTAL")
    _write_frame(ws3, ind_df, title="Quarterly Indicator Results")
    _autosize(ws3)

    # ---- Sheet 4: Audit Metadata ----
    ws4 = wb.create_sheet("Audit Metadata")
    meta_rows = [{"Field": k, "Value": v} for k, v in audit_metadata.items()]
    meta_df = pd.DataFrame(meta_rows)
    _write_frame(ws4, meta_df, title="Audit Metadata")
    _autosize(ws4, max_width=80)

    return wb


def write_rdqa_workbook(
    path: str | Path,
    sample_df: pd.DataFrame,
    version: SampleVersion,
    indicator_rows: list[IndicatorRow],
    sampling_report: dict[str, Any],
    audit_metadata: dict[str, Any],
    display_columns: list[str] | None = None,
    educator_detail: list[dict[str, Any]] | None = None,
) -> Path:
    wb = build_rdqa_workbook(
        sample_df, version, indicator_rows, sampling_report, audit_metadata,
        display_columns, educator_detail=educator_detail,
    )
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def original_dataset_columns(df: pd.DataFrame) -> list[str]:
    """Columns of the source register — excludes RDQA helper columns
    (any column starting with '_'), preserving original order."""
    return [str(c) for c in df.columns if not str(c).startswith("_")]


def write_sampled_dataset(
    path: str | Path,
    source_df: pd.DataFrame,
    selected_record_ids: set[str] | list[str],
    record_id_col: str = "_rdqa_record_id",
) -> Path:
    """Output B — sampled dataset with ONLY original source columns.

    Selects the approved rows by internal record identity and writes every
    original column in original order. No system-generated columns, no
    renamed columns, no value changes beyond spreadsheet-safe sanitization.
    """
    ids = set(map(str, selected_record_ids))
    mask = source_df[record_id_col].astype(str).isin(ids)
    out_df = source_df.loc[mask, original_dataset_columns(source_df)].copy()

    wb = Workbook()
    ws = wb.active
    ws.title = "Sampled Dataset"
    _write_frame(ws, out_df, title=None)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def write_pe_summary_workbook(
    path: str | Path,
    pe_table: pd.DataFrame,
    subcounty_table: pd.DataFrame | None = None,
) -> Path:
    """Output A — Peer Educator sampling summary (separate artifact).

    Sheet 1: PE-level table (subcounty, PE, peers, rank, boundary, status).
    Sheet 2 (optional): subcounty rollup.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "PE Sampling Summary"
    _write_frame(ws, pe_table, title=None)
    if subcounty_table is not None and len(subcounty_table):
        ws2 = wb.create_sheet("Subcounty Summary")
        _write_frame(ws2, subcounty_table, title=None)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
