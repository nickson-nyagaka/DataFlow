"""Template-preserving Excel exporters for KP, AGYW, and AYPLHIV cleaned datasets.

Uses the official bundled templates in ``rdqa/templates/`` (with ``reference/``
fallbacks):
- ``KP_TEMPLATE.xlsx`` (Register: 337 cols, headers Row 3, data Row 4;
  KPLHIV: 72 cols, headers Row 3, data Row 4)
- ``AGYW Template.xlsx`` (Int_Tracker: 55 cols, headers Row 3, data Row 4)
- ``AYPLHIV Template.xlsx`` (AYPLHIV: 120 cols, headers Row 2, data Row 3)

All exports:
- Preserve 100% of original template multi-row merged colored headers, fonts,
  borders, fills, column widths, and freeze panes.
- Exclude internal/analytics helper columns (e.g. ``_rdqa_record_id``,
  ``HTS_Q1``, ``DefinedPackage``).
- Standardize all date columns to ``DD/MM/YYYY`` strings (e.g. ``17/07/2025``).
- Stream XML rows directly into the template ZIP so large cohorts (e.g. 88k-row
  FSW) export fast with minimal RAM on Streamlit Cloud.
"""

from __future__ import annotations

import datetime
import re
from copy import copy as _shallow_copy
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from core.deduplication import deduplicate_register_by_uic
from core.ingestion import DEFAULT_REGISTER_ALIASES, normalize_token
from core.template_schema import build_register_template_mapping
from reporting.cleaned_data_exporter import (
    apply_identifier_masking,
    inject_sheets_xml_bytes,
    write_sheet_xml_rows_to_file,
)

_PKG_ROOT = Path(__file__).resolve().parent.parent
_BUNDLED_DIR = _PKG_ROOT / "rdqa" / "templates"
_REF_DIR = _PKG_ROOT / "reference"


def _resolve_template(filename: str) -> Path:
    bundled = _BUNDLED_DIR / filename
    return bundled if bundled.is_file() else (_REF_DIR / filename)


DEFAULT_KP_TEMPLATE = _resolve_template("KP_TEMPLATE.xlsx")
DEFAULT_AGYW_TEMPLATE = _resolve_template("AGYW Template.xlsx")
DEFAULT_AYPLHIV_TEMPLATE = _resolve_template("AYPLHIV Template.xlsx")

_DATE_COL_TOKENS = ("date", "dob", "enrolment", "enrollment", "appointment")
_DATE_COL_EXCLUDE = ("duration", "update", "updated", "candidate", "mandate")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[ T].*)?$")
_DMY_SLASH_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+.*)?$")
_DMY_DASH_RE = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})(?:\s+.*)?$")
_SERIAL_RE = re.compile(r"^\d{4,5}(?:\.0+)?$")


def is_date_column(col_name: str) -> bool:
    """Return True when a column header represents a calendar date field."""
    low = str(col_name or "").strip().lower()
    if any(ex in low for ex in _DATE_COL_EXCLUDE):
        return False
    return any(tok in low for tok in _DATE_COL_TOKENS)


def format_date_ddmmyyyy_value(val: Any) -> str | None:
    """Normalize a single date-like value into ``DD/MM/YYYY`` (or return None/original)."""
    if val is None:
        return None
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(val, (pd.Timestamp, datetime.datetime, datetime.date)):
        return f"{val.day:02d}/{val.month:02d}/{val.year:04d}"

    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "nat", "<na>"}:
        return None

    # Already DD/MM/YYYY (pad single digits)
    m_slash = _DMY_SLASH_RE.match(s)
    if m_slash:
        d, m, y = int(m_slash.group(1)), int(m_slash.group(2)), int(m_slash.group(3))
        if 1 <= m <= 12 and 1 <= d <= 31:
            return f"{d:02d}/{m:02d}/{y:04d}"

    # DD-MM-YYYY -> DD/MM/YYYY
    m_dash = _DMY_DASH_RE.match(s)
    if m_dash:
        d, m, y = int(m_dash.group(1)), int(m_dash.group(2)), int(m_dash.group(3))
        if 1 <= m <= 12 and 1 <= d <= 31:
            return f"{d:02d}/{m:02d}/{y:04d}"

    # ISO YYYY-MM-DD (or YYYY-MM-DD HH:MM:SS)
    if _ISO_DATE_RE.match(s):
        try:
            dt = datetime.date.fromisoformat(s[:10])
            return f"{dt.day:02d}/{dt.month:02d}/{dt.year:04d}"
        except ValueError:
            pass

    # Excel serial date number (approx 1954-2064: 20000..60000)
    if _SERIAL_RE.match(s):
        try:
            serial = int(float(s))
            if 15000 <= serial <= 65000:
                dt = datetime.date(1899, 12, 30) + datetime.timedelta(days=serial)
                return f"{dt.day:02d}/{dt.month:02d}/{dt.year:04d}"
        except ValueError:
            pass

    # General fallback via pandas dayfirst=True
    try:
        ts = pd.to_datetime(s, dayfirst=True, errors="coerce")
        if pd.notna(ts):
            return f"{ts.day:02d}/{ts.month:02d}/{ts.year:04d}"
    except Exception:
        pass

    return s


def format_date_ddmmyyyy_series(series: pd.Series) -> pd.Series:
    """Vectorized/fast normalization of a date Series to ``DD/MM/YYYY`` strings."""
    if series.empty:
        return series
    if pd.api.types.is_datetime64_any_dtype(series):
        out = series.dt.strftime("%d/%m/%Y")
        return out.where(series.notna(), None)

    # Deduplicate unique values so 88k rows with ~2k distinct dates convert in milliseconds
    uniq = series.dropna().unique()
    val_map: dict[Any, str | None] = {}
    for v in uniq:
        val_map[v] = format_date_ddmmyyyy_value(v)
    return series.map(val_map)


def normalize_export_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Return a shallow copy of ``df`` with all date columns formatted as ``DD/MM/YYYY``."""
    if df is None or df.empty:
        return df
    out = df.copy(deep=False)
    for col in out.columns:
        if is_date_column(str(col)) or pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = format_date_ddmmyyyy_series(out[col])
    return out


def _read_template_headers(ws: openpyxl.worksheet.worksheet.Worksheet, header_row: int) -> list[str]:
    """Read deduplicated column headers from ``header_row`` of a template worksheet."""
    raw = [
        str(ws.cell(header_row, c).value)
        if ws.cell(header_row, c).value is not None
        else f"Unnamed: {c - 1}"
        for c in range(1, ws.max_column + 1)
    ]
    counts: dict[str, int] = {}
    deduped: list[str] = []
    for h in raw:
        k = counts.get(h, 0)
        deduped.append(h if k == 0 else f"{h}.{k}")
        counts[h] = k + 1
    return deduped


def _project_to_headers(
    df: pd.DataFrame,
    tpl_headers: list[str],
    *,
    is_kp_register: bool = False,
    extra_aliases: dict[str, list[str]] | None = None,
    format_dates: bool = True,
) -> tuple[pd.DataFrame, int]:
    """Project ``df`` onto the exact ordered columns of ``tpl_headers``.

    Returns ``(projected_df, matched_column_count)``.
    """
    if is_kp_register:
        canonical_map = build_register_template_mapping(
            tpl_headers, alias_map=DEFAULT_REGISTER_ALIASES
        )
        canonical_order = [canonical_map.get(h, h) for h in tpl_headers]
    else:
        canonical_order = list(tpl_headers)

    df_cols = list(df.columns)

    # Positional lookup so duplicate column headers (e.g. 6 monthly blocks in a raw 337-col
    # canonical Register) always resolve to a 1-D Series via df.iloc[:, pos] rather than a DataFrame.
    exact_to_positions: dict[str, list[int]] = {}
    norm_to_positions: dict[str, list[int]] = {}
    for pos_i, c in enumerate(df_cols):
        exact_to_positions.setdefault(c, []).append(pos_i)
        norm_to_positions.setdefault(normalize_token(c), []).append(pos_i)

    exact_consumed: dict[str, int] = {}
    norm_consumed: dict[str, int] = {}

    alias_lookup: dict[str, list[str]] = {}
    if extra_aliases:
        for k, vals in extra_aliases.items():
            alias_lookup[normalize_token(k)] = [normalize_token(v) for v in vals]

    cols_data: dict[str, pd.Series] = {}
    empty_series = pd.Series([None] * len(df), index=df.index, dtype="object")
    matched = 0

    for idx, (canon, raw_h) in enumerate(zip(canonical_order, tpl_headers, strict=True)):
        src_pos: int | None = None
        base_h = re.sub(r"\.\d+$", "", raw_h)
        for exact_key in (canon, raw_h, base_h):
            pos_list = exact_to_positions.get(exact_key)
            if pos_list:
                used = exact_consumed.get(exact_key, 0)
                if used < len(pos_list):
                    src_pos = pos_list[used]
                    exact_consumed[exact_key] = used + 1
                    break
        if src_pos is None:
            for candidate_tok in (
                normalize_token(canon),
                normalize_token(raw_h),
                normalize_token(base_h),
                *alias_lookup.get(normalize_token(base_h), []),
            ):
                pos_list = norm_to_positions.get(candidate_tok)
                if pos_list:
                    used = norm_consumed.get(candidate_tok, 0)
                    src_pos = pos_list[used] if used < len(pos_list) else pos_list[-1]
                    norm_consumed[candidate_tok] = used + 1
                    break

        out_key = f"__tpl_c{idx}"
        if src_pos is not None:
            matched += 1
            s = df.iloc[:, src_pos]
            src_name = str(df_cols[src_pos])
            if format_dates and (
                is_date_column(raw_h)
                or is_date_column(src_name)
                or pd.api.types.is_datetime64_any_dtype(s)
            ):
                s = format_date_ddmmyyyy_series(s)
            cols_data[out_key] = s
        else:
            cols_data[out_key] = empty_series

    proj = pd.DataFrame(cols_data, index=df.index)
    proj.columns = tpl_headers
    return proj, matched


_KPLHIV_EXPORT_ALIASES: dict[str, list[str]] = {
    "program_uic": ["kp_vp_unique_identifier_code", "uic", "client_uic"],
    "sr_name": ["sr_name", "sub_recipient"],
    "ccc_no_provided_by_art_centre": [
        "ccc_number_nupi_n_a_10_digit_number_",
        "ccc_number",
        "ccc_no",
        "nupi",
    ],
    "sex_m_f": ["sex_m_f_", "sex", "gender"],
    "levels_copies_ml": ["levels_copies_ml_", "viral_load"],
}


_CANDARA_BODY_FONT = Font(name="Candara", size=10)


def _autofit_template_sheet(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    header_row: int,
    df: pd.DataFrame | None = None,
) -> None:
    """Auto-fit column widths and header row height on a template worksheet.

    Respects rotated vertical headers (textRotation == 90) by keeping compact widths
    and sizing the header row height to fit the longest vertical header cleanly,
    while sizing horizontal wrapped headers & data columns so values never clip.
    """
    max_col = ws.max_column
    sample_df = df.head(200) if (df is not None and not df.empty) else None
    max_hdr_lines = 1
    max_rot_len = 0

    for c_idx in range(1, max_col + 1):
        col_let = get_column_letter(c_idx)
        hdr_cell = ws.cell(header_row, c_idx)
        hdr_txt = str(hdr_cell.value or "").strip()
        align = hdr_cell.alignment
        rot = int(getattr(align, "textRotation", 0) or 0) if align else 0

        # Sample data max length for this column
        data_max = 0
        if sample_df is not None and c_idx - 1 < len(sample_df.columns):
            col_s = sample_df.iloc[:, c_idx - 1]
            non_null = col_s.dropna()
            if not non_null.empty:
                data_max = int(non_null.astype(str).str.len().max())

        cur_w = ws.column_dimensions[col_let].width or 0

        if rot >= 45:
            # Vertical rotated header (e.g. KP_TEMPLATE encounter columns)
            max_rot_len = max(max_rot_len, len(hdr_txt))
            target_w = max(10.0, min(36.0, float(data_max) + 3.0))
            ws.column_dimensions[col_let].width = max(float(cur_w), target_w)
        else:
            # Horizontal header: wrap long headers cleanly and fit data width
            if hdr_cell.alignment is None or not hdr_cell.alignment.wrap_text:
                hdr_cell.alignment = Alignment(
                    horizontal=getattr(align, "horizontal", "center") if align else "center",
                    vertical=getattr(align, "vertical", "center") if align else "center",
                    wrap_text=True,
                )
            # Compute target width balancing header readability and data values
            hdr_words = hdr_txt.split()
            longest_word = max((len(w) for w in hdr_words), default=0)
            preferred_w = max(min(len(hdr_txt) + 4, 28), longest_word + 4, data_max + 3, 12)
            target_w = min(38.0, float(preferred_w))
            ws.column_dimensions[col_let].width = max(float(cur_w), target_w)
            if hdr_txt:
                est_lines = max(1, (len(hdr_txt) + int(target_w) - 3) // max(1, int(target_w) - 2))
                est_lines = max(est_lines, hdr_txt.count("\n") + 1)
                max_hdr_lines = max(max_hdr_lines, est_lines)

    cur_h = ws.row_dimensions[header_row].height or 0
    if max_rot_len > 0:
        # Rotated vertical headers need sufficient height (~5.5 pt per char, capped cleanly)
        needed_h = min(165.0, max(95.0, max_rot_len * 4.5))
    else:
        needed_h = min(90.0, max(30.0, max_hdr_lines * 16.0 + 10.0))
    ws.row_dimensions[header_row].height = max(float(cur_h), needed_h)


def copy_template_sheet_headers(
    dest_wb: openpyxl.Workbook,
    dest_sheet_name: str,
    template_path: Path,
    template_sheet_name: str,
    header_row: int,
    sample_df: pd.DataFrame | None = None,
) -> list[str] | None:
    """Copy formatted template header rows (1..header_row) into ``dest_wb[dest_sheet_name]``.

    Also places a Candara 10pt prototype cell on row ``header_row + 1`` so streamed
    data rows inherit Candara font cleanly, and auto-fits header widths & height.
    Returns the deduplicated template headers list, or None if template unavailable.
    """
    if not template_path.is_file():
        return None
    src_wb = openpyxl.load_workbook(template_path)
    if template_sheet_name not in src_wb.sheetnames:
        src_wb.close()
        return None
    src_ws = src_wb[template_sheet_name]
    tpl_headers = _read_template_headers(src_ws, header_row)

    if dest_sheet_name in dest_wb.sheetnames:
        ws = dest_wb[dest_sheet_name]
    else:
        ws = dest_wb.create_sheet(title=dest_sheet_name)

    max_col = src_ws.max_column
    for r in range(1, header_row + 1):
        if src_ws.row_dimensions[r].height:
            ws.row_dimensions[r].height = src_ws.row_dimensions[r].height
        for c in range(1, max_col + 1):
            sc = src_ws.cell(r, c)
            dc = ws.cell(r, c, value=sc.value)
            if sc.has_style:
                dc.font = _shallow_copy(sc.font)
                dc.fill = _shallow_copy(sc.fill)
                dc.border = _shallow_copy(sc.border)
                dc.alignment = _shallow_copy(sc.alignment)
                dc.number_format = sc.number_format

    for c in range(1, max_col + 1):
        col_let = get_column_letter(c)
        if src_ws.column_dimensions[col_let].width:
            ws.column_dimensions[col_let].width = src_ws.column_dimensions[col_let].width

    for mrange in src_ws.merged_cells.ranges:
        if mrange.max_row <= header_row:
            ws.merge_cells(str(mrange))

    ws.freeze_panes = f"A{header_row + 1}"
    ws.sheet_view.showGridLines = True
    _autofit_template_sheet(ws, header_row, sample_df)

    # Prototype Candara 10pt body cell (stripped & replaced with style id during XML streaming)
    proto = ws.cell(header_row + 1, 1, value="__PROTO__")
    proto.font = _CANDARA_BODY_FONT

    src_wb.close()
    return tpl_headers


def project_kp_dataframe_to_template(
    df: pd.DataFrame,
    tpl_headers: list[str],
    *,
    is_kp_register: bool = True,
    mask_identifiers: bool = False,
    deduplicate_uic: bool = True,
) -> tuple[pd.DataFrame, int]:
    """Deduplicate by UIC, mask if requested, project to template headers, and format DD/MM/YYYY."""
    work = deduplicate_register_by_uic(df) if deduplicate_uic else df
    if mask_identifiers:
        work = apply_identifier_masking(work)
    return _project_to_headers(
        work,
        tpl_headers,
        is_kp_register=is_kp_register,
        extra_aliases=None if is_kp_register else _KPLHIV_EXPORT_ALIASES,
        format_dates=True,
    )


def _stream_frames_into_template(
    template_path: Path,
    output_path: Path,
    sheet_specs: list[tuple[str, pd.DataFrame, int, bool, dict[str, list[str]] | None]],
    *,
    mask_identifiers: bool = False,
    format_dates: bool = True,
    min_match_cols: int = 8,
) -> bool:
    """Stream one or more DataFrames into a copy of an official Excel template.

    ``sheet_specs`` items: ``(sheet_name, df, header_row, is_kp_register, extra_aliases)``.
    Returns True on success, False if the template doesn't match the frame schema.
    """
    if not template_path.is_file():
        return False

    wb = openpyxl.load_workbook(template_path)
    keep_sheets = {s[0] for s in sheet_specs}
    for sname in list(wb.sheetnames):
        if sname not in keep_sheets:
            del wb[sname]

    if not any(s[0] in wb.sheetnames for s in sheet_specs):
        wb.close()
        return False

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    prepared: list[tuple[str, pd.DataFrame, int]] = []
    for sheet_name, df, header_row, is_kp_reg, aliases in sheet_specs:
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        tpl_headers = _read_template_headers(ws, header_row)
        data_start = header_row + 1
        if ws.max_row >= data_start:
            ws.delete_rows(data_start, ws.max_row - data_start + 1)

        proj: pd.DataFrame | None = None
        if df is not None and not df.empty:
            work_df = apply_identifier_masking(df) if mask_identifiers else df
            proj, matched = _project_to_headers(
                work_df,
                tpl_headers,
                is_kp_register=is_kp_reg,
                extra_aliases=aliases,
                format_dates=format_dates,
            )
            if matched < min_match_cols and is_kp_reg:
                wb.close()
                return False
            prepared.append((sheet_name, proj, data_start))

        _autofit_template_sheet(ws, header_row, proj)
        ws.freeze_panes = f"A{data_start}"
        if proj is not None:
            # Register Candara 10pt font style on prototype row (stripped on XML injection)
            proto = ws.cell(data_start, 1, value="__PROTO__")
            proto.font = _CANDARA_BODY_FONT

    wb.save(out)
    wb.close()

    # Stream OpenXML rows directly into the saved template ZIP with Candara font
    temp_files: list[Path] = []
    injections: dict[str, dict[str, Any]] = {}
    try:
        for idx, (sheet_name, proj, data_start) in enumerate(prepared):
            tmp_xml = out.parent / f".tpl_stream_{out.stem}_{idx}.xml"
            total_rows, last_col = write_sheet_xml_rows_to_file(
                proj,
                tmp_xml,
                mask_identifiers=False,
                start_row=data_start,
                cell_style_token="@@BODY_S@@",
            )
            temp_files.append(tmp_xml)
            injections[sheet_name] = {
                "xml_rows_path": tmp_xml,
                "total_rows": total_rows,
                "last_col_letter": last_col,
                "resolve_styles": False,
                "prototype_style_row": data_start,
            }
        if injections:
            inject_sheets_xml_bytes(out, injections)
    finally:
        for tf in temp_files:
            try:
                tf.unlink(missing_ok=True)
            except OSError:
                pass

    return True


def export_kp_cleaned_workbook(
    output_path: str | Path,
    register_df: pd.DataFrame,
    kplhiv_df: pd.DataFrame | None = None,
    *,
    mask_identifiers: bool = False,
    deduplicate_uic: bool = True,
    template_path: str | Path | None = None,
) -> bool:
    """Export KP cleaned data (Register + optional KPLHIV) in official ``KP_TEMPLATE.xlsx`` layout.

    - Deduplicates both Register and KPLHIV by normalized UIC when ``deduplicate_uic=True``.
    - Standardizes all date columns to ``DD/MM/YYYY``.
    - Preserves Rows 1-3 merged colored headers and exact 337/72 template columns.
    """
    tpl = Path(template_path) if template_path is not None else DEFAULT_KP_TEMPLATE
    reg = deduplicate_register_by_uic(register_df) if deduplicate_uic else register_df
    specs: list[tuple[str, pd.DataFrame, int, bool, dict[str, list[str]] | None]] = [
        ("Register", reg, 3, True, None),
    ]
    if kplhiv_df is not None:
        kp = deduplicate_register_by_uic(kplhiv_df) if deduplicate_uic else kplhiv_df
        specs.append(("KPLHIV", kp, 3, False, _KPLHIV_EXPORT_ALIASES))

    return _stream_frames_into_template(
        tpl,
        Path(output_path),
        specs,
        mask_identifiers=mask_identifiers,
        format_dates=True,
        min_match_cols=10,
    )


def export_agyw_cleaned_workbook(
    output_path: str | Path,
    int_tracker_df: pd.DataFrame,
    *,
    mask_identifiers: bool = False,
    template_path: str | Path | None = None,
) -> bool:
    """Export AGYW cleaned ``Int_Tracker`` in official ``AGYW Template.xlsx`` layout (55 cols, DD/MM/YYYY)."""
    tpl = Path(template_path) if template_path is not None else DEFAULT_AGYW_TEMPLATE
    return _stream_frames_into_template(
        tpl,
        Path(output_path),
        [("Int_Tracker", int_tracker_df, 3, False, None)],
        mask_identifiers=mask_identifiers,
        format_dates=True,
        min_match_cols=8,
    )


def export_ayplhiv_cleaned_workbook(
    output_path: str | Path,
    plhiv_df: pd.DataFrame,
    *,
    mask_identifiers: bool = False,
    template_path: str | Path | None = None,
) -> bool:
    """Export AYPLHIV cleaned tracker in official ``AYPLHIV Template.xlsx`` layout (120 cols, DD/MM/YYYY)."""
    tpl = Path(template_path) if template_path is not None else DEFAULT_AYPLHIV_TEMPLATE
    return _stream_frames_into_template(
        tpl,
        Path(output_path),
        [("AYPLHIV", plhiv_df, 2, False, None)],
        mask_identifiers=mask_identifiers,
        format_dates=True,
        min_match_cols=5,
    )
