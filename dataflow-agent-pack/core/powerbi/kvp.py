"""KVP Power BI publication service (CONSOLIDATED + SEM only)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl

from core.config_models import PowerBISettings
from core.deduplication import deduplicate_register_by_uic
from core.powerbi.config import PowerBIPaths, resolve_powerbi_paths
from core.powerbi.metadata import PublicationJournal, PublicationManifest
from core.powerbi.onedrive import sync_publication_to_onedrive
from core.powerbi.publisher import PublicationResult, publish_staged_files
from core.powerbi.validator import (
    validate_kvp_cross_file,
    validate_kvp_register_csv,
    validate_kvp_summary_excel,
)
from reporting.excel_exporter import export_summary_sheet
from reporting.template_manager import get_template_manager


@dataclass(frozen=True)
class KVPReadinessReport:
    """Readiness evaluation for publishing a KVP pipeline result to Power BI."""

    ready: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_kvp_publish_readiness(result: Any) -> KVPReadinessReport:
    """Checks whether a KP PipelineResult is eligible for Power BI publication."""
    reasons: list[str] = []
    warnings: list[str] = []

    if result is None:
        return KVPReadinessReport(ready=False, reasons=["No active KP pipeline result."])

    pop = str(getattr(result, "population", "")).strip().upper()
    period = str(getattr(result, "period_mode", "")).strip().upper()
    reg_df = getattr(result, "cleaned_register", None)
    sum_df = getattr(result, "summary_df", None)
    session_id = str(getattr(result, "input_file_hash", "") or "")

    if pop != "CONSOLIDATED":
        reasons.append(
            f"Only Consolidated KVP (FSW+MSM+PWID+TG+VP) is eligible for Power BI; active dataset is '{pop}'."
        )
    if period != "SEM":
        reasons.append(
            f"Power BI requires the full 6-month SEM dataset (active period is '{period}'). Switch period to SEM."
        )
    if reg_df is None or reg_df.empty:
        reasons.append("Cleaned consolidated register is empty.")
    if sum_df is None or sum_df.empty:
        reasons.append("Consolidated summary table is empty.")
    if not session_id:
        reasons.append("Missing source processing session identifier.")

    if bool(getattr(result, "critical_dqa_count", 0)):
        warnings.append(
            f"{result.critical_dqa_count} Critical DQA exception(s) exist in this cohort."
        )

    if (
        reg_df is not None
        and not reg_df.empty
        and sum_df is not None
        and not sum_df.empty
        and "TotalCohort" in sum_df.columns
    ):
        cohort_sum = int(sum_df["TotalCohort"].sum())
        if cohort_sum < len(reg_df):
            diff = len(reg_df) - cohort_sum
            warnings.append(
                f"{diff:,} duplicate or blank UIC record(s) in Consolidated Register "
                f"({len(reg_df):,} register rows vs {cohort_sum:,} unique-UIC TotalCohort). "
                "Existing DataFlow rules retain all register rows; review DQA Exceptions if source deduplication is needed."
            )

    return KVPReadinessReport(ready=(len(reasons) == 0), reasons=reasons, warnings=warnings)


def get_kvp_publication_status(
    paths: PowerBIPaths | None = None,
    settings_path: str | Path = "config/settings.yaml",
) -> dict[str, Any]:
    """Returns the current Latest KVP publication status and last journal event."""
    if paths is None:
        paths, _ = resolve_powerbi_paths(settings_path=settings_path)
    ds_paths = paths.for_dataset("KVP")
    journal = PublicationJournal("KVP", ds_paths.journal_file)
    last_entry = journal.latest_entry()

    manifest: PublicationManifest | None = None
    if ds_paths.latest_manifest.is_file():
        try:
            manifest = PublicationManifest.from_file(ds_paths.latest_manifest)
        except Exception:
            manifest = None

    return {
        "has_latest": manifest is not None and ds_paths.latest_register.is_file() and ds_paths.latest_summary.is_file(),
        "manifest": manifest,
        "last_journal_entry": last_entry,
        "is_locked": ds_paths.lock_file.exists(),
        "latest_dir": ds_paths.latest_register.parent,
    }


def _export_kvp_summary_workbook(summary_df: Any, dst_path: Path) -> None:
    """Renders CONSOLIDATED_Summary into dst_path using the official template layout."""
    manager = get_template_manager()
    layout = manager.get_layout_for("CONSOLIDATED", "SEM")
    sheet_name = manager.get_sheet_name_for("CONSOLIDATED", "SEM")
    wb = openpyxl.Workbook()
    if wb.active is not None:
        wb.remove(wb.active)
    export_summary_sheet(wb, sheet_name, summary_df, layout, config=manager)
    wb.save(dst_path)
    wb.close()


def publish_kvp_pipeline_result(
    result: Any,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    reporting_year: int | None = None,
    application_version: str = "DATAFLOW v1.0.5",
) -> PublicationResult:
    """Validates and publishes Consolidated KVP SEM Register + Summary to Power BI."""
    readiness = check_kvp_publish_readiness(result)
    if not readiness.ready:
        raise ValueError("; ".join(readiness.reasons))

    if paths is None or settings is None:
        resolved_paths, resolved_settings = resolve_powerbi_paths(settings_path=settings_path)
        paths = paths or resolved_paths
        settings = settings or resolved_settings

    reg_df = deduplicate_register_by_uic(result.cleaned_register)
    sum_df = result.summary_df
    session_id = str(result.input_file_hash)
    validate_kvp_cross_file(
        register_df=reg_df,
        summary_df=sum_df,
        session_id=session_id,
        population=result.population,
        period_mode=result.period_mode,
    )

    year = reporting_year if reporting_year is not None else datetime.now(UTC).year
    existing_summary = (getattr(result, "package_paths", None) or {}).get("summary_workbook")
    mask_ident = bool(getattr(result, "display_analytics", {}).get("mask_identifiers", False))

    def _stage_kvp(_staging_dir: Path, staged_reg: Path, staged_sum: Path) -> None:
        reg_df.to_csv(staged_reg, index=False, encoding="utf-8")
        if existing_summary and Path(existing_summary).is_file():
            shutil.copy2(existing_summary, staged_sum)
        else:
            _export_kvp_summary_workbook(sum_df, staged_sum)

    def _validate_kvp(staged_reg: Path, staged_sum: Path) -> None:
        validate_kvp_register_csv(staged_reg, expected_row_count=len(reg_df))
        validate_kvp_summary_excel(staged_sum, expected_data_rows=len(sum_df))

    indicator_count = max(0, int(len(sum_df.columns)) - 4)

    pub_res = publish_staged_files(
        dataset="KVP",
        paths=paths,
        settings=settings,
        population="Consolidated KVP",
        reporting_period="SEM",
        reporting_year=year,
        source_processing_session_id=session_id,
        register_row_count=int(len(reg_df)),
        summary_dimensions={"rows": int(len(sum_df)), "columns": int(len(sum_df.columns))},
        indicator_count=indicator_count,
        stage_fn=_stage_kvp,
        validate_fn=_validate_kvp,
        application_version=application_version,
        mask_identifiers=mask_ident,
    )
    sync_publication_to_onedrive("KVP", paths=paths, settings=settings)
    return pub_res
