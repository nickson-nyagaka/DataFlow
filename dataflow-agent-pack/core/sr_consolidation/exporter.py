"""Template-preserving Excel exporter and audit writer for Regional Review consolidation."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from core.sr_consolidation.models import SRConsolidationResult
from reporting.template_exporter import export_kp_cleaned_workbook


def export_consolidated_sr_workbook(
    result: SRConsolidationResult,
    output_dir: str | Path = "runtime/exports/regional_review",
    *,
    mask_identifiers: bool = False,
) -> Path:
    """Export the consolidated regional workbook in official KP_TEMPLATE.xlsx format.

    Filename follows the approved period-stamped convention:
    ``<Region> <Typology> <Period>.xlsx`` (e.g. ``NRR FSW Jul-Dec 2026.xlsx``).
    Uses Candara 10pt data rows, auto-fitted header widths/heights, and DD/MM/YYYY dates.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / result.context.export_filename

    ok = export_kp_cleaned_workbook(
        out_path,
        result.consolidated_register,
        result.consolidated_kplhiv,
        mask_identifiers=mask_identifiers,
        deduplicate_uic=True,
    )
    if not ok:
        raise RuntimeError(
            "Official KP_TEMPLATE.xlsx could not be populated for the consolidated workbook."
        )
    result.exported_workbook_path = out_path
    return out_path


def write_sr_consolidation_audit(
    result: SRConsolidationResult,
    audit_dir: str | Path = "runtime/audit",
) -> Path:
    """Write a privacy-safe JSON audit trail for a Regional Review consolidation batch."""
    out_dir = Path(audit_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"sr_consolidation_{result.batch_id}.json"
    payload = {
        "batch_id": result.batch_id,
        "timestamp_utc": result.timestamp_utc,
        "context": {
            "reporting_period": result.context.reporting_period,
            "region": result.context.region,
            "typology": result.context.typology,
            "population_config_code": result.context.population_config_code,
            "export_filename": result.context.export_filename,
        },
        "totals": {
            "sr_workbooks": len(result.reconciliation_rows),
            "final_register_rows": len(result.consolidated_register),
            "final_kplhiv_rows": len(result.consolidated_kplhiv),
            "dqa_gap_count": len(result.dqa_gap_rows),
        },
        "reconciliation": [asdict(r) for r in result.reconciliation_rows],
        "advisories": list(result.advisories),
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    result.audit_json_path = out_path
    return out_path
