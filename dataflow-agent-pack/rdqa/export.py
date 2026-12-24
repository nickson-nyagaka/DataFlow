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
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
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
    cols = [c for c in cols if not str(c).startswith("_")]
    out1 = sample_df[cols].copy()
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
    # Export the exact Reported reach — per educator pivot as calculated by the
    # user (Peer Educator x Quarter/Indicator, with GRAND TOTAL row, no TOTAL col).
    ws3 = wb.create_sheet("Quarterly Indicator Results")
    ind_df = results_to_frame(indicator_rows)
    if not ind_df.empty and "Peer Educator" in ind_df.columns:
        piv_src = ind_df[ind_df["Peer Educator"] != "(all)"].copy()
        if not piv_src.empty:
            piv_src["_reach"] = pd.to_numeric(
                piv_src["Reported"], errors="coerce"
            ).fillna(0)
            piv = piv_src.pivot_table(
                index="Peer Educator",
                columns=["Indicator", "Quarter"],
                values="_reach",
                aggfunc="sum",
                margins=False,
            ).fillna(0).astype(int)
            piv.columns = [
                str(ind) if (isinstance(c, tuple) and str(q).upper() == "SEM")
                else (f"{ind} - {q}" if isinstance(c, tuple) else str(c))
                for c in piv.columns
                for ind, q in ([c] if isinstance(c, tuple) else [(c, "")])
            ]
            out3 = piv.reset_index()
            tot_row: dict[str, Any] = {"Peer Educator": "GRAND TOTAL"}
            for col in out3.columns:
                if col != "Peer Educator":
                    tot_row[col] = int(out3[col].sum())
            out3 = pd.concat([out3, pd.DataFrame([tot_row])], ignore_index=True)
        else:
            ind_df["Peer Educator"] = ind_df["Peer Educator"].replace("(all)", "GRAND TOTAL")
            out3 = ind_df
    else:
        out3 = ind_df
    end_r3 = _write_frame(ws3, out3, title="Quarterly Indicator Results")
    if len(out3) > 0 and str(out3.iloc[-1, 0]).upper() in {"TOTAL", "GRAND TOTAL"}:
        tot_excel_row = end_r3 - 1
        for c_idx in range(1, len(out3.columns) + 1):
            cell = ws3.cell(row=tot_excel_row, column=c_idx)
            cell.fill = GRAND_FILL
            cell.font = Font(bold=True, size=10)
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


_BUNDLED_KP_TEMPLATE = (
    Path(__file__).resolve().parent / "templates" / "KP_TEMPLATE.xlsx"
)
_REF_KP_TEMPLATE = (
    Path(__file__).resolve().parent.parent / "reference" / "KP_TEMPLATE.xlsx"
)
DEFAULT_KP_TEMPLATE = (
    _BUNDLED_KP_TEMPLATE if _BUNDLED_KP_TEMPLATE.is_file() else _REF_KP_TEMPLATE
)

AGYW_INT_TRACKER_HEADERS: tuple[str, ...] = (
    "region",
    "SR NAME",
    "County",
    "Sub - County",
    "Ward",
    "Date of Enrolment",
    "HIV status at Enrolment",
    "Duration since last HIV Test (indicate in Months)",
    "Attended EBI in the last 6Months-to be added in the services column",
    "Attended Outreach Within the Past six months Months(Y/N)",
    "PE Name",
    "Name of Peer/AYP",
    "Date of Birth (dd/mm/yyyy)",
    "Age",
    "Sex",
    "Disabled",
    "Type of Disability",
    "Phone Contacts",
    "Provided with Peer Education",
    "Provided Other SRH Information",
    "Counseling on Safe Behaviour",
    "Provided with Modern FP Services",
    "Risk Assesment",
    "Tested for HIV",
    "HIV Results",
    "ART Initiated",
    "ART HF Linked to",
    "CCC Number",
    "Linked to CATS",
    "STI Screening",
    "Treated for STI",
    "TB Screened",
    "TB Screening Results",
    "Referred for TB Treatment",
    "Screened for Substance Abuse",
    "Substance abused",
    "Screened for Mental Health (Y/N, N/A)",
    "Mental Health Screening Results",
    "Experienced Violence",
    "Type of violence",
    "Received Post Violence Support",
    "Offered Cervical Cancer Screening",
    "Referred for Cancer Treatment",
    "Reported potential HIV Exposure ",
    "Provided with PEP within 72 hours ",
    "Completed PEP",
    "PrEP Status",
    "PrEP Method",
    "Condom Requirement per Month",
    "Number of Condoms issued",
    "Post Rape  Care Services",
    "Post Abortion Care",
    "Treated for Other Ailments",
    "If Yes, specify",
    "Remarks/Comment",
)


def _clean_excel_cell(val: Any) -> Any:
    """Convert pandas/numpy cell values cleanly for openpyxl (blanks stay None)."""
    if val is None:
        return None
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(val, str):
        s = val.strip()
        if s.lower() in {"nan", "none", "nat", "<na>"}:
            return None
        return _safe_cell(val)
    if hasattr(val, "item"):
        try:
            return val.item()
        except Exception:
            pass
    return val


def _write_kp_template_sampled_dataset(
    out: Path,
    df: pd.DataFrame,
    template_path: Path,
) -> bool:
    """Populate a copy of KP_TEMPLATE.xlsx ('Register' sheet) with sampled rows.

    Returns True if the template was matched and saved, False to fall back.
    """
    from openpyxl import load_workbook

    from core.ingestion import DEFAULT_REGISTER_ALIASES, normalize_token
    from core.template_schema import build_register_template_mapping

    if not template_path.is_file():
        return False

    wb = load_workbook(template_path)
    if "Register" not in wb.sheetnames:
        return False
    ws = wb["Register"]

    # Build exact 337-column header list from Row 3 of KP_TEMPLATE.xlsx
    tpl_raw_headers = [
        str(ws.cell(3, c).value) if ws.cell(3, c).value is not None else f"Unnamed: {c - 1}"
        for c in range(1, ws.max_column + 1)
    ]
    counts: dict[str, int] = {}
    deduped: list[str] = []
    for h in tpl_raw_headers:
        k = counts.get(h, 0)
        deduped.append(h if k == 0 else f"{h}.{k}")
        counts[h] = k + 1

    canonical_map = build_register_template_mapping(deduped, alias_map=DEFAULT_REGISTER_ALIASES)
    canonical_order = [canonical_map.get(h, h) for h in deduped]

    # Map each of the 337 template positions to a column in df (exact -> normalized fallback)
    df_cols = list(df.columns)
    df_col_set = set(df_cols)
    norm_to_col: dict[str, str] = {}
    for c in df_cols:
        nk = normalize_token(c)
        if nk not in norm_to_col:
            norm_to_col[nk] = c

    col_sources: list[str | None] = []
    matched_count = 0
    for canon, raw_h in zip(canonical_order, deduped, strict=True):
        src: str | None = None
        if canon in df_col_set:
            src = canon
        elif raw_h in df_col_set:
            src = raw_h
        else:
            nk_c = normalize_token(canon)
            nk_r = normalize_token(raw_h)
            if nk_c in norm_to_col:
                src = norm_to_col[nk_c]
            elif nk_r in norm_to_col:
                src = norm_to_col[nk_r]
        col_sources.append(src)
        if src is not None:
            matched_count += 1

    # Require at least 10 template columns to match so small synthetic frames fall back cleanly
    if matched_count < 10:
        wb.close()
        return False

    # Keep only the 'Register' sheet (remove dummy 'KPLHIV' sheet from template)
    for sname in list(wb.sheetnames):
        if sname != "Register":
            del wb[sname]

    # Clear dummy example row(s) below Row 3 while preserving Rows 1-3 merged headers & styles
    if ws.max_row >= 4:
        ws.delete_rows(4, ws.max_row - 3)

    # Extract column arrays once for fast row writing
    col_arrays: list[list[Any] | None] = [
        df[src].tolist() if src is not None else None for src in col_sources
    ]
    n_rows = len(df)
    n_cols = len(col_sources)
    for r_i in range(n_rows):
        excel_r = 4 + r_i
        for c_i in range(n_cols):
            arr = col_arrays[c_i]
            if arr is None:
                continue
            val = _clean_excel_cell(arr[r_i])
            if val is not None:
                ws.cell(row=excel_r, column=c_i + 1, value=val)

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    wb.close()
    return True


def _write_agyw_template_sampled_dataset(out: Path, df: pd.DataFrame) -> bool:
    """Write AGYW sampled dataset in the official 55-column Int_Tracker template layout."""
    from core.ingestion import normalize_token

    df_cols = list(df.columns)
    norm_to_col: dict[str, str] = {}
    for c in df_cols:
        nk = normalize_token(c)
        if nk not in norm_to_col:
            norm_to_col[nk] = c

    col_sources: list[str | None] = []
    matched = 0
    for hdr in AGYW_INT_TRACKER_HEADERS:
        src = hdr if hdr in df.columns else norm_to_col.get(normalize_token(hdr))
        col_sources.append(src)
        if src is not None:
            matched += 1

    if matched < 8:
        return False

    wb = Workbook()
    ws = wb.active
    ws.title = "Int_Tracker"

    n_cols = len(AGYW_INT_TRACKER_HEADERS)
    # Row 1: Grey merged top banner matching the uploaded Int_Tracker template
    grey_fill = PatternFill("solid", fgColor="D9D9D9")
    yellow_fill = PatternFill("solid", fgColor="FFD966")
    blue_fill = PatternFill("solid", fgColor="9BC2E6")
    orange_fill = PatternFill("solid", fgColor="F4B084")
    hdr_font = Font(bold=True, size=10, color="000000")

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
    banner_cell = ws.cell(row=1, column=1, value="AYP INTERVENTION TRACKER (SAMPLED DATASET)")
    banner_cell.font = Font(bold=True, size=11, color="000000")
    banner_cell.alignment = Alignment(horizontal="center", vertical="center")
    for c_i in range(1, n_cols + 1):
        ws.cell(row=1, column=c_i).fill = grey_fill
    ws.row_dimensions[1].height = 22

    # Row 2: Color-coded column headers (1-5 Yellow, 6-10 Blue, 11-55 Orange)
    thin_side = Side(style="thin", color="BFBFBF")
    hdr_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    ws.row_dimensions[2].height = 36
    for c_i, hdr in enumerate(AGYW_INT_TRACKER_HEADERS, start=1):
        cell = ws.cell(row=2, column=c_i, value=hdr)
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = hdr_border
        if c_i <= 5:
            cell.fill = yellow_fill
        elif c_i <= 10:
            cell.fill = blue_fill
        else:
            cell.fill = orange_fill

    col_arrays: list[list[Any] | None] = [
        df[src].tolist() if src is not None else None for src in col_sources
    ]
    for r_i in range(len(df)):
        excel_r = 3 + r_i
        for c_i in range(n_cols):
            arr = col_arrays[c_i]
            if arr is None:
                continue
            val = _clean_excel_cell(arr[r_i])
            if val is not None:
                ws.cell(row=excel_r, column=c_i + 1, value=val)

    ws.freeze_panes = "A3"
    _autosize(ws, max_width=32)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    wb.close()
    return True


def write_sampled_dataset(
    path: str | Path,
    source_df: pd.DataFrame,
    selected_record_ids: set[str] | list[str],
    record_id_col: str = "_rdqa_record_id",
    *,
    raw_df: pd.DataFrame | None = None,
    uic_col: str | None = None,
    population: str | None = None,
    kp_template_path: str | Path | None = None,
) -> Path:
    """Output B — sampled dataset in the exact original uploaded template layout.

    - For KP/VP cohorts (FSW, MSM, PWID, TG, VP), populates a copy of the official
      ``KP_TEMPLATE.xlsx`` (337 columns, Rows 1-3 merged colored headers preserved).
    - For AGYW cohorts, writes the official 55-column ``Int_Tracker`` template layout.
    - Never exposes ``_rdqa_record_id`` or analytics-derived helper columns.
    """
    ids = set(map(str, selected_record_ids))
    mask = source_df[record_id_col].astype(str).isin(ids)
    sampled_work = source_df.loc[mask]

    out_df: pd.DataFrame | None = None
    if raw_df is not None and not raw_df.empty and uic_col and uic_col in sampled_work.columns:
        from rdqa.fields import resolve_column

        raw_uic = resolve_column(raw_df, "record_id")
        if raw_uic and raw_uic in raw_df.columns:
            wanted_uics = set(
                sampled_work[uic_col].dropna().astype(str).str.strip().str.upper().tolist()
            )
            wanted_uics.discard("")
            raw_norm = raw_df[raw_uic].fillna("").astype(str).str.strip().str.upper()
            matched = raw_df.loc[raw_norm.isin(wanted_uics)].copy()
            if not matched.empty:
                out_df = matched

    if out_df is None:
        out_df = sampled_work[original_dataset_columns(source_df)].copy()

    out = Path(path)
    pop_upper = str(population or "").strip().upper()

    from reporting.template_exporter import (
        export_agyw_cleaned_workbook,
        export_kp_cleaned_workbook,
        normalize_export_dates,
    )

    if pop_upper == "AGYW":
        if export_agyw_cleaned_workbook(out, out_df):
            return out
        if _write_agyw_template_sampled_dataset(out, normalize_export_dates(out_df)):
            return out
    else:
        tpl_path = Path(kp_template_path) if kp_template_path is not None else DEFAULT_KP_TEMPLATE
        if export_kp_cleaned_workbook(
            out,
            out_df,
            kplhiv_df=None,
            deduplicate_uic=True,
            template_path=tpl_path,
        ):
            return out

    wb = Workbook()
    ws = wb.active
    ws.title = "Sampled Dataset"
    _write_frame(ws, normalize_export_dates(out_df), title=None)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def write_pe_summary_workbook(
    path: str | Path,
    pe_table: pd.DataFrame,
    subcounty_table: pd.DataFrame | None = None,
) -> Path:
    """Output A — Sampled Peer Educators per subcounty (separate artifact).

    Sheet 1: Sampled Peer Educators table (Subcounty | Peer Educator | Sampled Peers).
    Sheet 2 (optional, omitted when subcounty_table is None): subcounty rollup.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Sampled Peer Educators" if subcounty_table is None else "PE Sampling Summary"
    end_r = _write_frame(ws, pe_table, title=None)
    if len(pe_table) > 0 and str(pe_table.iloc[-1, 0]).strip().upper() in {"TOTAL", "GRAND TOTAL"}:
        for c_idx in range(1, len(pe_table.columns) + 1):
            cell = ws.cell(row=end_r - 1, column=c_idx)
            cell.fill = GRAND_FILL
            cell.font = Font(bold=True, size=10)
    _autosize(ws)
    if subcounty_table is not None and len(subcounty_table):
        ws2 = wb.create_sheet("Subcounty Summary")
        _write_frame(ws2, subcounty_table, title=None)
        _autosize(ws2)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


# ---------------------------------------------------------------------------
# Official RDQA Template.xlsx population & Master ZIP bundle export
# ---------------------------------------------------------------------------

# Row mapping inside 'Data Verfication' of reference/RDQA Template.xlsx.
# Col E (5) = Q1 ('JULY - SEPT 2026') Numbers reported; Col I (9) = Q2 Numbers reported.
# For AGYW (semestral SEM), reported numbers are written to BOTH Col E and Col I.
TEMPLATE_INDICATOR_ROWS: dict[str, dict[str, int]] = {
    "FSW": {
        "STI": 6, "TB": 7, "CD": 8, "HE": 9, "HTS": 10,
        "TestedPositive": 12, "New_ART": 13, "PrEP": 14, "PEsEngaged": 18,
    },
    "MSM": {
        "STI": 20, "TB": 21, "CD": 22, "HE": 23, "HTS": 24,
        "TestedPositive": 26, "New_ART": 27, "PrEP": 28, "PEsEngaged": 32,
    },
    "PWID": {
        "STI": 34, "TB": 35, "CD": 36, "HE": 37, "HTS": 38,
        "TestedPositive": 40, "New_ART": 41, "PrEP": 42, "NSP": 44, "PEsEngaged": 48,
    },
    "TG": {
        "STI": 50, "TB": 51, "CD": 52, "HE": 53, "HTS": 54,
        "TestedPositive": 56, "New_ART": 57, "PrEP": 58, "PEsEngaged": 62,
    },
    "AGYW": {
        "HE": 71, "CD": 72, "STI": 73, "TB": 74, "HTS": 75,
        "TestedPositive": 76, "New_ART": 77, "PrEP": 78, "PEsEngaged": 81,
    },
    "FFX": {
        "STI": 83, "TB": 84, "CD": 85, "HE": 86, "HTS": 87,
        "TestedPositive": 88, "New_ART": 89, "PrEP": 90, "PEsEngaged": 93,
    },
    "TRUCKERS": {
        "STI": 95, "TB": 96, "CD": 97, "HE": 98, "HTS": 99,
        "TestedPositive": 100, "New_ART": 101, "PrEP": 102, "PEsEngaged": 105,
    },
}

_BUNDLED_RDQA_TEMPLATE = Path(__file__).resolve().parent / "templates" / "RDQA Template.xlsx"
_REF_RDQA_TEMPLATE = Path(__file__).resolve().parents[1] / "reference" / "RDQA Template.xlsx"
DEFAULT_RDQA_TEMPLATE = (
    _BUNDLED_RDQA_TEMPLATE if _BUNDLED_RDQA_TEMPLATE.is_file() else _REF_RDQA_TEMPLATE
)


def _sampled_reported_totals(indicator_rows: list[IndicatorRow]) -> dict[tuple[str, str], int]:
    """Compute sampled educators' reported TOTAL per (indicator, quarter).

    Matches the exact TOTAL row displayed in 'Reported reach — per educator'
    (sums Reported across all sampled educators, excluding '(all)').
    """
    totals: dict[tuple[str, str], int] = {}
    for r in indicator_rows:
        if r.peer_educator == "(all)":
            continue
        key = (str(r.indicator), str(r.quarter).upper())
        totals[key] = totals.get(key, 0) + int(r.reported)
    return totals


RDQA_REGION_OPTIONS: tuple[str, ...] = (
    "West Kenya Region",
    "North Rift Region",
    "North Eastern Region",
    "Coast Region",
    "Lower Eastern Region",
)

RDQA_PERIOD_OPTIONS: tuple[str, ...] = (
    "Jul-Dec 2026",
    "Jan-Jun 2027",
    "Jul-Dec 2027",
)


def validate_rdqa_header_metadata(header_metadata: dict[str, str]) -> list[str]:
    """Strictly validate RDQA template header fields before export.

    Rules:
    - Region: Title-case name ending with 'Region' (e.g. 'North Eastern Region').
    - RDQA Period: 'Mon-Mon YYYY' using 3-letter months (e.g. 'Jan-Jun 2026', 'Jul-Dec 2026').
    - Implementing Partner & County: required non-empty strings.
    """
    import re

    errors: list[str] = []
    region = str(header_metadata.get("region", "")).strip()
    partner = str(header_metadata.get("implementing_partner", "")).strip()
    period = str(header_metadata.get("rdqa_period", "")).strip()
    county = str(header_metadata.get("county", "")).strip()

    region_re = re.compile(r"^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+Region$")
    period_re = re.compile(
        r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-"
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4}$"
    )

    if not region:
        errors.append("Region is required (format: e.g. `North Eastern Region`).")
    elif not region_re.match(region):
        errors.append(
            "Invalid **Region** format. Use Title Case ending with `Region` "
            "(e.g. `West Kenya Region`, `North Rift Region`, `North Eastern Region`, "
            "`Coast Region`, `Lower Eastern Region`)."
        )

    if not period:
        errors.append("RDQA Period is required (format: e.g. `Jan-Jun 2026` or `Jul-Dec 2026`).")
    elif not period_re.match(period):
        errors.append(
            "Invalid **RDQA Period** format. Strictly use `Mon-Mon YYYY` with 3-letter "
            "months and a hyphen (e.g. `Jan-Jun 2026` or `Jul-Dec 2026`)."
        )

    if not partner:
        errors.append("Implementing Partner is required (e.g. `HWWK`).")
    if not county:
        errors.append("County is required (e.g. `Nakuru`).")

    return errors


def rdqa_template_filename(implementing_partner: str) -> str:
    """Build sanitized RDQA template filename, e.g. 'HWWK' -> 'RDQA_HWWK.xlsx'."""
    import re

    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", str(implementing_partner or "").strip()).strip("_")
    return f"RDQA_{safe}.xlsx" if safe else "RDQA_Template_Filled.xlsx"


def fill_rdqa_template(
    output_path: str | Path,
    module_indicator_rows: dict[str, list[IndicatorRow]],
    template_path: str | Path | None = None,
    module_full_indicators: dict[str, dict[tuple[str, str], int]] | None = None,
    header_metadata: dict[str, str] | None = None,
) -> Path:
    """Populate 'Data Verfication' -> 'Numbers reported' in RDQA Template.xlsx.

    - Preserves all sheets, styling, and Excel percentage formulas.
    - When ``header_metadata`` is provided, writes Region, Implementing Partner,
      RDQA Period, and County into the top header cells of 'Data Verfication'
      (and 'Data Sources' if present).
    - Sampled indicators (STI, TB, CD, HE, Sample HTS, NSP) come from the
      locked sample's reported TOTAL.
    - 100%-verification indicators (PrEP, TestedPositive, New_ART, PEsEngaged)
      come from ``module_full_indicators`` (full uploaded dataset) when provided.
    - Writes Q1 -> Col E (5) and Q2 -> Col I (9) for KP/VP; writes AGYW SEM ->
      both Col E (5) and Col I (9).
    """
    from openpyxl import load_workbook

    tpl = Path(template_path) if template_path else DEFAULT_RDQA_TEMPLATE
    if not tpl.is_file():
        raise FileNotFoundError(f"RDQA template not found at {tpl}")

    wb = load_workbook(tpl)
    sheet_name = (
        "Data Verfication"
        if "Data Verfication" in wb.sheetnames
        else ("Data Verification" if "Data Verification" in wb.sheetnames else wb.sheetnames[0])
    )
    ws = wb[sheet_name]

    if header_metadata:
        reg = str(header_metadata.get("region", "")).strip()
        partner = str(header_metadata.get("implementing_partner", "")).strip()
        period = str(header_metadata.get("rdqa_period", "")).strip()
        county = str(header_metadata.get("county", "")).strip()
        if reg:
            ws["D1"].value = reg
        if partner:
            ws["D2"].value = partner
        if period:
            ws["H1"].value = period
        if county:
            ws["H2"].value = county
        if "Data Sources" in wb.sheetnames:
            ws_ds = wb["Data Sources"]
            if reg:
                ws_ds["D1"].value = reg
            if partner:
                ws_ds["D2"].value = partner
            if period:
                ws_ds["F1"].value = period
            if county:
                ws_ds["F2"].value = county

    full_map = module_full_indicators or {}
    all_pops = list(dict.fromkeys(list(module_indicator_rows.keys()) + list(full_map.keys())))

    # Preserve ALL existing template formatting, metadata, and formulas;
    # only insert the calculated 'Numbers reported' values into Col E / Col I.
    for pop_raw in all_pops:
        pop = pop_raw.strip().upper()
        if pop == "TRU":
            pop = "TRUCKERS"
        elif pop == "FF":
            pop = "FFX"
        row_map = TEMPLATE_INDICATOR_ROWS.get(pop)
        if not row_map:
            continue
        rows = module_indicator_rows.get(pop_raw) or []
        totals = _sampled_reported_totals(rows)
        # Overlay 100% full-dataset indicators (PrEP, TestedPositive, New_ART, PEsEngaged)
        full_totals = full_map.get(pop_raw) or full_map.get(pop) or {}
        totals.update(full_totals)

        for ind_code, excel_row in row_map.items():
            if pop == "AGYW":
                if (ind_code, "SEM") in totals:
                    val = totals[(ind_code, "SEM")]
                    ws.cell(row=excel_row, column=5, value=val)  # Col E
                    ws.cell(row=excel_row, column=9, value=val)  # Col I
            else:
                if (ind_code, "Q1") in totals:
                    ws.cell(row=excel_row, column=5, value=totals[(ind_code, "Q1")])
                if (ind_code, "Q2") in totals:
                    ws.cell(row=excel_row, column=9, value=totals[(ind_code, "Q2")])

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def write_indicator_pivot_workbook(
    path: str | Path,
    indicator_rows: list[IndicatorRow],
    population: str,
    full_dataset_df: pd.DataFrame | None = None,
) -> Path:
    """Export one module's 'Reported reach — per educator' pivot table (+ 100% Full-Dataset sheet) to Excel."""
    wb = Workbook()
    ws = wb.active
    ws.title = f"{population[:18]} Indicators"
    ind_df = results_to_frame(indicator_rows)
    if not ind_df.empty and "Peer Educator" in ind_df.columns:
        piv_src = ind_df[ind_df["Peer Educator"] != "(all)"].copy()
        if not piv_src.empty:
            piv_src["_reach"] = pd.to_numeric(piv_src["Reported"], errors="coerce").fillna(0)
            piv = piv_src.pivot_table(
                index="Peer Educator",
                columns=["Indicator", "Quarter"],
                values="_reach",
                aggfunc="sum",
                margins=False,
            ).fillna(0).astype(int)
            piv.columns = [
                str(ind) if (isinstance(c, tuple) and str(q).upper() == "SEM")
                else (f"{ind} - {q}" if isinstance(c, tuple) else str(c))
                for c in piv.columns
                for ind, q in ([c] if isinstance(c, tuple) else [(c, "")])
            ]
            out_df = piv.reset_index()
            tot_row: dict[str, Any] = {"Peer Educator": "GRAND TOTAL"}
            for col in out_df.columns:
                if col != "Peer Educator":
                    tot_row[col] = int(out_df[col].sum())
            out_df = pd.concat([out_df, pd.DataFrame([tot_row])], ignore_index=True)
        else:
            out_df = ind_df
    else:
        out_df = ind_df
    end_r = _write_frame(ws, out_df, title=f"{population} — Reported Reach per Educator")
    if len(out_df) > 0 and str(out_df.iloc[-1, 0]).upper() in {"TOTAL", "GRAND TOTAL"}:
        for c_idx in range(1, len(out_df.columns) + 1):
            cell = ws.cell(row=end_r - 1, column=c_idx)
            cell.fill = GRAND_FILL
            cell.font = Font(bold=True, size=10)
    _autosize(ws)
    if full_dataset_df is not None and not full_dataset_df.empty:
        ws_full = wb.create_sheet("100% Full-Dataset")
        _write_frame(ws_full, full_dataset_df, title=f"{population} — 100% Full-Dataset Indicators")
        _autosize(ws_full)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def build_master_rdqa_zip(
    zip_path: str | Path,
    module_artifacts: dict[str, dict[str, Any]],
    template_path: str | Path | None = None,
    header_metadata: dict[str, str] | None = None,
) -> Path:
    """Create a master ZIP package combining the filled RDQA Template.xlsx
    and all per-module Sampled Dataset, PE Summary, and Indicator workbooks.

    ``module_artifacts`` maps population -> dict with optional keys:
      - ``indicator_rows``: list[IndicatorRow]
      - ``full_indicators``: dict[tuple[str, str], int]
      - ``sampled_dataset_path``: str | Path
      - ``pe_summary_path``: str | Path
      - ``indicator_workbook_path``: str | Path
      - ``rdqa_workbook_path``: str | Path
    """
    import zipfile

    out_zip = Path(zip_path)
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    # 1. Build filled RDQA Template.xlsx if template is available
    ind_map = {
        pop: bundle.get("indicator_rows") or []
        for pop, bundle in module_artifacts.items()
        if bundle.get("indicator_rows")
    }
    full_map = {
        pop: bundle.get("full_indicators") or {}
        for pop, bundle in module_artifacts.items()
        if bundle.get("full_indicators")
    }
    tpl_fname = rdqa_template_filename(
        (header_metadata or {}).get("implementing_partner", "")
    )
    filled_tpl: Path | None = None
    tpl_src = Path(template_path) if template_path else DEFAULT_RDQA_TEMPLATE
    if tpl_src.is_file() and (ind_map or full_map):
        filled_tpl = out_zip.parent / tpl_fname
        fill_rdqa_template(
            filled_tpl,
            ind_map,
            template_path=tpl_src,
            module_full_indicators=full_map,
            header_metadata=header_metadata,
        )

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if filled_tpl and filled_tpl.is_file():
            zf.write(filled_tpl, arcname=tpl_fname)
        for pop, bundle in module_artifacts.items():
            folder = pop.strip().upper()
            for key, arc_suffix in [
                ("sampled_dataset_path", f"{folder}_Sampled_Dataset.xlsx"),
                ("pe_summary_path", f"{folder}_PE_Summary.xlsx"),
                ("indicator_workbook_path", f"{folder}_Indicator_Results.xlsx"),
                ("rdqa_workbook_path", f"{folder}_RDQA_Workbook.xlsx"),
            ]:
                fpath = bundle.get(key)
                if fpath and Path(fpath).is_file():
                    zf.write(Path(fpath), arcname=f"{folder}/{arc_suffix}")
    return out_zip
