"""Schema, structural, and cross-file validators for Power BI publications."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from reporting.template_manager import get_template_manager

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

AGYW_REQUIRED_SUMMARY_COLUMNS: tuple[str, ...] = (
    "County",
    "SR Name",
    "Region",
    "TotalCohort",
    "TotalPE",
    "HTS",
    "PREP",
    "DefinedPackage",
    "STI_Screened",
    "TB_Screened",
    "Received_condom",
)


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


def validate_agyw_summary_excel(
    xlsx_path: str | Path,
    expected_data_rows: int | None = None,
) -> dict[str, Any]:
    """Validates staged AGYW_Summary.xlsx against the Summary_AGYW Sheet1 layout."""
    p = Path(xlsx_path)
    issues: list[str] = []

    if not p.is_file() or p.stat().st_size == 0:
        raise PowerBIValidationError(f"AGYW Summary workbook is missing or empty: {p.name}")

    try:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=False)
    except Exception as exc:
        raise PowerBIValidationError(f"AGYW Summary workbook is unreadable ({p.name}): {exc}") from exc

    try:
        expected_sheet = "Sheet1"
        if expected_sheet not in wb.sheetnames:
            raise PowerBIValidationError(
                f"AGYW Summary workbook missing required worksheet '{expected_sheet}'."
            )

        ws = wb[expected_sheet]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 4:
            issues.append(
                f"Worksheet '{expected_sheet}' has insufficient rows ({len(rows)}; expected >= 4 including headers and TOTAL)."
            )
            col_count = len(rows[1]) if len(rows) > 1 else 0
        else:
            row2_headers = [str(c).strip() if c is not None else "" for c in rows[1]]
            col_count = len(row2_headers)
            missing_hdrs = [h for h in AGYW_REQUIRED_SUMMARY_COLUMNS if h not in row2_headers]
            if missing_hdrs:
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 2 missing required columns: {', '.join(missing_hdrs)}."
                )

            data_rows = rows[2:-1]
            if not data_rows:
                issues.append(f"Worksheet '{expected_sheet}' contains 0 summary data rows.")
            elif expected_data_rows is not None and len(data_rows) != expected_data_rows:
                issues.append(
                    f"Worksheet '{expected_sheet}' data row count mismatch: expected {expected_data_rows}, found {len(data_rows)}."
                )
    finally:
        wb.close()

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)

    return {
        "sheet_name": expected_sheet,
        "rows": int(len(rows) - 3),
        "columns": int(col_count),
    }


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

    return {"row_count": int(len(df)), "column_count": int(len(df.columns))}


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
    """Validates staged KVP_Summary.xlsx against the CONSOLIDATED_Summary SEM template."""
    p = Path(xlsx_path)
    issues: list[str] = []

    if not p.is_file() or p.stat().st_size == 0:
        raise PowerBIValidationError(f"KVP Summary workbook is missing or empty: {p.name}")

    try:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=False)
    except Exception as exc:
        raise PowerBIValidationError(f"KVP Summary workbook is unreadable ({p.name}): {exc}") from exc

    try:
        manager = get_template_manager()
        expected_sheet = manager.get_sheet_name_for("CONSOLIDATED", "SEM")
        layout = manager.get_layout_for("CONSOLIDATED", "SEM")
        expected_subheaders = layout.all_subheaders
        expected_col_count = len(layout.all_columns)

        if expected_sheet not in wb.sheetnames:
            raise PowerBIValidationError(
                f"KVP Summary workbook missing required worksheet '{expected_sheet}'."
            )

        ws = wb[expected_sheet]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 4:
            issues.append(
                f"Worksheet '{expected_sheet}' has insufficient rows ({len(rows)}; expected >= 4 including headers and TOTAL)."
            )
        else:
            row2_subheaders = [str(c).strip() if c is not None else "" for c in rows[1][:expected_col_count]]
            expected_norm = [str(c).strip() for c in expected_subheaders]
            if len(rows[1]) < expected_col_count or row2_subheaders != expected_norm:
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 2 subheaders do not match CONSOLIDATED SEM template."
                )

            data_rows = rows[2:-1]  # Exclude 2 header rows and final TOTAL row
            if not data_rows:
                issues.append(f"Worksheet '{expected_sheet}' contains 0 summary data rows.")
            elif expected_data_rows is not None and len(data_rows) != expected_data_rows:
                issues.append(
                    f"Worksheet '{expected_sheet}' data row count mismatch: expected {expected_data_rows}, found {len(data_rows)}."
                )
    finally:
        wb.close()

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)


def validate_agyw_summary_excel(
    xlsx_path: str | Path,
    expected_data_rows: int | None = None,
) -> dict[str, Any]:
    """Validates staged AGYW_Summary.xlsx against the Summary_AGYW Sheet1 layout."""
    p = Path(xlsx_path)
    issues: list[str] = []

    if not p.is_file() or p.stat().st_size == 0:
        raise PowerBIValidationError(f"AGYW Summary workbook is missing or empty: {p.name}")

    try:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=False)
    except Exception as exc:
        raise PowerBIValidationError(f"AGYW Summary workbook is unreadable ({p.name}): {exc}") from exc

    try:
        expected_sheet = "Sheet1"
        if expected_sheet not in wb.sheetnames:
            raise PowerBIValidationError(
                f"AGYW Summary workbook missing required worksheet '{expected_sheet}'."
            )

        ws = wb[expected_sheet]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 4:
            issues.append(
                f"Worksheet '{expected_sheet}' has insufficient rows ({len(rows)}; expected >= 4 including headers and TOTAL)."
            )
            col_count = len(rows[1]) if len(rows) > 1 else 0
        else:
            row2_headers = [str(c).strip() if c is not None else "" for c in rows[1]]
            col_count = len(row2_headers)
            missing_hdrs = [h for h in AGYW_REQUIRED_SUMMARY_COLUMNS if h not in row2_headers]
            if missing_hdrs:
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 2 missing required columns: {', '.join(missing_hdrs)}."
                )

            data_rows = rows[2:-1]
            if not data_rows:
                issues.append(f"Worksheet '{expected_sheet}' contains 0 summary data rows.")
            elif expected_data_rows is not None and len(data_rows) != expected_data_rows:
                issues.append(
                    f"Worksheet '{expected_sheet}' data row count mismatch: expected {expected_data_rows}, found {len(data_rows)}."
                )
    finally:
        wb.close()

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)

    return {
        "sheet_name": expected_sheet,
        "rows": int(len(rows) - 3),
        "columns": int(col_count),
    }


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

    return {
        "sheet_name": expected_sheet,
        "rows": int(len(rows) - 3),
        "columns": int(expected_col_count),
    }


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


def validate_agyw_summary_excel(
    xlsx_path: str | Path,
    expected_data_rows: int | None = None,
) -> dict[str, Any]:
    """Validates staged AGYW_Summary.xlsx against the Summary_AGYW Sheet1 layout."""
    p = Path(xlsx_path)
    issues: list[str] = []

    if not p.is_file() or p.stat().st_size == 0:
        raise PowerBIValidationError(f"AGYW Summary workbook is missing or empty: {p.name}")

    try:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=False)
    except Exception as exc:
        raise PowerBIValidationError(f"AGYW Summary workbook is unreadable ({p.name}): {exc}") from exc

    try:
        expected_sheet = "Sheet1"
        if expected_sheet not in wb.sheetnames:
            raise PowerBIValidationError(
                f"AGYW Summary workbook missing required worksheet '{expected_sheet}'."
            )

        ws = wb[expected_sheet]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 4:
            issues.append(
                f"Worksheet '{expected_sheet}' has insufficient rows ({len(rows)}; expected >= 4 including headers and TOTAL)."
            )
            col_count = len(rows[1]) if len(rows) > 1 else 0
        else:
            row2_headers = [str(c).strip() if c is not None else "" for c in rows[1]]
            col_count = len(row2_headers)
            missing_hdrs = [h for h in AGYW_REQUIRED_SUMMARY_COLUMNS if h not in row2_headers]
            if missing_hdrs:
                issues.append(
                    f"Worksheet '{expected_sheet}' Row 2 missing required columns: {', '.join(missing_hdrs)}."
                )

            data_rows = rows[2:-1]
            if not data_rows:
                issues.append(f"Worksheet '{expected_sheet}' contains 0 summary data rows.")
            elif expected_data_rows is not None and len(data_rows) != expected_data_rows:
                issues.append(
                    f"Worksheet '{expected_sheet}' data row count mismatch: expected {expected_data_rows}, found {len(data_rows)}."
                )
    finally:
        wb.close()

    if issues:
        raise PowerBIValidationError("; ".join(issues), issues=issues)

    return {
        "sheet_name": expected_sheet,
        "rows": int(len(rows) - 3),
        "columns": int(col_count),
    }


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
