"""Multi-typology KP dataset validation and consolidation engine.

Supports the optional Consolidated KP workflow combining 2 to 5 typology
workbooks (FSW, MSM, PWID, TG, VP) implemented in a region while leaving the
individual single-file workflow untouched.

Strict structural validation ensures:
- At least 2 selected KP typologies are present before processing unlocks.
- Register worksheet exists with exactly 337 columns matching the canonical
  19 demographic + 6 x 53 monthly encounter header structure (no intra-block
  duplicates, blank headers, or column swaps).
- KPLHIV worksheet exists with exactly 72 columns matching the canonical
  KPLHIV structure (allowing approved cycle/quarter label variations).
- All valid records and source provenance (_source_typology, _source_file) are
  preserved without silently discarding rows or misattributing typologies.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd
import python_calamine
from janitor import clean_names

from core.exceptions import ProcessingStageError
from core.record_validation import filter_client_records
from core.template_schema import (
    KPLHIV_HEADERS,
    REGISTER_DEMOGRAPHIC_HEADERS,
    REGISTER_ENCOUNTER_HEADERS,
)
from core.workbook_inventory import get_workbook_sheet_inventory, visibility_map

CONSOLIDATION_TYPOLOGIES: tuple[str, ...] = ("FSW", "MSM", "PWID", "TG", "VP")
MIN_CONSOLIDATION_TYPOLOGIES = 2
EXPECTED_REGISTER_COLUMNS = 337
EXPECTED_KPLHIV_COLUMNS = 72
HEADER_SKIPROWS = 2

# Canonical Register column list (19 demographic + 6 * 53 monthly = 337)
CANONICAL_REGISTER_HEADERS: list[str] = list(REGISTER_DEMOGRAPHIC_HEADERS) + (
    list(REGISTER_ENCOUNTER_HEADERS) * 6
)

# Intentional repeating header positions in the canonical 72-column KPLHIV sheet
# (all other slots must remain unique).
KPLHIV_ALLOWED_DUPLICATE_SLOTS: dict[str, set[int]] = {
    "date initiated (dd/mm/yyyy)": {22, 24},
    "no of months art dispensed": {30, 35, 40, 45, 50},
    "art regimen": {31, 36, 41, 46, 51},
    "levels (copies/ml)": {54, 58, 61},
    "cd4 date (dd/mm/yyyy)": {62, 64},
    "cd4 count cells /mm3": {63, 65},
}

# Known benign spelling/punctuation variants seen across approved KRCS templates
# so minor typos in real NASCOP/KRCS registers do not false-fail while true swaps fail.
_HEADER_EQUIVALENCE_MAP: dict[str, str] = {
    "# months prep dispensed (for refills, restart, initiated)": "# months prep dipensed (for refills, restart, initiated)",
    "hiv tested results": "hiv tested results (p/ n/ nd/ na)",
    "hiv tested results (p/n/nd/na)": "hiv tested results (p/ n/ nd/ na)",
    "screened for mental health (y/n)": "screened for mental health (y/n/)",
    "screened for stis(y/n)": "screened for stis (y/n)",
    "diagnosed with sti(y/n)": "diagnosed with sti (y/n)",
    "kps / vps name (three names and nickname)": "kps/vps name (three names and nickname)",
    "key / vulnerable population type": "key/vulnerable population type",
}


class ConsolidationValidationError(ProcessingStageError):
    """Raised when one or more workbooks fail multi-typology structural validation."""

    def __init__(self, message: str, remediation: str = "") -> None:
        action = remediation or "Inspect the structural validation table and fix failing worksheets."
        super().__init__(
            stage="Stage 1: Ingestion & Validation",
            operation="Multi-Typology Consolidation",
            problem=message,
            recommended_action=action,
        )
        self.message = message
        self.remediation = action
        self.technical_detail = ""


@dataclass
class WorksheetValidationResult:
    typology: str
    worksheet_kind: str  # "Register" or "KPLHIV"
    sheet_name: str
    status: str  # "PASS" or "FAIL"
    expected_structure: str
    detected_structure: str
    col_count: int = 0
    row_count: int = 0
    issues: list[str] = field(default_factory=list)
    corrective_action: str = "No action required."
    normalized_headers: list[str] = field(default_factory=list)


@dataclass
class DatasetValidationResult:
    typology: str
    file_name: str
    passed: bool
    register_result: WorksheetValidationResult
    kplhiv_result: WorksheetValidationResult
    summary_message: str = ""


@dataclass
class ConsolidationValidationReport:
    all_uploaded: bool
    all_passed: bool
    datasets: dict[str, DatasetValidationResult] = field(default_factory=dict)
    cross_file_issues: list[str] = field(default_factory=list)
    validation_table_rows: list[dict[str, Any]] = field(default_factory=list)
    blocking_reasons: list[str] = field(default_factory=list)
    selected_typologies: list[str] = field(default_factory=list)
    omitted_typologies: list[str] = field(default_factory=list)


@dataclass
class TypologyConsolidationStats:
    typology: str
    file_name: str
    register_sheet: str
    kplhiv_sheet: str
    register_raw_rows: int
    register_blank_excluded: int
    register_retained_rows: int
    register_duplicate_uics: int
    kplhiv_raw_rows: int
    kplhiv_blank_excluded: int
    kplhiv_retained_rows: int
    kplhiv_duplicate_uics: int
    record_validation: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConsolidationAudit:
    per_typology: dict[str, TypologyConsolidationStats]
    total_register_raw: int
    total_register_blank_excluded: int
    total_register_retained: int
    consolidated_register_rows: int
    register_reconciled: bool
    total_kplhiv_raw: int
    total_kplhiv_blank_excluded: int
    total_kplhiv_retained: int
    consolidated_kplhiv_rows: int
    kplhiv_reconciled: bool
    cross_typology_register_duplicate_uics: int
    cross_typology_kplhiv_duplicate_uics: int
    duplicate_handling_policy: str
    provenance_counts: dict[str, int] = field(default_factory=dict)
    typology_distribution: dict[str, int] = field(default_factory=dict)
    included_typologies: list[str] = field(default_factory=list)
    omitted_typologies: list[str] = field(default_factory=list)

    def to_dataframe(self) -> pd.DataFrame:
        rows = []
        active_order = self.included_typologies or [
            t for t in CONSOLIDATION_TYPOLOGIES if t in self.per_typology
        ]
        for typ in active_order:
            st_item = self.per_typology.get(typ)
            if not st_item:
                continue
            rows.append(
                {
                    "Source Typology": st_item.typology,
                    "Workbook File": st_item.file_name,
                    "Register Sheet": st_item.register_sheet,
                    "Register Raw Rows": st_item.register_raw_rows,
                    "Register Blank Excluded": st_item.register_blank_excluded,
                    "Register Retained": st_item.register_retained_rows,
                    "Register Duplicate UIC Rows": st_item.register_duplicate_uics,
                    "KPLHIV Sheet": st_item.kplhiv_sheet,
                    "KPLHIV Raw Rows": st_item.kplhiv_raw_rows,
                    "KPLHIV Blank Excluded": st_item.kplhiv_blank_excluded,
                    "KPLHIV Retained": st_item.kplhiv_retained_rows,
                    "KPLHIV Duplicate UIC Rows": st_item.kplhiv_duplicate_uics,
                }
            )
        scope_label = (
            f"{len(self.per_typology)} workbooks ({', '.join(active_order)})"
            if active_order
            else f"{len(self.per_typology)} workbooks"
        )
        rows.append(
            {
                "Source Typology": "TOTAL / CONSOLIDATED",
                "Workbook File": scope_label,
                "Register Sheet": "RECONCILED" if self.register_reconciled else "MISMATCH",
                "Register Raw Rows": self.total_register_raw,
                "Register Blank Excluded": self.total_register_blank_excluded,
                "Register Retained": self.consolidated_register_rows,
                "Register Duplicate UIC Rows": self.cross_typology_register_duplicate_uics,
                "KPLHIV Sheet": "RECONCILED" if self.kplhiv_reconciled else "MISMATCH",
                "KPLHIV Raw Rows": self.total_kplhiv_raw,
                "KPLHIV Blank Excluded": self.total_kplhiv_blank_excluded,
                "KPLHIV Retained": self.consolidated_kplhiv_rows,
                "KPLHIV Duplicate UIC Rows": self.cross_typology_kplhiv_duplicate_uics,
            }
        )
        return pd.DataFrame(rows)


def _normalize_header_text(val: Any) -> str:
    """Normalizes raw Excel header cell text for structural comparison."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s*\(", " (", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return _HEADER_EQUIVALENCE_MAP.get(s, s)


def _is_blank_or_unnamed(raw_val: Any) -> bool:
    if raw_val is None or (isinstance(raw_val, float) and pd.isna(raw_val)):
        return True
    s = str(raw_val).strip()
    if not s or s.lower() in {"nan", "none"}:
        return True
    return bool(re.fullmatch(r"unnamed:\s*\d+", s, flags=re.IGNORECASE))


def _strip_pandas_dup_suffix(name: str) -> str:
    """Removes pandas .1, .2 duplicate suffixes when comparing normalized header text."""
    return re.sub(r"\.\d+$", "", name).strip()


_VALIDATION_CACHE: dict[tuple[str, str], DatasetValidationResult] = {}
_VALIDATION_CACHE_MAX = 32


def clear_consolidation_validation_cache() -> None:
    """Clears cached per-workbook structural validation results."""
    _VALIDATION_CACHE.clear()


def _detect_engine(file_name: str) -> str:
    ext = Path(file_name).suffix.lower()
    if ext in {".xlsb", ".xls"}:
        return "calamine"
    return "calamine"


def _pandas_dedup_headers(raw_headers: list[str]) -> list[str]:
    """Reproduces pandas duplicate column suffixing (col, col.1, col.2) for clean_names() parity."""
    counts: dict[str, int] = {}
    out: list[str] = []
    for idx, h in enumerate(raw_headers):
        base = h if (h is not None and str(h).strip() != "") else f"Unnamed: {idx}"
        n = counts.get(base, 0)
        counts[base] = n + 1
        out.append(base if n == 0 else f"{base}.{n}")
    return out


def _extract_raw_headers_and_width(rows: list[list[Any]], skiprows: int = HEADER_SKIPROWS) -> tuple[list[str], int]:
    """Extracts trimmed Row 3 headers and active column width from calamine rows."""
    if len(rows) <= skiprows:
        return [], 0
    row_vals = rows[skiprows]
    last_non_empty = -1
    for i, val in enumerate(row_vals):
        if val is not None and str(val).strip() != "":
            last_non_empty = i
    if last_non_empty < 0:
        return [], 0
    width = last_non_empty + 1
    headers = ["" if v is None else str(v) for v in row_vals[:width]]
    return headers, width


def _is_row_non_empty(row: list[Any]) -> bool:
    for c in row:
        if c is not None and c != "":
            if isinstance(c, float) and np.isnan(c):
                continue
            return True
    return False


def _find_sheet_for_typology(
    sheet_names: list[str],
    typology: str,
    kind: str,
    visibility: dict[str, str] | None = None,
) -> tuple[str | None, list[str]]:
    """Matches Register (or typology alias e.g. MSM) or KPLHIV worksheet cleanly.

    When ``visibility`` is supplied, visible worksheets are preferred over
    hidden/very-hidden worksheets with equivalent names.
    """
    clean_map = {str(s).strip().lower(): s for s in sheet_names}
    typ_l = typology.strip().lower()
    if kind == "Register":
        candidates = ["register", typ_l, f"{typ_l}_register", f"{typ_l} register", "cohort"]
    else:
        candidates = ["kplhiv", f"{typ_l}_kplhiv", f"{typ_l} kplhiv"]

    def _hidden(name: str) -> bool:
        return visibility is not None and str(visibility.get(name, "visible")).lower() in {
            "hidden",
            "veryhidden",
        }

    for prefer_visible in (True, False):
        for cand in candidates:
            if cand in clean_map:
                sheet = clean_map[cand]
                if prefer_visible and _hidden(sheet):
                    continue
                return sheet, candidates
    return None, candidates


def _rows_to_dataframe(
    rows: list[list[Any]], raw_headers: list[str], width: int
) -> tuple[pd.DataFrame, int, int]:
    """Builds a DataFrame from calamine sheet rows in one pass (no second Excel parse).

    Returns (clean_non_empty_df, raw_row_count, blank_excluded_count).
    """
    data_rows = rows[HEADER_SKIPROWS + 1 :] if len(rows) > HEADER_SKIPROWS + 1 else []
    # Trim trailing completely empty rows (matching pd.read_excel EOF trimming)
    end_idx = len(data_rows)
    while end_idx > 0 and not _is_row_non_empty(data_rows[end_idx - 1]):
        end_idx -= 1
    data_rows = data_rows[:end_idx]

    raw_cnt = len(data_rows)
    non_empty_rows = [
        (r[:width] if len(r) >= width else r + [None] * (width - len(r)))
        for r in data_rows
        if _is_row_non_empty(r)
    ]
    ret_cnt = len(non_empty_rows)
    blank_cnt = raw_cnt - ret_cnt

    dedup_cols = _pandas_dedup_headers(raw_headers[:width])
    df = pd.DataFrame(non_empty_rows, columns=dedup_cols, dtype=object)
    df = clean_names(df)
    return df, raw_cnt, blank_cnt


def _validate_register_structure(
    typology: str,
    file_name: str,
    sheet_name: str,
    raw_headers: list[str],
    col_count: int,
    row_count: int,
) -> WorksheetValidationResult:
    issues: list[str] = []
    actions: list[str] = []
    norm_headers = [_normalize_header_text(_strip_pandas_dup_suffix(h)) for h in raw_headers]

    expected_desc = f"337 columns (19 demographic + 6 x 53 encounter blocks), sheet 'Register' or '{typology}'"
    detected_desc = f"{col_count} columns, {row_count:,} non-empty rows in '{sheet_name}'"

    if col_count != EXPECTED_REGISTER_COLUMNS:
        issues.append(
            f"Expected exactly {EXPECTED_REGISTER_COLUMNS} columns in Register sheet '{sheet_name}', detected {col_count}."
        )
        actions.append(
            f"Verify Row 3 headers in '{sheet_name}' of {file_name} contain the exact 19 demographic + 6 x 53 monthly encounter columns (337 total) with no extra or deleted columns."
        )

    blank_positions = [i + 1 for i, h in enumerate(raw_headers) if _is_blank_or_unnamed(h)]
    if blank_positions:
        sample = ", ".join(str(p) for p in blank_positions[:8])
        issues.append(
            f"Detected {len(blank_positions)} blank/Unnamed header column(s) at 1-based position(s): {sample}."
        )
        actions.append("Populate or remove unnamed spacer columns in Row 3 before re-uploading.")

    if row_count <= 0:
        issues.append(f"Register worksheet '{sheet_name}' contains 0 non-empty client data rows.")
        actions.append(f"Ensure client records start below Row 3 in '{sheet_name}'.")

    # Compare against canonical 337 structure up to min length
    expected_norm = [_normalize_header_text(h) for h in CANONICAL_REGISTER_HEADERS]

    # Intra-block duplicate checks (must be unique inside demographic block and inside each of the 6 month blocks)
    if len(norm_headers) >= 19:
        demo_slice = norm_headers[:19]
        seen_demo: dict[str, int] = {}
        demo_dups: list[str] = []
        for idx, nh in enumerate(demo_slice):
            if not nh:
                continue
            if nh in seen_demo:
                demo_dups.append(f"'{raw_headers[idx]}' (cols {seen_demo[nh]+1} & {idx+1})")
            else:
                seen_demo[nh] = idx
        if demo_dups:
            issues.append(f"Duplicate header(s) inside demographic section (cols 1-19): {', '.join(demo_dups[:5])}.")
            actions.append("Remove duplicate columns in cols 1-19 and restore canonical demographic column names.")

    for m in range(6):
        start = 19 + m * 53
        end = start + 53
        if len(norm_headers) >= end:
            blk = norm_headers[start:end]
            seen_blk: dict[str, int] = {}
            blk_dups: list[str] = []
            for j, nh in enumerate(blk):
                if not nh:
                    continue
                if nh in seen_blk:
                    blk_dups.append(
                        f"'{raw_headers[start + j]}' (M{m+1} cols {seen_blk[nh]+start+1} & {start+j+1})"
                    )
                else:
                    seen_blk[nh] = j
            if blk_dups:
                issues.append(
                    f"Duplicate column header(s) inside Month {m+1} encounter block: {', '.join(blk_dups[:5])}."
                )
                actions.append(f"Fix repeated/copied column headers in Month {m+1} (cols {start+1}-{end}).")

    # Positional header compatibility check
    mismatches: list[str] = []
    check_len = min(len(norm_headers), len(expected_norm))
    for i in range(check_len):
        if norm_headers[i] != expected_norm[i]:
            mismatches.append(
                f"Col {i+1}: expected '{CANONICAL_REGISTER_HEADERS[i].strip()}', detected '{raw_headers[i].strip()}'"
            )
    if mismatches:
        issues.append(
            f"Header mismatch at {len(mismatches)} position(s): " + "; ".join(mismatches[:5])
            + (" ..." if len(mismatches) > 5 else "")
        )
        actions.append(
            "Align Row 3 Register column headers and order to the standard 337-column KP Register template (19 demographic + 6 x 53 monthly blocks)."
        )

    status = "PASS" if not issues else "FAIL"
    return WorksheetValidationResult(
        typology=typology,
        worksheet_kind="Register",
        sheet_name=sheet_name,
        status=status,
        expected_structure=expected_desc,
        detected_structure=detected_desc,
        col_count=col_count,
        row_count=row_count,
        issues=issues,
        corrective_action=" ".join(dict.fromkeys(actions)) if actions else "Validated against 337-column KP Register schema.",
        normalized_headers=norm_headers,
    )


def _is_kplhiv_slot_compatible(idx: int, norm_actual: str, norm_expected: str) -> bool:
    if norm_actual == norm_expected:
        return True
    # Col 29: funding cycle/month ART status column e.g. NFM3 (June2024 ART STATUS), GC7 (June2026 ART STATUS)
    if idx == 29 and ("art status" in norm_actual or "art_status" in norm_actual):
        return True
    # Cols 67-70: quarter summary flags (Q1-Q4 or Q5-Q8)
    if idx in {67, 68, 69, 70} and re.fullmatch(r"q\d+", norm_actual):
        return True
    return False


def _validate_kplhiv_structure(
    typology: str,
    file_name: str,
    sheet_name: str,
    raw_headers: list[str],
    col_count: int,
    row_count: int,
) -> WorksheetValidationResult:
    issues: list[str] = []
    actions: list[str] = []
    norm_headers = [_normalize_header_text(_strip_pandas_dup_suffix(h)) for h in raw_headers]
    expected_norm = [_normalize_header_text(h) for h in KPLHIV_HEADERS]

    expected_desc = "72 columns matching canonical KPLHIV tracking schema (sheet 'KPLHIV')"
    detected_desc = f"{col_count} columns, {row_count:,} non-empty rows in '{sheet_name}'"

    if col_count != EXPECTED_KPLHIV_COLUMNS:
        issues.append(
            f"Expected exactly {EXPECTED_KPLHIV_COLUMNS} columns in KPLHIV sheet '{sheet_name}', detected {col_count}."
        )
        actions.append(
            f"Ensure Row 3 headers in '{sheet_name}' of {file_name} match the 72-column KPLHIV template structure."
        )

    blank_positions = [i + 1 for i, h in enumerate(raw_headers) if _is_blank_or_unnamed(h)]
    if blank_positions:
        sample = ", ".join(str(p) for p in blank_positions[:8])
        issues.append(f"Detected {len(blank_positions)} blank/Unnamed KPLHIV header(s) at position(s): {sample}.")
        actions.append("Populate or remove unnamed spacer columns in KPLHIV Row 3.")

    # Unexpected duplicate check (outside approved repeating clinical slots)
    seen_slots: dict[str, list[int]] = {}
    for idx, nh in enumerate(norm_headers):
        if nh:
            seen_slots.setdefault(nh, []).append(idx)
    unexpected_dups: list[str] = []
    for nh, idxs in seen_slots.items():
        if len(idxs) > 1:
            allowed = KPLHIV_ALLOWED_DUPLICATE_SLOTS.get(nh, set())
            if not set(idxs).issubset(allowed):
                pos_str = ", ".join(str(i + 1) for i in idxs)
                unexpected_dups.append(f"'{raw_headers[idxs[0]].strip()}' at cols [{pos_str}]")
    if unexpected_dups:
        issues.append(f"Unexpected duplicate KPLHIV column header(s): {'; '.join(unexpected_dups[:5])}.")
        actions.append("Remove unexpected duplicate headers in the KPLHIV sheet.")

    # Positional compatibility check
    mismatches: list[str] = []
    check_len = min(len(norm_headers), len(expected_norm))
    for i in range(check_len):
        if not _is_kplhiv_slot_compatible(i, norm_headers[i], expected_norm[i]):
            mismatches.append(
                f"Col {i+1}: expected '{KPLHIV_HEADERS[i].strip()}', detected '{raw_headers[i].strip()}'"
            )
    if mismatches:
        issues.append(
            f"KPLHIV header mismatch at {len(mismatches)} position(s): " + "; ".join(mismatches[:5])
            + (" ..." if len(mismatches) > 5 else "")
        )
        actions.append("Align KPLHIV Row 3 column headers and column order to the standard 72-column KPLHIV template.")

    status = "PASS" if not issues else "FAIL"
    return WorksheetValidationResult(
        typology=typology,
        worksheet_kind="KPLHIV",
        sheet_name=sheet_name,
        status=status,
        expected_structure=expected_desc,
        detected_structure=detected_desc,
        col_count=col_count,
        row_count=row_count,
        issues=issues,
        corrective_action=" ".join(dict.fromkeys(actions)) if actions else "Validated against 72-column KPLHIV schema.",
        normalized_headers=norm_headers,
    )


def _validate_single_workbook_core(
    file_bytes: bytes,
    file_name: str,
    typology: str,
    return_frames: bool = False,
) -> tuple[
    DatasetValidationResult,
    tuple[pd.DataFrame, int, int, dict[str, int]] | None,
    tuple[pd.DataFrame, int, int, dict[str, int]] | None,
]:
    """Opens a workbook ONCE with calamine, validates Register + KPLHIV, and optionally returns DataFrames."""
    typ = typology.strip().upper()
    ext = Path(file_name).suffix.lower()
    if ext not in {".xlsx", ".xlsb", ".xls", ".xlsm"}:
        fail_reg = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="Register",
            sheet_name="(N/A)",
            status="FAIL",
            expected_structure="Excel workbook (.xlsx, .xlsb, .xls) with 337-col Register",
            detected_structure=f"Unsupported extension '{ext}'",
            issues=[f"Unsupported file extension '{ext}' for {typ} dataset '{file_name}'."],
            corrective_action="Upload a valid .xlsx or .xlsb KP workbook.",
        )
        fail_kpl = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="KPLHIV",
            sheet_name="(N/A)",
            status="FAIL",
            expected_structure="Excel workbook (.xlsx, .xlsb, .xls) with 72-col KPLHIV",
            detected_structure=f"Unsupported extension '{ext}'",
            issues=[f"Unsupported file extension '{ext}'."],
            corrective_action="Upload a valid .xlsx or .xlsb KP workbook.",
        )
        return DatasetValidationResult(typ, file_name, False, fail_reg, fail_kpl, f"{typ}: Unsupported file type"), None, None

    if not file_bytes:
        fail_reg = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="Register",
            sheet_name="(N/A)",
            status="FAIL",
            expected_structure="Non-empty Excel workbook with 337-col Register",
            detected_structure="Empty file (0 bytes)",
            issues=[f"Uploaded {typ} file '{file_name}' is empty (0 bytes)."],
            corrective_action="Re-export and upload a non-empty Excel workbook.",
        )
        fail_kpl = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="KPLHIV",
            sheet_name="(N/A)",
            status="FAIL",
            expected_structure="Non-empty Excel workbook with 72-col KPLHIV",
            detected_structure="Empty file (0 bytes)",
            issues=[f"Uploaded {typ} file '{file_name}' is empty (0 bytes)."],
            corrective_action="Re-export and upload a non-empty Excel workbook.",
        )
        return DatasetValidationResult(typ, file_name, False, fail_reg, fail_kpl, f"{typ}: Empty file"), None, None

    try:
        wb = python_calamine.CalamineWorkbook.from_filelike(io.BytesIO(file_bytes))
        sheets = list(wb.sheet_names)
    except Exception as exc:
        err_msg = f"Workbook '{file_name}' could not be opened ({type(exc).__name__})."
        fail_reg = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="Register",
            sheet_name="(Unreadable)",
            status="FAIL",
            expected_structure="Readable Excel workbook with 'Register' and 'KPLHIV' sheets",
            detected_structure="Corrupt or password-protected file",
            issues=[err_msg],
            corrective_action="Verify file integrity and ensure workbook is not corrupted or password-locked.",
        )
        fail_kpl = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="KPLHIV",
            sheet_name="(Unreadable)",
            status="FAIL",
            expected_structure="Readable Excel workbook with 'KPLHIV' sheet",
            detected_structure="Corrupt or password-protected file",
            issues=[err_msg],
            corrective_action="Verify file integrity and ensure workbook is not corrupted or password-locked.",
        )
        return DatasetValidationResult(typ, file_name, False, fail_reg, fail_kpl, f"{typ}: Unreadable workbook"), None, None

    try:
        sheet_vis = visibility_map(get_workbook_sheet_inventory(file_bytes=file_bytes, file_name=file_name))
    except Exception:
        sheet_vis = {}

    reg_bundle: tuple[pd.DataFrame, int, int, dict[str, int]] | None = None
    kpl_bundle: tuple[pd.DataFrame, int, int, dict[str, int]] | None = None

    # 1. Register validation (single sheet read)
    reg_sheet, _ = _find_sheet_for_typology(sheets, typ, "Register", visibility=sheet_vis or None)
    if reg_sheet is None:
        reg_res = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="Register",
            sheet_name="(Missing)",
            status="FAIL",
            expected_structure=f"Worksheet 'Register' or '{typ}' with 337 columns",
            detected_structure=f"Sheets found: {sheets}",
            issues=[f"Missing Register worksheet in {typ} workbook '{file_name}'."],
            corrective_action=f"Rename or include a 'Register' (or '{typ}') worksheet containing the 337-column cohort table.",
        )
    else:
        reg_rows_raw = wb.get_sheet_by_name(reg_sheet).to_python(skip_empty_area=False)
        raw_h, c_cnt = _extract_raw_headers_and_width(reg_rows_raw, HEADER_SKIPROWS)
        if return_frames:
            reg_df, raw_cnt, blank_cnt = _rows_to_dataframe(reg_rows_raw, raw_h, c_cnt)
            reg_df, reg_val = filter_client_records(reg_df, kind="register")
            r_cnt = int(len(reg_df))
            reg_bundle = (
                reg_df,
                raw_cnt,
                blank_cnt + int(reg_val.blank_rows_excluded),
                {
                    "non_record_rows_excluded": int(reg_val.non_record_rows_excluded),
                    "partial_records": int(reg_val.partial_records),
                    "missing_uic_records": int(reg_val.missing_uic_records),
                    "valid_records": int(reg_val.valid_records),
                },
            )
        else:
            data_slice = reg_rows_raw[HEADER_SKIPROWS + 1 :] if len(reg_rows_raw) > HEADER_SKIPROWS + 1 else []
            r_cnt = sum(1 for r in data_slice if _is_row_non_empty(r))
        del reg_rows_raw
        reg_res = _validate_register_structure(typ, file_name, reg_sheet, raw_h, c_cnt, r_cnt)

    # 2. KPLHIV validation (single sheet read)
    kpl_sheet, _ = _find_sheet_for_typology(sheets, typ, "KPLHIV", visibility=sheet_vis or None)
    if kpl_sheet is None:
        kpl_res = WorksheetValidationResult(
            typology=typ,
            worksheet_kind="KPLHIV",
            sheet_name="(Missing)",
            status="FAIL",
            expected_structure="Worksheet 'KPLHIV' with 72 columns",
            detected_structure=f"Sheets found: {sheets}",
            issues=[f"Missing KPLHIV worksheet in {typ} workbook '{file_name}'."],
            corrective_action="Include a worksheet named 'KPLHIV' containing the 72-column HIV tracking table.",
        )
    else:
        kpl_rows_raw = wb.get_sheet_by_name(kpl_sheet).to_python(skip_empty_area=False)
        raw_h, c_cnt = _extract_raw_headers_and_width(kpl_rows_raw, HEADER_SKIPROWS)
        if return_frames:
            kpl_df, raw_cnt, blank_cnt = _rows_to_dataframe(kpl_rows_raw, raw_h, c_cnt)
            kpl_df, kpl_val = filter_client_records(kpl_df, kind="kplhiv")
            r_cnt = int(len(kpl_df))
            kpl_bundle = (
                kpl_df,
                raw_cnt,
                blank_cnt + int(kpl_val.blank_rows_excluded),
                {
                    "non_record_rows_excluded": int(kpl_val.non_record_rows_excluded),
                    "partial_records": int(kpl_val.partial_records),
                    "missing_uic_records": int(kpl_val.missing_uic_records),
                    "valid_records": int(kpl_val.valid_records),
                },
            )
        else:
            data_slice = kpl_rows_raw[HEADER_SKIPROWS + 1 :] if len(kpl_rows_raw) > HEADER_SKIPROWS + 1 else []
            r_cnt = sum(1 for r in data_slice if _is_row_non_empty(r))
        del kpl_rows_raw
        kpl_res = _validate_kplhiv_structure(typ, file_name, kpl_sheet, raw_h, c_cnt, r_cnt)

    del wb
    passed = reg_res.status == "PASS" and kpl_res.status == "PASS"
    msg = (
        f"{typ} PASS ({reg_res.row_count:,} Register / {kpl_res.row_count:,} KPLHIV)"
        if passed
        else f"{typ} FAIL ({len(reg_res.issues) + len(kpl_res.issues)} issue(s))"
    )
    ds_res = DatasetValidationResult(
        typology=typ,
        file_name=file_name,
        passed=passed,
        register_result=reg_res,
        kplhiv_result=kpl_res,
        summary_message=msg,
    )
    return ds_res, reg_bundle, kpl_bundle


def validate_single_consolidation_workbook(
    file_bytes: bytes, file_name: str, typology: str
) -> DatasetValidationResult:
    """Validates one uploaded typology workbook for Multi-Typology Consolidation (cached by SHA-256)."""
    typ = typology.strip().upper()
    if file_bytes:
        key = (typ, hashlib.sha256(file_bytes).hexdigest())
        cached = _VALIDATION_CACHE.get(key)
        if cached is not None and cached.file_name == file_name:
            return cached
    else:
        key = None

    ds_res, _, _ = _validate_single_workbook_core(file_bytes, file_name, typ, return_frames=False)
    if key is not None:
        if len(_VALIDATION_CACHE) >= _VALIDATION_CACHE_MAX:
            _VALIDATION_CACHE.pop(next(iter(_VALIDATION_CACHE)))
        _VALIDATION_CACHE[key] = ds_res
    return ds_res


def resolve_active_consolidation_typologies(
    files_by_typology: dict[str, tuple[str, bytes] | None],
    selected_typologies: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    """Resolves active KP typologies in canonical order for 2-5 dataset consolidation."""
    if selected_typologies is not None:
        normalized = [str(t).strip().upper() for t in selected_typologies if str(t).strip()]
        unknown = [t for t in normalized if t not in CONSOLIDATION_TYPOLOGIES]
        if unknown:
            raise ConsolidationValidationError(
                message=f"Unsupported KP typology selection: {', '.join(unknown)}.",
                remediation=f"Choose typologies from: {', '.join(CONSOLIDATION_TYPOLOGIES)}.",
            )
        selected_set = set(normalized)
        return [t for t in CONSOLIDATION_TYPOLOGIES if t in selected_set]

    return [
        t
        for t in CONSOLIDATION_TYPOLOGIES
        if (files_by_typology.get(t) is not None and bool(files_by_typology[t][1]))
        or (t in files_by_typology and files_by_typology[t] is not None)
    ]


def build_consolidated_file_label(
    included_typologies: list[str] | tuple[str, ...] | None,
) -> str:
    """Returns canonical filename tag for Consolidated outputs (all 5 vs regional subset)."""
    if not included_typologies:
        return "CONSOLIDATED"
    normalized = {str(t).strip().upper() for t in included_typologies if str(t).strip()}
    ordered = [t for t in CONSOLIDATION_TYPOLOGIES if t in normalized]
    if not ordered or len(ordered) == len(CONSOLIDATION_TYPOLOGIES):
        return "CONSOLIDATED"
    return "CONSOLIDATED_" + "_".join(ordered)


def validate_consolidation_workbooks(
    files_by_typology: dict[str, tuple[str, bytes] | None],
    selected_typologies: list[str] | tuple[str, ...] | None = None,
) -> ConsolidationValidationReport:
    """Validates 2 to 5 selected KP typology workbooks (subset of FSW, MSM, PWID, TG, VP)."""
    target_typologies = resolve_active_consolidation_typologies(
        files_by_typology, selected_typologies=selected_typologies
    )
    omitted_typologies = [t for t in CONSOLIDATION_TYPOLOGIES if t not in target_typologies]

    datasets: dict[str, DatasetValidationResult] = {}
    table_rows: list[dict[str, Any]] = []
    blocking_reasons: list[str] = []

    if len(target_typologies) < MIN_CONSOLIDATION_TYPOLOGIES:
        blocking_reasons.append(
            f"At least {MIN_CONSOLIDATION_TYPOLOGIES} KP typology workbooks are required for Consolidated Mode "
            f"(selected/uploaded: {len(target_typologies)}). Use Individual Mode to process a single typology."
        )

    all_uploaded = len(target_typologies) >= MIN_CONSOLIDATION_TYPOLOGIES and all(
        (files_by_typology.get(t) is not None and bool(files_by_typology[t][1]))
        for t in target_typologies
    )

    present_items = {
        t: files_by_typology[t]
        for t in target_typologies
        if files_by_typology.get(t) and files_by_typology[t][1]
    }
    validated_present: dict[str, DatasetValidationResult] = {}
    if present_items:
        max_workers = min(len(present_items), os.cpu_count() or 2, 5)
        if max_workers > 1:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = {
                    t: pool.submit(validate_single_consolidation_workbook, fbytes, fname, t)
                    for t, (fname, fbytes) in present_items.items()
                }
                for t in target_typologies:
                    if t in futures:
                        validated_present[t] = futures[t].result()
        else:
            for t, (fname, fbytes) in present_items.items():
                validated_present[t] = validate_single_consolidation_workbook(fbytes, fname, t)

    for typ in target_typologies:
        if typ in validated_present:
            ds_res = validated_present[typ]
        else:
            missing_reg = WorksheetValidationResult(
                typology=typ,
                worksheet_kind="Register",
                sheet_name="(Not Uploaded)",
                status="FAIL",
                expected_structure=f"337 columns in 'Register' or '{typ}'",
                detected_structure="No workbook uploaded",
                issues=[f"Missing {typ} workbook upload."],
                corrective_action=f"Upload the {typ} Excel workbook (.xlsx or .xlsb).",
            )
            missing_kpl = WorksheetValidationResult(
                typology=typ,
                worksheet_kind="KPLHIV",
                sheet_name="(Not Uploaded)",
                status="FAIL",
                expected_structure="72 columns in 'KPLHIV'",
                detected_structure="No workbook uploaded",
                issues=[f"Missing {typ} workbook upload."],
                corrective_action=f"Upload the {typ} Excel workbook (.xlsx or .xlsb).",
            )
            ds_res = DatasetValidationResult(
                typology=typ,
                file_name="(Not Uploaded)",
                passed=False,
                register_result=missing_reg,
                kplhiv_result=missing_kpl,
                summary_message=f"{typ}: Missing file upload",
            )

        datasets[typ] = ds_res
        if not ds_res.passed:
            for ws_res in (ds_res.register_result, ds_res.kplhiv_result):
                if ws_res.status == "FAIL":
                    blocking_reasons.append(
                        f"[{typ} / {ws_res.worksheet_kind}] {'; '.join(ws_res.issues)}"
                    )

        table_rows.append(
            {
                "Typology": typ,
                "Workbook": ds_res.file_name,
                "Register Sheet": ds_res.register_result.sheet_name,
                "Register Cols": f"{ds_res.register_result.col_count}/{EXPECTED_REGISTER_COLUMNS}",
                "Register Rows": ds_res.register_result.row_count,
                "Register Status": ds_res.register_result.status,
                "KPLHIV Sheet": ds_res.kplhiv_result.sheet_name,
                "KPLHIV Cols": f"{ds_res.kplhiv_result.col_count}/{EXPECTED_KPLHIV_COLUMNS}",
                "KPLHIV Rows": ds_res.kplhiv_result.row_count,
                "KPLHIV Status": ds_res.kplhiv_result.status,
                "Overall Status": "PASS" if ds_res.passed else "FAIL",
                "Expected Structure": (
                    "Register: 337 cols; KPLHIV: 72 cols"
                    if ds_res.passed
                    else f"Reg: {ds_res.register_result.expected_structure} | KPL: {ds_res.kplhiv_result.expected_structure}"
                ),
                "Detected Structure": (
                    f"Reg: {ds_res.register_result.col_count}c/{ds_res.register_result.row_count:,}r; KPL: {ds_res.kplhiv_result.col_count}c/{ds_res.kplhiv_result.row_count:,}r"
                ),
                "Corrective Action": (
                    "Ready for consolidation"
                    if ds_res.passed
                    else " | ".join(
                        act
                        for act in [
                            ds_res.register_result.corrective_action
                            if ds_res.register_result.status == "FAIL"
                            else "",
                            ds_res.kplhiv_result.corrective_action
                            if ds_res.kplhiv_result.status == "FAIL"
                            else "",
                        ]
                        if act
                    )
                ),
            }
        )

    # Cross-file structural compatibility verification across all active passed workbooks
    cross_issues = _cross_check_validation_datasets(datasets, ordered_typologies=target_typologies)
    blocking_reasons.extend(cross_issues)
    all_passed = (
        len(target_typologies) >= MIN_CONSOLIDATION_TYPOLOGIES
        and all_uploaded
        and all(d.passed for d in datasets.values())
        and not cross_issues
    )

    return ConsolidationValidationReport(
        all_uploaded=all_uploaded,
        all_passed=all_passed,
        datasets=datasets,
        cross_file_issues=cross_issues,
        validation_table_rows=table_rows,
        blocking_reasons=blocking_reasons,
        selected_typologies=target_typologies,
        omitted_typologies=omitted_typologies,
    )


def _count_duplicate_uics(df: pd.DataFrame, candidates: tuple[str, ...]) -> int:
    col = next((c for c in candidates if c in df.columns), None)
    if not col or df.empty:
        return 0
    s = df[col].dropna().astype(str).str.strip().str.upper()
    s = s[(s != "") & (~s.isin({"NAN", "NONE"}))]
    return int(s.duplicated(keep=False).sum())


def _cross_check_validation_datasets(
    datasets: dict[str, DatasetValidationResult],
    ordered_typologies: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    cross_issues: list[str] = []
    order = (
        [t for t in ordered_typologies if t in datasets]
        if ordered_typologies is not None
        else [t for t in CONSOLIDATION_TYPOLOGIES if t in datasets]
    )
    if len(order) >= MIN_CONSOLIDATION_TYPOLOGIES and all(datasets[t].passed for t in order):
        ref_typ = order[0]
        ref_reg_headers = datasets[ref_typ].register_result.normalized_headers
        ref_kpl_headers = datasets[ref_typ].kplhiv_result.normalized_headers
        for typ in order[1:]:
            reg_h = datasets[typ].register_result.normalized_headers
            if reg_h != ref_reg_headers:
                diffs = [
                    i + 1
                    for i, (a, b) in enumerate(zip(ref_reg_headers, reg_h))
                    if a != b
                ]
                cross_issues.append(
                    f"Cross-file Register compatibility mismatch between {ref_typ} and {typ} at column(s) {diffs[:5]}."
                )
            kpl_h = datasets[typ].kplhiv_result.normalized_headers
            kpl_diffs = [
                i + 1
                for i, (a, b) in enumerate(zip(ref_kpl_headers, kpl_h))
                if a != b and i not in {29, 67, 68, 69, 70}
            ]
            if kpl_diffs:
                cross_issues.append(
                    f"Cross-file KPLHIV compatibility mismatch between {ref_typ} and {typ} at column(s) {kpl_diffs[:5]}."
                )
    return cross_issues


def consolidate_kp_workbooks(
    files_by_typology: dict[str, tuple[str, bytes]],
    validation_report: ConsolidationValidationReport | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
    selected_typologies: list[str] | tuple[str, ...] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, ConsolidationAudit]:
    """Combines 2 to 5 validated KP workbooks in a single parallel pass per workbook.

    Matches `OPTMIZED_MERGING.ipynb` Cells 3-9 while eliminating redundant Excel re-reads:
    - Opens each selected typology workbook ONCE with calamine (concurrently across uploaded typologies),
      validating Register (337 cols) & KPLHIV (72 cols) and building clean DataFrames
      from the same in-memory row buffer.
    - Preserves `_source_typology` and `_source_file` provenance without overwriting
      valid dataset `key_vulnerable_population_type` values (e.g., FFX / TRU).
    """
    explicit_selection = (
        selected_typologies
        if selected_typologies is not None
        else (validation_report.selected_typologies if validation_report and validation_report.selected_typologies else None)
    )
    active_typologies = resolve_active_consolidation_typologies(
        files_by_typology, selected_typologies=explicit_selection
    )
    omitted_typologies = [t for t in CONSOLIDATION_TYPOLOGIES if t not in active_typologies]

    if len(active_typologies) < MIN_CONSOLIDATION_TYPOLOGIES:
        raise ConsolidationValidationError(
            message=(
                f"Consolidated Mode requires at least {MIN_CONSOLIDATION_TYPOLOGIES} KP typology "
                f"workbooks (received {len(active_typologies)})."
            ),
            remediation="Upload 2 to 5 KP typology workbooks (from FSW, MSM, PWID, TG, VP), or use Individual Mode for 1 dataset.",
        )

    missing = [
        t for t in active_typologies
        if not files_by_typology.get(t) or not files_by_typology[t][1]
    ]
    if missing:
        raise ConsolidationValidationError(
            message=f"Missing required KP workbook(s): {', '.join(missing)}.",
            remediation=f"Upload all selected KP typology workbooks ({', '.join(active_typologies)}).",
        )

    if validation_report is not None and not validation_report.all_passed:
        raise ConsolidationValidationError(
            message="Multi-typology structural validation failed: "
            + " | ".join(validation_report.blocking_reasons[:5]),
            remediation="Inspect the validation table and fix all failing worksheets before processing.",
        )

    def _load_one(
        typ: str,
    ) -> tuple[
        str,
        DatasetValidationResult,
        tuple[pd.DataFrame, int, int, dict[str, int]] | None,
        tuple[pd.DataFrame, int, int, dict[str, int]] | None,
    ]:
        fname, fbytes = files_by_typology[typ]
        ds_res, reg_b, kpl_b = _validate_single_workbook_core(
            fbytes, fname, typ, return_frames=True
        )
        return typ, ds_res, reg_b, kpl_b

    total_active = len(active_typologies)
    active_desc = ", ".join(active_typologies)
    if progress_callback:
        progress_callback(10.0, f"Reading & validating {total_active} KP workbooks ({active_desc})...")

    loaded: dict[
        str,
        tuple[
            DatasetValidationResult,
            tuple[pd.DataFrame, int, int, dict[str, int]] | None,
            tuple[pd.DataFrame, int, int, dict[str, int]] | None,
        ],
    ] = {}
    max_workers = min(total_active, os.cpu_count() or 2, 5)
    if max_workers > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_load_one, typ) for typ in active_typologies]
            done_cnt = 0
            for fut in as_completed(futs):
                typ, ds_res, reg_b, kpl_b = fut.result()
                loaded[typ] = (ds_res, reg_b, kpl_b)
                done_cnt += 1
                if progress_callback:
                    pct = 10.0 + (done_cnt / total_active) * 65.0
                    progress_callback(
                        pct,
                        f"Loaded {typ} ({ds_res.register_result.row_count:,} Register / {ds_res.kplhiv_result.row_count:,} KPLHIV) [{done_cnt}/{total_active}]...",
                    )
    else:
        for idx, typ in enumerate(active_typologies, start=1):
            _, ds_res, reg_b, kpl_b = _load_one(typ)
            loaded[typ] = (ds_res, reg_b, kpl_b)
            if progress_callback:
                pct = 10.0 + (idx / total_active) * 65.0
                progress_callback(
                    pct,
                    f"Loaded {typ} ({ds_res.register_result.row_count:,} Register / {ds_res.kplhiv_result.row_count:,} KPLHIV) [{idx}/{total_active}]...",
                )

    datasets = {t: loaded[t][0] for t in active_typologies}
    cross_issues = _cross_check_validation_datasets(datasets, ordered_typologies=active_typologies)
    blocking: list[str] = []
    for t in active_typologies:
        ds = datasets[t]
        if not ds.passed:
            for ws_res in (ds.register_result, ds.kplhiv_result):
                if ws_res.status == "FAIL":
                    blocking.append(f"[{t} / {ws_res.worksheet_kind}] {'; '.join(ws_res.issues)}")
    blocking.extend(cross_issues)
    if blocking:
        raise ConsolidationValidationError(
            message="Multi-typology structural validation failed: " + " | ".join(blocking[:5]),
            remediation="Inspect the structural validation table and fix all failing worksheets before processing.",
        )

    reg_frames: list[pd.DataFrame] = []
    kpl_frames: list[pd.DataFrame] = []
    stats_by_typ: dict[str, TypologyConsolidationStats] = {}

    total_reg_raw = 0
    total_reg_blank = 0
    total_reg_ret = 0
    total_kpl_raw = 0
    total_kpl_blank = 0
    total_kpl_ret = 0

    for typ in active_typologies:
        fname, _ = files_by_typology[typ]
        ds_val, reg_b, kpl_b = loaded[typ]
        assert reg_b is not None and kpl_b is not None
        clean_reg, reg_raw_cnt, reg_blank_cnt, reg_val_meta = reg_b
        clean_kpl, kpl_raw_cnt, kpl_blank_cnt, kpl_val_meta = kpl_b
        reg_ret_cnt = int(len(clean_reg))
        kpl_ret_cnt = int(len(clean_kpl))

        reg_dups = _count_duplicate_uics(
            clean_reg, ("kp_vp_unique_identifier_code", "kp_vp_unique_identifier_code_", "uic")
        )
        kpl_dups = _count_duplicate_uics(
            clean_kpl, ("program_uic", "kp_vp_unique_identifier_code_", "kp_vp_unique_identifier_code")
        )

        clean_reg.attrs["_source_typology"] = typ
        clean_reg.attrs["_source_file"] = fname
        clean_kpl.attrs["_source_typology"] = typ
        clean_kpl.attrs["_source_file"] = fname

        reg_frames.append(clean_reg)
        kpl_frames.append(clean_kpl)

        stats_by_typ[typ] = TypologyConsolidationStats(
            typology=typ,
            file_name=fname,
            register_sheet=ds_val.register_result.sheet_name,
            kplhiv_sheet=ds_val.kplhiv_result.sheet_name,
            register_raw_rows=reg_raw_cnt,
            register_blank_excluded=reg_blank_cnt,
            register_retained_rows=reg_ret_cnt,
            register_duplicate_uics=reg_dups,
            kplhiv_raw_rows=kpl_raw_cnt,
            kplhiv_blank_excluded=kpl_blank_cnt,
            kplhiv_retained_rows=kpl_ret_cnt,
            kplhiv_duplicate_uics=kpl_dups,
            record_validation={"register": reg_val_meta, "kplhiv": kpl_val_meta},
        )
        total_reg_raw += reg_raw_cnt
        total_reg_blank += reg_blank_cnt
        total_reg_ret += reg_ret_cnt
        total_kpl_raw += kpl_raw_cnt
        total_kpl_blank += kpl_blank_cnt
        total_kpl_ret += kpl_ret_cnt

    if progress_callback:
        progress_callback(85.0, f"Aligning 337 Register & 72 KPLHIV columns across {total_active} datasets...")

    # Notebook Cell 9: positional column alignment across uploaded datasets
    # Preserve exact PWID Register and VP KPLHIV column names when present, falling back to canonical schema.
    reg_ref_idx = active_typologies.index("PWID") if "PWID" in active_typologies else 0
    ref_reg_cols = list(reg_frames[reg_ref_idx].columns)
    for df in reg_frames:
        df.columns = ref_reg_cols
        df["_source_typology"] = df.attrs["_source_typology"]
        df["_source_file"] = df.attrs["_source_file"]

    if "VP" in active_typologies:
        ref_kpl_cols = list(kpl_frames[active_typologies.index("VP")].columns)
    else:
        dedup_canonical_kpl = _pandas_dedup_headers(list(KPLHIV_HEADERS))
        ref_kpl_cols = list(clean_names(pd.DataFrame(columns=dedup_canonical_kpl)).columns)
    for df in kpl_frames:
        df.columns = ref_kpl_cols
        df["_source_typology"] = df.attrs["_source_typology"]
        df["_source_file"] = df.attrs["_source_file"]

    consolidated_register = pd.concat(reg_frames, axis=0, ignore_index=True)
    consolidated_kplhiv = pd.concat(kpl_frames, axis=0, ignore_index=True)

    # Count cross-typology duplicate UICs (strictly retained, never silently discarded)
    cross_reg_dups = _count_duplicate_uics(
        consolidated_register,
        ("kp_vp_unique_identifier_code", "kp_vp_unique_identifier_code_", "uic"),
    )
    cross_kpl_dups = _count_duplicate_uics(
        consolidated_kplhiv,
        ("program_uic", "kp_vp_unique_identifier_code_", "kp_vp_unique_identifier_code"),
    )

    provenance_counts = (
        consolidated_register["_source_typology"]
        .astype(str)
        .value_counts()
        .to_dict()
    )
    typ_col = (
        "key_vulnerable_population_type"
        if "key_vulnerable_population_type" in consolidated_register.columns
        else "key_vulnerable_population_type_"
    )
    if typ_col in consolidated_register.columns:
        typ_dist = (
            consolidated_register[typ_col]
            .fillna("MISSING")
            .astype(str)
            .str.strip()
            .str.upper()
            .replace({"FISHERFOLK": "FFX"})
            .value_counts()
            .to_dict()
        )
    else:
        typ_dist = dict(provenance_counts)

    audit = ConsolidationAudit(
        per_typology=stats_by_typ,
        total_register_raw=total_reg_raw,
        total_register_blank_excluded=total_reg_blank,
        total_register_retained=total_reg_ret,
        consolidated_register_rows=int(len(consolidated_register)),
        register_reconciled=(int(len(consolidated_register)) == total_reg_ret),
        total_kplhiv_raw=total_kpl_raw,
        total_kplhiv_blank_excluded=total_kpl_blank,
        total_kplhiv_retained=total_kpl_ret,
        consolidated_kplhiv_rows=int(len(consolidated_kplhiv)),
        kplhiv_reconciled=(int(len(consolidated_kplhiv)) == total_kpl_ret),
        cross_typology_register_duplicate_uics=cross_reg_dups,
        cross_typology_kplhiv_duplicate_uics=cross_kpl_dups,
        duplicate_handling_policy=(
            "All non-empty records preserved with upload provenance (_source_typology, _source_file). "
            "Duplicate UICs are flagged in DQA rather than discarded; Consolidated analytics follow OPTMIZED_MERGING.ipynb "
            "Cell 19 row-wise evaluation and Cell 22 KPLHIV nunique(uic) deduplication."
        ),
        provenance_counts={str(k): int(v) for k, v in provenance_counts.items()},
        typology_distribution={str(k): int(v) for k, v in typ_dist.items()},
        included_typologies=list(active_typologies),
        omitted_typologies=omitted_typologies,
    )

    return consolidated_register, consolidated_kplhiv, audit
