"""TCS (Treatment Care and Support) analytical & consolidation package."""

from core.tcs.consolidator import consolidate_tcs_batch
from core.tcs.exporter import (
    build_tcs_cleaned_excel_bytes,
    build_tcs_dqa_excel_bytes,
    build_tcs_summary_excel_bytes,
    export_tcs_summary_workbook,
    write_tcs_audit_json,
)
from core.tcs.inspector import inspect_tcs_workbook, parse_month_header_value
from core.tcs.models import (
    TCS_REGION_OPTIONS,
    TCS_REPORTING_PERIOD_OPTIONS,
    TCSAnalysisResult,
    TCSBatchValidationReport,
    TCSConsolidationResult,
    TCSContext,
    TCSFileValidationResult,
    TCSHeaderMap,
    TCSPeriodPlan,
    TCSWorkflowMode,
)
from core.tcs.period_resolver import detect_available_periods, resolve_tcs_period_plan
from core.tcs.processor import (
    deduplicate_tcs_ccc_dob,
    extract_canonical_tcs_frame,
    run_tcs_analysis,
)
from core.tcs.validator import validate_tcs_batch, validate_tcs_workbook

__all__ = [
    "TCS_REGION_OPTIONS",
    "TCS_REPORTING_PERIOD_OPTIONS",
    "TCSAnalysisResult",
    "TCSBatchValidationReport",
    "TCSConsolidationResult",
    "TCSContext",
    "TCSFileValidationResult",
    "TCSHeaderMap",
    "TCSPeriodPlan",
    "TCSWorkflowMode",
    "build_tcs_cleaned_excel_bytes",
    "build_tcs_dqa_excel_bytes",
    "build_tcs_summary_excel_bytes",
    "consolidate_tcs_batch",
    "deduplicate_tcs_ccc_dob",
    "detect_available_periods",
    "export_tcs_summary_workbook",
    "extract_canonical_tcs_frame",
    "inspect_tcs_workbook",
    "parse_month_header_value",
    "resolve_tcs_period_plan",
    "run_tcs_analysis",
    "validate_tcs_batch",
    "validate_tcs_workbook",
    "write_tcs_audit_json",
]
