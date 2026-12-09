"""KVP Power BI publication service (CONSOLIDATED + SEM only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.config_models import PowerBISettings
from core.consolidation import CONSOLIDATION_TYPOLOGIES
from core.deduplication import deduplicate_register_by_uic
from core.powerbi.config import PowerBIPaths, resolve_powerbi_paths
from core.powerbi.metadata import PublicationJournal, PublicationManifest
from core.powerbi.onedrive import sync_publication_to_onedrive
from core.powerbi.publisher import PublicationResult, publish_staged_files
from core.powerbi.summary_exporter import (
    build_kvp_powerbi_summary_df,
    export_kvp_powerbi_summary_workbook,
)
from core.powerbi.validator import (
    validate_kvp_cross_file,
    validate_kvp_register_csv,
    validate_kvp_summary_excel,
)
from core.version import get_app_version_label


@dataclass(frozen=True)
class KVPReadinessReport:
    """Readiness evaluation for publishing a KVP pipeline result to Power BI."""

    ready: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    included_typologies: list[str] = field(default_factory=list)


def _extract_included_typologies(result: Any) -> list[str]:
    audit = getattr(result, "consolidation_audit", None)
    audit_typs = getattr(audit, "included_typologies", None) if audit is not None else None
    if audit_typs:
        allowed = {str(t).strip().upper() for t in audit_typs}
        return [t for t in CONSOLIDATION_TYPOLOGIES if t in allowed]

    disp_typs = (getattr(result, "display_analytics", None) or {}).get("included_typologies")
    if disp_typs:
        allowed = {str(t).strip().upper() for t in disp_typs}
        return [t for t in CONSOLIDATION_TYPOLOGIES if t in allowed]

    reg_df = getattr(result, "cleaned_register", None)
    if reg_df is not None and not reg_df.empty and "_source_typology" in reg_df.columns:
        present = {
            str(v).strip().upper()
            for v in reg_df["_source_typology"].dropna().unique()
            if str(v).strip()
        }
        return [t for t in CONSOLIDATION_TYPOLOGIES if t in present]
    return []


def check_kvp_publish_readiness(result: Any) -> KVPReadinessReport:
    """Checks whether a KP PipelineResult is eligible for Power BI publication."""
    reasons: list[str] = []
    warnings: list[str] = []
    notices: list[str] = []

    if result is None:
        return KVPReadinessReport(ready=False, reasons=["No active KP pipeline result."])

    pop = str(getattr(result, "population", "")).strip().upper()
    period = str(getattr(result, "period_mode", "")).strip().upper()
    reg_df = getattr(result, "cleaned_register", None)
    sum_df = getattr(result, "summary_df", None)
    session_id = str(getattr(result, "input_file_hash", "") or "")
    included_typologies = _extract_included_typologies(result) if pop == "CONSOLIDATED" else []

    if pop != "CONSOLIDATED":
        reasons.append(
            f"Only Consolidated KP (2 to 5 KP typologies) is eligible for Power BI; active dataset is '{pop}'."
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

    if len(reasons) == 0 and included_typologies:
        if len(included_typologies) < len(CONSOLIDATION_TYPOLOGIES):
            omitted = [t for t in CONSOLIDATION_TYPOLOGIES if t not in included_typologies]
            notices.append(
                f"Regional Subset Consolidated Publication ({len(included_typologies)}/5 typologies): "
                f"{', '.join(included_typologies)}. Not included: {', '.join(omitted)}."
            )
        else:
            notices.append(
                f"Included KP typologies ({len(included_typologies)}/5): {', '.join(included_typologies)}."
            )

    return KVPReadinessReport(
        ready=(len(reasons) == 0),
        reasons=reasons,
        warnings=warnings,
        notices=notices,
        included_typologies=included_typologies,
    )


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


def publish_kvp_pipeline_result(
    result: Any,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    reporting_year: int | None = None,
    application_version: str | None = None,
    allow_replace_existing: bool = True,
    publication_source: str = "authorized_kvp_publication",
    replacement_reason: str | None = None,
    is_default_template: bool = False,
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
    powerbi_sum_df = build_kvp_powerbi_summary_df(result)
    session_id = str(result.input_file_hash)
    validate_kvp_cross_file(
        register_df=reg_df,
        summary_df=powerbi_sum_df,
        session_id=session_id,
        population=result.population,
        period_mode=result.period_mode,
    )

    year = reporting_year if reporting_year is not None else datetime.now(UTC).year
    mask_ident = bool(getattr(result, "display_analytics", {}).get("mask_identifiers", False))

    def _stage_kvp(_staging_dir: Path, staged_reg: Path, staged_sum: Path) -> None:
        reg_df.to_csv(staged_reg, index=False, encoding="utf-8")
        export_kvp_powerbi_summary_workbook(powerbi_sum_df, staged_sum)

    def _validate_kvp(staged_reg: Path, staged_sum: Path) -> None:
        validate_kvp_register_csv(staged_reg, expected_row_count=len(reg_df))
        validate_kvp_summary_excel(staged_sum, expected_data_rows=len(powerbi_sum_df))

    indicator_count = max(0, int(len(powerbi_sum_df.columns)) - 4)

    pub_res = publish_staged_files(
        dataset="KVP",
        paths=paths,
        settings=settings,
        population="Consolidated KVP",
        reporting_period="SEM",
        reporting_year=year,
        source_processing_session_id=session_id,
        register_row_count=int(len(reg_df)),
        summary_dimensions={
            "rows": int(len(powerbi_sum_df)),
            "columns": int(len(powerbi_sum_df.columns)),
        },
        indicator_count=indicator_count,
        stage_fn=_stage_kvp,
        validate_fn=_validate_kvp,
        application_version=application_version or get_app_version_label(),
        mask_identifiers=mask_ident,
        allow_replace_existing=allow_replace_existing,
        publication_source=publication_source,
        replacement_reason=replacement_reason,
        is_default_template=is_default_template,
    )
    sync_publication_to_onedrive("KVP", paths=paths, settings=settings)
    return pub_res
