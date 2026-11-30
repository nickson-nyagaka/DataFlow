"""AGYW Power BI publication service (semester-based processing preserved)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from AYP.reporting.flat_summary_exporter import export_ayp_flat_summary_workbook
from core.config_models import PowerBISettings
from core.deduplication import deduplicate_register_by_uic
from core.powerbi.config import PowerBIPaths, resolve_powerbi_paths
from core.powerbi.metadata import PublicationJournal, PublicationManifest
from core.powerbi.onedrive import sync_publication_to_onedrive
from core.powerbi.publisher import PublicationResult, publish_staged_files
from core.powerbi.validator import (
    validate_agyw_cross_file,
    validate_agyw_register_csv,
    validate_agyw_summary_excel,
)


@dataclass(frozen=True)
class AGYWReadinessReport:
    """Readiness evaluation for publishing an AYP/AGYW pipeline result to Power BI."""

    ready: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_agyw_publish_readiness(result: Any) -> AGYWReadinessReport:
    """Checks whether an AYPPipelineResult is ready for Power BI publication."""
    reasons: list[str] = []
    warnings: list[str] = []

    if result is None:
        return AGYWReadinessReport(ready=False, reasons=["No active AYP/AGYW pipeline result."])

    period = str(getattr(result, "period_mode", "")).strip().upper()
    reg_df = getattr(result, "cleaned_int_tracker", None)
    sum_df = getattr(result, "flat_summary_df", None)
    session_id = str(getattr(result, "int_tracker_hash", "") or "")

    if period != "SEM":
        reasons.append(f"AGYW Power BI publication requires SEM reporting period (got '{period}').")
    if reg_df is None or reg_df.empty:
        reasons.append("Cleaned AGYW Integrated Tracker register is empty.")
    if sum_df is None or sum_df.empty:
        reasons.append("AGYW flat summary table is empty.")
    if not session_id:
        reasons.append("Missing source Integrated Tracker session hash.")

    if bool(getattr(result, "critical_dqa_count", 0)):
        warnings.append(
            f"{result.critical_dqa_count} Critical DQA exception(s) exist in this AGYW cohort."
        )

    return AGYWReadinessReport(ready=(len(reasons) == 0), reasons=reasons, warnings=warnings)


def get_agyw_publication_status(
    paths: PowerBIPaths | None = None,
    settings_path: str | Path = "config/settings.yaml",
) -> dict[str, Any]:
    """Returns the current Latest AGYW publication status and last journal event."""
    if paths is None:
        paths, _ = resolve_powerbi_paths(settings_path=settings_path)
    ds_paths = paths.for_dataset("AGYW")
    journal = PublicationJournal("AGYW", ds_paths.journal_file)
    last_entry = journal.latest_entry()

    manifest: PublicationManifest | None = None
    if ds_paths.latest_manifest.is_file():
        try:
            manifest = PublicationManifest.from_file(ds_paths.latest_manifest)
        except Exception:
            manifest = None

    return {
        "has_latest": manifest is not None
        and ds_paths.latest_register.is_file()
        and ds_paths.latest_summary.is_file(),
        "manifest": manifest,
        "last_journal_entry": last_entry,
        "is_locked": ds_paths.lock_file.exists(),
        "latest_dir": ds_paths.latest_register.parent,
    }


def publish_agyw_pipeline_result(
    result: Any,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    reporting_year: int | None = None,
    application_version: str = "DATAFLOW v1.0.5",
) -> PublicationResult:
    """Validates and publishes AGYW Register + Summary_AGYW to Power BI."""
    readiness = check_agyw_publish_readiness(result)
    if not readiness.ready:
        raise ValueError("; ".join(readiness.reasons))

    if paths is None or settings is None:
        resolved_paths, resolved_settings = resolve_powerbi_paths(settings_path=settings_path)
        paths = paths or resolved_paths
        settings = settings or resolved_settings

    reg_df = deduplicate_register_by_uic(result.cleaned_int_tracker)
    sum_df = result.flat_summary_df
    session_id = str(result.int_tracker_hash)
    validate_agyw_cross_file(
        register_df=reg_df,
        summary_df=sum_df,
        session_id=session_id,
        period_mode=result.period_mode,
    )

    year = reporting_year if reporting_year is not None else datetime.now(UTC).year
    existing_flat = (getattr(result, "package_paths", None) or {}).get("flat_summary")

    def _stage_agyw(_staging_dir: Path, staged_reg: Path, staged_sum: Path) -> None:
        reg_df.to_csv(staged_reg, index=False, encoding="utf-8")
        if existing_flat and Path(existing_flat).is_file():
            shutil.copy2(existing_flat, staged_sum)
        else:
            export_ayp_flat_summary_workbook(sum_df, staged_sum)

    def _validate_agyw(staged_reg: Path, staged_sum: Path) -> None:
        validate_agyw_register_csv(staged_reg, expected_row_count=len(reg_df))
        validate_agyw_summary_excel(staged_sum, expected_data_rows=len(sum_df))

    indicator_count = max(0, int(len(sum_df.columns)) - 3)

    pub_res = publish_staged_files(
        dataset="AGYW",
        paths=paths,
        settings=settings,
        population="AGYW",
        reporting_period="SEM",
        reporting_year=year,
        source_processing_session_id=session_id,
        register_row_count=int(len(reg_df)),
        summary_dimensions={"rows": int(len(sum_df)), "columns": int(len(sum_df.columns))},
        indicator_count=indicator_count,
        stage_fn=_stage_agyw,
        validate_fn=_validate_agyw,
        application_version=application_version,
        mask_identifiers=False,
    )
    sync_publication_to_onedrive("AGYW", paths=paths, settings=settings)
    return pub_res
