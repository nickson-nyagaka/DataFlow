"""Schema, structural, and cross-file validators for Power BI publications."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from core.powerbi.summary_exporter import (
    AGYW_POWERBI_SHEET_NAME,
    AGYW_POWERBI_SUMMARY_COLUMNS,
    KVP_POWERBI_SHEET_NAME,
    KVP_POWERBI_SUMMARY_COLUMNS,
)

KVP_REQUIRED_REGISTER_COLUMNS: tuple[str, ...] = (
    "county",
    "sr_name",
    "region",
    "key_vulnerable_population_type",
    "age_sex_group",
    "peer_educator_code",
)

AGYW_REQUIRED_REGISTER_COLUMNS: tuple[str, ...] = (
    "county",
    "sr_name",
    "region",
    "pe_name",
    "name_of_peer_ayp",
)

KVP_REQUIRED_SUMMARY_COLUMNS: tuple[str, ...] = KVP_POWERBI_SUMMARY_COLUMNS
AGYW_REQUIRED_SUMMARY_COLUMNS: tuple[str, ...] = AGYW_POWERBI_SUMMARY_COLUMNS


class PowerBIValidationError(ValueError):
    """Raised when staged Power BI publication files fail validation."""

    def __init__(self, message: str, issues: list[str] | None = None) -> None:
        self.issues = issues or [message]
        super().__init__(message)


def _validate_register_csv_common(
    csv_path: str | Path,
    label: str,
    required_columns: tuple[str, ...],
    non_null_columns: tuple[str, ...],
    expected_row_count: int | None = None,
) -> dict[str, Any]:
    """Shared CSV validation for KVP and AGYW Register exports."""
    p = Path(csv_path)
    issues: list[str] = []

    if not p.is_file() or p.stat().st_size == 0:
        raise PowerBIValidationError(f"{label} Register CSV is missing or empty: {p.name}")

    try:
        df = pd.read_csv(p, encoding="utf-8", low_memory=False)
    except Exception as exc:
        raise PowerBIValidationError(f"{label} Register CSV is unreadable ({p.name}): {exc}") from exc

    if df.empty:
        issues.append(f"{label} Register CSV contains 0 data rows.")

    if expected_row_count is not None and len(df) != expected_row_count:
        issues.append(
            f"{label} Register CSV row count mismatch: expected {expected_row_count}, found {len(df)}."
        )

    missing_cols = [c for c in required_columns if c not in df.columns]
    if missing_cols:
        issues.append(f"{label} Register CSV missing required columns: {', '.join(missing_cols)}.")

    for col in non_null_columns:
        if col in df.columns and df[col].isna().all():
            issues.append(f"{label} Register CSV column '{col}' is completely null.")

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)

    return {"row_count": int(len(df)), "column_count": int(len(df.columns))}


def _validate_flat_summary_excel_common(
    xlsx_path: str | Path,
    *,
    label: str,
    expected_sheet: str,
    expected_columns: tuple[str, ...],
    expected_data_rows: int | None = None,
) -> dict[str, Any]:
    """Validates a strictly flat, 1-header-row, zero-merged-cell Power BI summary workbook."""
    p = Path(xlsx_path)
    issues: list[str] = []

    if not p.is_file() or p.stat().st_size == 0:
        raise PowerBIValidationError(f"{label} Summary workbook is missing or empty: {p.name}")

    try:
        wb = openpyxl.load_workbook(p, read_only=False, data_only=False)
    except Exception as exc:
        raise PowerBIValidationError(f"{label} Summary workbook is unreadable ({p.name}): {exc}") from exc

    try:
        if expected_sheet not in wb.sheetnames:
            raise PowerBIValidationError(
                f"{label} Summary workbook missing required worksheet '{expected_sheet}'."
            )

        ws = wb[expected_sheet]
        merged_count = len(ws.merged_cells.ranges)
        if merged_count > 0:
            issues.append(
                f"Worksheet '{expected_sheet}' contains {merged_count} merged cell range(s); "
                "Power BI flat summaries must have 1 unmerged header row."
            )

        all_rows = [
            row
            for row in ws.iter_rows(values_only=True)
            if any(v is not None and str(v).strip() != "" for v in row)
        ]
        if len(all_rows) < 2:
            issues.append(
                f"Worksheet '{expected_sheet}' has insufficient rows ({len(all_rows)}; expected >= 2 with 1 header row + data)."
            )
            col_count = len(all_rows[0]) if all_rows else 0
            data_rows: list[tuple[Any, ...]] = []
        else:
            raw_hdrs = list(all_rows[0])
            while raw_hdrs and (raw_hdrs[-1] is None or str(raw_hdrs[-1]).strip() == ""):
                raw_hdrs.pop()
            row1_headers = [str(c).strip() if c is not None else "" for c in raw_hdrs]
            col_count = len(row1_headers)

            if any(h == "" for h in row1_headers):
                issues.append(f"Worksheet '{expected_sheet}' Row 1 contains blank header cell(s).")

            if len(row1_headers) != len(set(row1_headers)):
                dups = sorted({h for h in row1_headers if row1_headers.count(h) > 1})
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 1 contains duplicate column names: {', '.join(dups)}."
                )

            missing_cols = [c for c in expected_columns if c not in row1_headers]
            if missing_cols:
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 1 missing required columns: {', '.join(missing_cols[:10])}"
                    + (f" (+{len(missing_cols) - 10} more)." if len(missing_cols) > 10 else ".")
                )
            elif row1_headers != list(expected_columns):
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 1 columns do not match expected flat {label} schema "
                    f"(expected {len(expected_columns)} columns, found {len(row1_headers)})."
                )

            data_rows = all_rows[1:]
            if not data_rows:
                issues.append(f"Worksheet '{expected_sheet}' contains 0 summary data rows.")
            else:
                has_total_row = any(str(r[0] or "").strip().upper() == "TOTAL" for r in data_rows)
                if has_total_row:
                    issues.append(
                        f"Worksheet '{expected_sheet}' contains a 'TOTAL' footer row; "
                        "Power BI flat tables must contain only raw summary rows."
                    )
                if expected_data_rows is not None and len(data_rows) != expected_data_rows:
                    issues.append(
                        f"Worksheet '{expected_sheet}' data row count mismatch: expected {expected_data_rows}, found {len(data_rows)}."
                    )
    finally:
        wb.close()

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)

    return {
        "sheet_name": expected_sheet,
        "rows": int(len(data_rows)),
        "columns": int(col_count),
    }


def validate_kvp_register_csv(
    csv_path: str | Path,
    expected_row_count: int | None = None,
) -> dict[str, Any]:
    """Validates staged KVP_Register.csv for readability, schema, and non-emptiness."""
    return _validate_register_csv_common(
        csv_path=csv_path,
        label="KVP",
        required_columns=KVP_REQUIRED_REGISTER_COLUMNS,
        non_null_columns=("county", "sr_name", "region", "key_vulnerable_population_type"),
        expected_row_count=expected_row_count,
    )


def validate_agyw_register_csv(
    csv_path: str | Path,
    expected_row_count: int | None = None,
) -> dict[str, Any]:
    """Validates staged AGYW_Register.csv for readability, schema, and non-emptiness."""
    return _validate_register_csv_common(
        csv_path=csv_path,
        label="AGYW",
        required_columns=AGYW_REQUIRED_REGISTER_COLUMNS,
        non_null_columns=("county", "sr_name", "region"),
        expected_row_count=expected_row_count,
    )


def validate_kvp_summary_excel(
    xlsx_path: str | Path,
    expected_data_rows: int | None = None,
) -> dict[str, Any]:
    """Validates staged KVP_Summary.xlsx against the flat single-header Power BI KVP schema."""
    return _validate_flat_summary_excel_common(
        xlsx_path,
        label="KVP",
        expected_sheet=KVP_POWERBI_SHEET_NAME,
        expected_columns=KVP_POWERBI_SUMMARY_COLUMNS,
        expected_data_rows=expected_data_rows,
    )


def validate_agyw_summary_excel(
    xlsx_path: str | Path,
    expected_data_rows: int | None = None,
) -> dict[str, Any]:
    """Validates staged AGYW_Summary.xlsx against the flat single-header Power BI AGYW schema."""
    return _validate_flat_summary_excel_common(
        xlsx_path,
        label="AGYW",
        expected_sheet=AGYW_POWERBI_SHEET_NAME,
        expected_columns=AGYW_POWERBI_SUMMARY_COLUMNS,
        expected_data_rows=expected_data_rows,
    )


def validate_kvp_cross_file(
    register_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    session_id: str,
    population: str,
    period_mode: str,
) -> None:
    """Validates session alignment, eligibility, and cohort reconciliation across KVP Register & Summary."""
    issues: list[str] = []

    if str(population).strip().upper() != "CONSOLIDATED":
        issues.append(
            f"Only CONSOLIDATED KVP is eligible for Power BI publication (got '{population}')."
        )
    if str(period_mode).strip().upper() != "SEM":
        issues.append(
            f"Only full SEM reporting period is eligible for KVP Power BI publication (got '{period_mode}')."
        )
    if not str(session_id).strip():
        issues.append("Source processing session ID is missing.")
    if register_df is None or register_df.empty:
        issues.append("Cleaned KVP Register is empty.")
    if summary_df is None or summary_df.empty:
        issues.append("KVP Summary DataFrame is empty.")

    if (
        register_df is not None
        and not register_df.empty
        and summary_df is not None
        and not summary_df.empty
    ):
        age_cols = [c for c in ("Below 15", "15-19", "20-24", "25+") if c in summary_df.columns]
        if len(age_cols) == 4:
            summary_rows_total = int(summary_df[age_cols].sum().sum())
            if summary_rows_total < len(register_df):
                issues.append(
                    f"Cross-file row mismatch: Deduplicated Register has {len(register_df)} rows, "
                    f"exceeding Summary age-bracket total ({summary_rows_total})."
                )

        if "TotalCohort" in summary_df.columns:
            summary_cohort = int(summary_df["TotalCohort"].sum())
            if summary_cohort <= 0 or summary_cohort > len(register_df):
                issues.append(
                    f"Cross-file cohort mismatch: Register has {len(register_df)} rows, "
                    f"but Summary TotalCohort sums to {summary_cohort}."
                )

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)


def validate_agyw_cross_file(
    register_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    session_id: str,
    period_mode: str,
) -> None:
    """Validates session alignment, semester period, and cohort reconciliation for AGYW."""
    issues: list[str] = []

    if str(period_mode).strip().upper() != "SEM":
        issues.append(
            f"AGYW Power BI publication preserves semester-based processing (expected SEM, got '{period_mode}')."
        )
    if not str(session_id).strip():
        issues.append("Source processing session ID is missing.")
    if register_df is None or register_df.empty:
        issues.append("Cleaned AGYW Register is empty.")
    if summary_df is None or summary_df.empty:
        issues.append("AGYW Summary DataFrame is empty.")

    if (
        register_df is not None
        and not register_df.empty
        and summary_df is not None
        and not summary_df.empty
        and "TotalCohort" in summary_df.columns
    ):
        summary_cohort = int(summary_df["TotalCohort"].sum())
        if summary_cohort != len(register_df):
            issues.append(
                f"Cross-file cohort mismatch: AGYW Register has {len(register_df)} rows, "
                f"but Summary TotalCohort sums to {summary_cohort}."
            )

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)
