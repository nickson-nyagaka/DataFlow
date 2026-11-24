"""Pre-Processing Template Concordance Validator for AYP Trackers.

Audits uploaded workbooks before analytical calculations or DQA are executed.
Zero dependencies on KP template_validator.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from AYP.config.models import AYPConfig, load_ayp_config
from AYP.core.normalizer import clean_column_name


@dataclass
class AYPCheckItem:
    worksheet: str
    check_name: str
    status: str  # Passed, Failed, Warning
    problem: str = ""
    remediation: str = ""


@dataclass
class AYPValidationReport:
    is_valid: bool
    detected_format: str
    detected_sheets: list[str]
    items: list[AYPCheckItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _load_first_rows(file_source: bytes | str | Path, sheet_name: str, n_rows: int = 10) -> pd.DataFrame:
    """Reads the first n rows in a single fast, buffered operation using calamine/openpyxl."""
    target = io.BytesIO(file_source) if isinstance(file_source, bytes) else Path(file_source)
    try:
        return pd.read_excel(target, sheet_name=sheet_name, nrows=n_rows, header=None, engine="calamine")
    except Exception:
        if isinstance(target, io.BytesIO):
            target.seek(0)
        try:
            return pd.read_excel(target, sheet_name=sheet_name, nrows=n_rows, header=None, engine="openpyxl")
        except Exception:
            return pd.DataFrame()


def validate_ayp_tracker_file(
    file_source: bytes | str | Path,
    expected_sheet: str,
    expected_skiprows: int,
    required_columns: list[str],
    is_optional: bool = False,
) -> tuple[bool, list[str], list[AYPCheckItem]]:
    """Validates an uploaded tracker workbook quickly and reliably."""
    errors: list[str] = []
    items: list[AYPCheckItem] = []

    # 1. Format check
    if isinstance(file_source, (str, Path)):
        p = Path(file_source)
        if not p.exists():
            return False, [f"File not found: {p.name}"], [
                AYPCheckItem(expected_sheet, "File existence", "Failed", f"File not found: {p.name}")
            ]
        ext = p.suffix.lower()
    else:
        ext = ".xlsx"

    valid_exts = {".xlsx", ".xlsb", ".xlsm", ".xls", ".csv"}
    if ext not in valid_exts:
        return False, [f"Invalid extension: {ext}"], [
            AYPCheckItem(expected_sheet, "File format", "Failed", f"Format '{ext}' not supported.")
        ]

    # 2. Sheet existence
    target = io.BytesIO(file_source) if isinstance(file_source, bytes) else Path(file_source)
    try:
        xl = pd.ExcelFile(target)
        sheets = xl.sheet_names
    except Exception as exc:
        return False, [f"Cannot read Excel sheets: {exc}"], [
            AYPCheckItem(expected_sheet, "Workbook parsing", "Failed", str(exc))
        ]

    matched_sheets = [s for s in sheets if s.strip().lower() == expected_sheet.strip().lower()]
    if not matched_sheets:
        errors.append(f"Worksheet '{expected_sheet}' not found in workbook (detected sheets: {sheets}).")
        items.append(
            AYPCheckItem(
                worksheet=expected_sheet,
                check_name="Worksheet existence",
                status="Failed",
                problem=f"Required worksheet '{expected_sheet}' was not found.",
                remediation=f"Ensure your workbook contains a tab named '{expected_sheet}'.",
            )
        )
        return False, errors, items

    actual_sheet = matched_sheets[0]
    items.append(AYPCheckItem(actual_sheet, "Worksheet existence", "Passed"))

    # 3. Fast header row check (read first 10 rows once in memory)
    top_df = _load_first_rows(file_source, actual_sheet, n_rows=10)
    if top_df.empty or len(top_df) <= expected_skiprows:
        errors.append(f"Worksheet '{actual_sheet}' does not have enough rows for headers at Row {expected_skiprows + 1}.")
        items.append(
            AYPCheckItem(
                actual_sheet,
                "Header row",
                "Failed",
                problem=f"Worksheet has fewer than {expected_skiprows + 1} rows.",
            )
        )
        return False, errors, items

    # Check expected header row
    raw_headers = [str(c).strip() for c in top_df.iloc[expected_skiprows].tolist() if pd.notnull(c)]
    normalized_headers = [clean_column_name(h) for h in raw_headers]

    missing_cols = [c for c in required_columns if c not in normalized_headers]

    if not missing_cols:
        items.append(
            AYPCheckItem(
                actual_sheet,
                "Column structure",
                "Passed",
                f"All {len(required_columns)} required columns confirmed at Row {expected_skiprows + 1}."
            )
        )
        return True, errors, items

    # 4. If missing, scan in-memory rows for displaced header (instantaneous, 0ms)
    found_row = -1
    for r in range(min(10, len(top_df))):
        if r == expected_skiprows:
            continue
        row_headers = [clean_column_name(str(c).strip()) for c in top_df.iloc[r].tolist() if pd.notnull(c)]
        if all(c in row_headers for c in required_columns[:min(4, len(required_columns))]):
            found_row = r
            break

    if found_row != -1:
        msg = f"Headers detected on Row {found_row + 1} instead of expected Row {expected_skiprows + 1}."
        errors.append(msg)
        items.append(
            AYPCheckItem(
                actual_sheet,
                "Header row position",
                "Failed",
                problem=msg,
                remediation=f"Shift rows so headers start on Row {expected_skiprows + 1}, or adjust AYP configuration.",
            )
        )
    else:
        msg = f"Missing required columns in '{actual_sheet}': {', '.join(missing_cols[:5])}."
        errors.append(msg)
        items.append(
            AYPCheckItem(
                actual_sheet,
                "Required columns",
                "Failed",
                problem=msg,
                remediation=f"Ensure columns {missing_cols[:5]} are present in '{actual_sheet}'.",
            )
        )

    return False, errors, items
