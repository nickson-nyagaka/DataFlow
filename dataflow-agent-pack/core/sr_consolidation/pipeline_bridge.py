"""Bridge handing a consolidated Regional Review workbook into the standard DataFlow pipeline."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

from core.runner import PipelineResult, run_full_pipeline
from core.sr_consolidation.exporter import (
    export_consolidated_sr_workbook,
    write_sr_consolidation_audit,
)
from core.sr_consolidation.models import SRConsolidationResult


def run_regional_review_pipeline(
    consolidation_result: SRConsolidationResult,
    *,
    output_dir: str | Path = "runtime/exports/regional_review",
    mask_identifiers: bool = False,
    stage_callback: Callable[..., Any] | None = None,
    overall_callback: Callable[..., Any] | None = None,
) -> PipelineResult:
    """Export the consolidated canonical workbook and run it through ``run_full_pipeline``.

    - Reuses 100% of existing DataFlow snake_case cleaning, DQA, analytics, dashboards, and exports.
    - Routes FFX and TRUCKERS to ``vp.yaml`` via ``context.population_config_code``.
    - Appends Regional Review DQA gaps (dropped duplicate UICs, cross-SR demographic conflicts,
      unparseable dates, Register <-> KPLHIV UIC mismatches) into ``result.dqa_results``.
    """
    workbook_path = export_consolidated_sr_workbook(
        consolidation_result,
        output_dir=output_dir,
        mask_identifiers=mask_identifiers,
    )
    write_sr_consolidation_audit(consolidation_result)

    ctx = consolidation_result.context
    pipeline_result = run_full_pipeline(
        file_source=workbook_path,
        file_name=ctx.export_filename,
        population=ctx.population_config_code,
        period_mode="SEM",
        mask_identifiers=mask_identifiers,
        force_rerun=True,
        stage_callback=stage_callback,
        overall_callback=overall_callback,
    )

    # Append Regional Review DQA gaps into pipeline_result.dqa_results so Data Quality displays them
    # (exclude SR_UNPARSEABLE_DATE from the DQA Exceptions workbook per owner preference).
    gap_df = consolidation_result.dqa_gap_rows
    if gap_df is not None and not gap_df.empty and "rule_id" in gap_df.columns:
        gap_df = gap_df[gap_df["rule_id"] != "SR_UNPARSEABLE_DATE"]
    if gap_df is not None and not gap_df.empty and pipeline_result.dqa_results is not None:
        dqa = pipeline_result.dqa_results
        existing_df = dqa.exceptions_df if dqa.exceptions_df is not None else pd.DataFrame()
        mapped_rows = []
        for _, row in gap_df.iterrows():
            mapped_rows.append(
                {
                    "rule_id": str(row.get("rule_id", "SR_DQA")),
                    "severity": str(row.get("severity", "Critical")),
                    "sheet": str(row.get("sheet", "Register")),
                    "row_index": -1,
                    "client_uic": str(row.get("client_uic", "")),
                    "sr_name": str(row.get("sr_name", "")),
                    "county": ctx.region,
                    "field": str(row.get("field", "")),
                    "value": str(row.get("source_file", "")),
                    "message": str(row.get("message", "")),
                }
            )
        extra_df = pd.DataFrame(mapped_rows)
        if not existing_df.empty:
            for col in existing_df.columns:
                if col not in extra_df.columns:
                    extra_df[col] = ""
            extra_df = extra_df[existing_df.columns]
            dqa.exceptions_df = pd.concat([existing_df, extra_df], ignore_index=True)
        else:
            dqa.exceptions_df = extra_df

        # Update severity totals on DQA results and PipelineResult
        sev_counts = dqa.exceptions_df["severity"].value_counts().to_dict() if "severity" in dqa.exceptions_df.columns else {}
        dqa.severity_counts = {str(k): int(v) for k, v in sev_counts.items()}
        dqa.total_exceptions = len(dqa.exceptions_df)
        dqa.has_critical = dqa.severity_counts.get("Critical", 0) > 0
        pipeline_result.total_dqa_exceptions = dqa.total_exceptions
        pipeline_result.critical_dqa_count = dqa.severity_counts.get("Critical", 0)
        pipeline_result.major_dqa_count = dqa.severity_counts.get("Major", 0)
        pipeline_result.minor_dqa_count = dqa.severity_counts.get("Minor", 0)

    # Attach Regional Review provenance to display_analytics & package_paths
    pipeline_result.package_paths["regional_consolidated_workbook"] = workbook_path
    if isinstance(pipeline_result.display_analytics, dict):
        pipeline_result.display_analytics["regional_review_context"] = {
            "batch_id": consolidation_result.batch_id,
            "reporting_period": ctx.reporting_period,
            "region": ctx.region,
            "typology": ctx.typology,
            "sr_count": len(consolidation_result.reconciliation_rows),
            "export_filename": ctx.export_filename,
        }

    return pipeline_result
