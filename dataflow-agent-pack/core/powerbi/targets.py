"""Independent KVP and AGYW Power BI targets template, validation, and replacement."""

from __future__ import annotations

import math
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from core.config_models import PowerBISettings
from core.powerbi.config import PowerBIDataset, PowerBIPaths, normalize_dataset, resolve_powerbi_paths
from core.powerbi.metadata import OneDriveSyncRecord
from core.powerbi.onedrive import sync_targets_to_onedrive
from core.powerbi.publisher import PublicationFileLockError

TARGETS_REQUIRED_COLUMNS: tuple[str, ...] = (
    "region",
    "county",
    "sr_name",
    "key_vulnerable_population_type_",
    "DP_Target",
    "HTS_Target",
    "PrEP_Target",
)

TARGETS_TEXT_COLUMNS: tuple[str, ...] = (
    "region",
    "county",
    "sr_name",
    "key_vulnerable_population_type_",
)

TARGETS_NUMERIC_COLUMNS: tuple[str, ...] = (
    "DP_Target",
    "HTS_Target",
    "PrEP_Target",
)

_REFERENCE_FILENAMES: dict[PowerBIDataset, str] = {
    "KVP": "TARGETS KVP.xlsx",
    "AGYW": "TARGETS AGYW.xlsx",
}


class TargetsValidationError(ValueError):
    """Raised when an uploaded targets workbook fails structural or data validation."""

    def __init__(self, message: str, issues: list[str] | None = None) -> None:
        self.issues = issues or [message]
        super().__init__(message)


@dataclass(frozen=True)
class TargetsValidationResult:
    """Validation summary for a targets workbook."""

    dataset: PowerBIDataset
    sheet_name: str
    row_count: int
    columns: tuple[str, ...]


@dataclass(frozen=True)
class TargetsUploadResult:
    """Result of a validated immediate targets replacement."""

    dataset: PowerBIDataset
    active_path: Path
    validation: TargetsValidationResult
    replaced_at: str
    onedrive_sync: OneDriveSyncRecord | None = None


def _default_reference_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "reference"


def ensure_targets_template(
    dataset: str,
    paths: PowerBIPaths | None = None,
    reference_dir: str | Path | None = None,
) -> Path:
    """Ensures the approved targets template exists and matches the reference template in reference/."""
    ds = normalize_dataset(dataset)
    if paths is None:
        paths, _ = resolve_powerbi_paths()
    paths.ensure_directories()
    ds_paths = paths.for_dataset(ds)
    if ds_paths.targets_active.resolve().parent == ds_paths.latest_register.resolve().parent:
        raise ValueError("Targets active path cannot target Power BI Latest/ directory.")
    if ds_paths.targets_template.resolve().parent == ds_paths.latest_register.resolve().parent:
        raise ValueError("Targets template path cannot target Power BI Latest/ directory.")

    ref_root = Path(reference_dir) if reference_dir is not None else _default_reference_dir()
    ref_file = ref_root / _REFERENCE_FILENAMES[ds]
    if ref_file.is_file():
        needs_copy = not ds_paths.targets_template.is_file()
        if not needs_copy:
            ref_st = ref_file.stat()
            dst_st = ds_paths.targets_template.stat()
            if ref_st.st_size != dst_st.st_size or ref_st.st_mtime_ns > dst_st.st_mtime_ns:
                needs_copy = ds_paths.targets_template.read_bytes() != ref_file.read_bytes()
        if needs_copy:
            shutil.copy2(ref_file, ds_paths.targets_template)
        return ds_paths.targets_template

    if ds_paths.targets_template.is_file():
        return ds_paths.targets_template

    # Fallback: construct clean schema-compliant template if reference file is absent
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = ds_paths.targets_sheet_name
    ws.append(list(TARGETS_REQUIRED_COLUMNS))
    wb.save(ds_paths.targets_template)
    wb.close()
    return ds_paths.targets_template


def validate_targets_workbook(
    xlsx_path: str | Path,
    dataset: str,
) -> TargetsValidationResult:
    """Validates a KVP or AGYW targets workbook against its approved template contract."""
    ds = normalize_dataset(dataset)
    p = Path(xlsx_path)
    if not p.is_file() or p.stat().st_size == 0:
        raise TargetsValidationError(f"Targets workbook is missing or empty: {p.name}")

    expected_sheet = "kvp_tag" if ds == "KVP" else "AGYW TAG"
    issues: list[str] = []

    try:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    except Exception as exc:
        raise TargetsValidationError(f"Targets workbook is unreadable ({p.name}): {exc}") from exc

    try:
        if expected_sheet not in wb.sheetnames:
            raise TargetsValidationError(
                f"{ds} targets workbook missing required worksheet '{expected_sheet}'. "
                f"Found sheets: {', '.join(wb.sheetnames)}."
            )

        ws = wb[expected_sheet]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            raise TargetsValidationError(f"Worksheet '{expected_sheet}' is empty.")

        raw_headers = [str(c).strip() if c is not None else "" for c in rows[0][: len(TARGETS_REQUIRED_COLUMNS)]]
        if len(rows[0]) < len(TARGETS_REQUIRED_COLUMNS) or tuple(raw_headers) != TARGETS_REQUIRED_COLUMNS:
            issues.append(
                f"Worksheet '{expected_sheet}' columns must match {list(TARGETS_REQUIRED_COLUMNS)} in exact order; "
                f"found {list(rows[0])}."
            )
            raise TargetsValidationError("; ".join(issues), issues=issues)

        data_rows = [r for r in rows[1:] if any(cell is not None and str(cell).strip() != "" for cell in r)]
        if not data_rows:
            issues.append(f"Worksheet '{expected_sheet}' contains 0 target data rows.")

        for row_idx, row in enumerate(data_rows, start=2):
            for col_idx, col_name in enumerate(TARGETS_REQUIRED_COLUMNS):
                val = row[col_idx] if col_idx < len(row) else None
                if col_name in TARGETS_TEXT_COLUMNS:
                    if val is None or not str(val).strip():
                        issues.append(f"Row {row_idx}: '{col_name}' is missing or blank.")
                elif col_name in TARGETS_NUMERIC_COLUMNS:
                    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                        issues.append(f"Row {row_idx}: '{col_name}' must be a non-negative integer (got {val!r}).")
                    else:
                        fval = float(val)
                        if not math.isfinite(fval) or fval < 0 or fval != int(fval):
                            issues.append(
                                f"Row {row_idx}: '{col_name}' must be a non-negative whole number (got {val!r})."
                            )
    finally:
        wb.close()

    if issues:
        raise TargetsValidationError("; ".join(issues[:10]), issues=issues)

    return TargetsValidationResult(
        dataset=ds,
        sheet_name=expected_sheet,
        row_count=len(data_rows),
        columns=TARGETS_REQUIRED_COLUMNS,
    )


def upload_targets_workbook(
    dataset: str,
    file_bytes: bytes,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    sync_onedrive: bool = False,
    verify_onedrive_sync: bool = False,
) -> TargetsUploadResult:
    """Validates uploaded targets bytes and immediately replaces the active targets file on pass.

    Creates no historical targets backups; preserves existing active file if validation fails.
    Optionally mirrors the validated workbook to OneDrive DataFlow_PowerBI/Targets/.
    """
    ds = normalize_dataset(dataset)
    if paths is None or (sync_onedrive and settings is None):
        resolved_paths, resolved_settings = resolve_powerbi_paths()
        paths = paths or resolved_paths
        settings = settings or resolved_settings
    paths.ensure_directories()
    ds_paths = paths.for_dataset(ds)
    if ds_paths.targets_active.resolve().parent == ds_paths.latest_register.resolve().parent:
        raise ValueError("Targets active path cannot target Power BI Latest/ directory.")
    if ds_paths.targets_template.resolve().parent == ds_paths.latest_register.resolve().parent:
        raise ValueError("Targets template path cannot target Power BI Latest/ directory.")

    tmp_path = ds_paths.targets_active.with_name(
        f".{ds_paths.targets_active.stem}.{uuid.uuid4().hex[:8]}.tmp.xlsx"
    )
    try:
        tmp_path.write_bytes(file_bytes)
        validation = validate_targets_workbook(tmp_path, ds)
        try:
            os.replace(tmp_path, ds_paths.targets_active)
        except PermissionError as exc:
            raise PublicationFileLockError(
                ds_paths.targets_active,
                "Close Power BI Desktop or Excel if the active targets workbook is open and retry.",
            ) from exc
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    od_sync: OneDriveSyncRecord | None = None
    if sync_onedrive and settings is not None:
        od_sync = sync_targets_to_onedrive(
            ds,
            paths=paths,
            settings=settings,
            verify_sync=verify_onedrive_sync,
        )

    return TargetsUploadResult(
        dataset=ds,
        active_path=ds_paths.targets_active,
        validation=validation,
        replaced_at=datetime.now(UTC).isoformat(),
        onedrive_sync=od_sync,
    )


def load_active_targets_dataframe(
    dataset: str,
    paths: PowerBIPaths | None = None,
) -> pd.DataFrame:
    """Loads the active validated targets workbook into a clean DataFrame."""
    ds = normalize_dataset(dataset)
    if paths is None:
        paths, _ = resolve_powerbi_paths()
    ds_paths = paths.for_dataset(ds)
    if not ds_paths.targets_active.is_file():
        return pd.DataFrame(columns=list(TARGETS_REQUIRED_COLUMNS))

    wb = openpyxl.load_workbook(ds_paths.targets_active, read_only=True, data_only=True)
    try:
        if ds_paths.targets_sheet_name not in wb.sheetnames:
            return pd.DataFrame(columns=list(TARGETS_REQUIRED_COLUMNS))
        ws = wb[ds_paths.targets_sheet_name]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if len(rows) <= 1:
        return pd.DataFrame(columns=list(TARGETS_REQUIRED_COLUMNS))

    data = [
        list(r[: len(TARGETS_REQUIRED_COLUMNS)])
        for r in rows[1:]
        if any(cell is not None and str(cell).strip() != "" for cell in r)
    ]
    df = pd.DataFrame(data, columns=list(TARGETS_REQUIRED_COLUMNS))
    for num_col in TARGETS_NUMERIC_COLUMNS:
        df[num_col] = pd.to_numeric(df[num_col], errors="coerce").fillna(0).astype(int)
    return df


def _read_and_validate_targets_frame(
    xlsx_path: str | Path,
    dataset: str,
) -> tuple[TargetsValidationResult, pd.DataFrame]:
    """Reads, validates, and converts a targets workbook to a DataFrame in a single open."""
    ds = normalize_dataset(dataset)
    p = Path(xlsx_path)
    if not p.is_file() or p.stat().st_size == 0:
        raise TargetsValidationError(f"Targets workbook is missing or empty: {p.name}")

    expected_sheet = "kvp_tag" if ds == "KVP" else "AGYW TAG"
    issues: list[str] = []

    try:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    except Exception as exc:
        raise TargetsValidationError(f"Targets workbook is unreadable ({p.name}): {exc}") from exc

    try:
        if expected_sheet not in wb.sheetnames:
            raise TargetsValidationError(
                f"{ds} targets workbook missing required worksheet '{expected_sheet}'. "
                f"Found sheets: {', '.join(wb.sheetnames)}."
            )

        ws = wb[expected_sheet]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            raise TargetsValidationError(f"Worksheet '{expected_sheet}' is empty.")

        raw_headers = [
            str(c).strip() if c is not None else ""
            for c in rows[0][: len(TARGETS_REQUIRED_COLUMNS)]
        ]
        if (
            len(rows[0]) < len(TARGETS_REQUIRED_COLUMNS)
            or tuple(raw_headers) != TARGETS_REQUIRED_COLUMNS
        ):
            issues.append(
                f"Worksheet '{expected_sheet}' columns must match {list(TARGETS_REQUIRED_COLUMNS)} in exact order; "
                f"found {list(rows[0])}."
            )
            raise TargetsValidationError("; ".join(issues), issues=issues)

        data_rows = [
            list(r[: len(TARGETS_REQUIRED_COLUMNS)])
            for r in rows[1:]
            if any(cell is not None and str(cell).strip() != "" for cell in r)
        ]
        if not data_rows:
            issues.append(f"Worksheet '{expected_sheet}' contains 0 target data rows.")

        for row_idx, row in enumerate(data_rows, start=2):
            for col_idx, col_name in enumerate(TARGETS_REQUIRED_COLUMNS):
                val = row[col_idx] if col_idx < len(row) else None
                if col_name in TARGETS_TEXT_COLUMNS:
                    if val is None or not str(val).strip():
                        issues.append(f"Row {row_idx}: '{col_name}' is missing or blank.")
                elif col_name in TARGETS_NUMERIC_COLUMNS:
                    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                        issues.append(
                            f"Row {row_idx}: '{col_name}' must be a non-negative integer (got {val!r})."
                        )
                    else:
                        fval = float(val)
                        if not math.isfinite(fval) or fval < 0 or fval != int(fval):
                            issues.append(
                                f"Row {row_idx}: '{col_name}' must be a non-negative whole number (got {val!r})."
                            )
    finally:
        wb.close()

    if issues:
        raise TargetsValidationError("; ".join(issues[:10]), issues=issues)

    df = pd.DataFrame(data_rows, columns=list(TARGETS_REQUIRED_COLUMNS))
    for num_col in TARGETS_NUMERIC_COLUMNS:
        df[num_col] = pd.to_numeric(df[num_col], errors="coerce").fillna(0).astype(int)

    validation = TargetsValidationResult(
        dataset=ds,
        sheet_name=expected_sheet,
        row_count=len(data_rows),
        columns=TARGETS_REQUIRED_COLUMNS,
    )
    return validation, df


def get_targets_status(
    dataset: str,
    paths: PowerBIPaths | None = None,
) -> dict[str, Any]:
    """Returns active targets file status, totals, preview DataFrame, and template path."""
    ds = normalize_dataset(dataset)
    if paths is None:
        paths, _ = resolve_powerbi_paths()
    ds_paths = paths.for_dataset(ds)
    template_path = ensure_targets_template(ds, paths=paths)

    active_exists = ds_paths.targets_active.is_file()
    row_count: int | None = None
    valid = False
    error = ""
    totals: dict[str, int] = {}
    preview_df = pd.DataFrame(columns=list(TARGETS_REQUIRED_COLUMNS))
    if active_exists:
        try:
            res, preview_df = _read_and_validate_targets_frame(ds_paths.targets_active, ds)
            row_count = res.row_count
            valid = True
            totals = {
                col: int(preview_df[col].sum())
                for col in TARGETS_NUMERIC_COLUMNS
                if col in preview_df.columns
            }
        except TargetsValidationError as exc:
            error = str(exc)

    return {
        "dataset": ds,
        "active_exists": active_exists,
        "active_path": ds_paths.targets_active,
        "template_path": template_path,
        "sheet_name": ds_paths.targets_sheet_name,
        "row_count": row_count,
        "valid": valid,
        "error": error,
        "totals": totals,
        "preview_df": preview_df,
    }
