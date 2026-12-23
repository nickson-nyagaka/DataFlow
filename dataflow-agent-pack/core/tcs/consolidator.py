"""Multi-SR TCS Regional Consolidation engine.

Consolidates validated SR TCS workbooks into a single canonical dataset:
- Inserts and populates 'Region' from the user-selected Region (COR/LER/NRR/NER/WKR).
- Drops within-SR and cross-SR duplicate rows matching BOTH CCC Number AND Date of Birth (DD/MM/YYYY),
  recording every dropped duplicate and same-CCC/different-DOB conflict in DQA gaps.
- Maintains exact per-SR reconciliation counts with zero internal provenance columns added
  to the analytical output.
"""

from __future__ import annotations

import gc
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.tcs.models import (
    TCSBatchValidationReport,
    TCSConsolidationResult,
    TCSMonthBlock,
    TCSReconciliationRow,
)
from core.tcs.processor import (
    _norm_str,
    _resolve_latest_populated_month,
    extract_canonical_tcs_frame,
)


def consolidate_tcs_batch(
    files: list[tuple[str, Path]],
    validation_report: TCSBatchValidationReport,
) -> TCSConsolidationResult:
    """Consolidate all validated SR TCS workbooks into one regional dataset."""
    if not validation_report.all_passed:
        raise ValueError("Cannot consolidate TCS batch: one or more workbooks failed validation.")

    ctx = validation_report.context
    file_map = dict(files)

    ordered_results = sorted(
        validation_report.file_results,
        key=lambda fr: (
            fr.sr_names_detected[0] if fr.sr_names_detected else "",
            fr.file_name,
        ),
    )

    frames: list[pd.DataFrame] = []
    recon_rows: list[TCSReconciliationRow] = []
    dqa_gaps: list[dict[str, Any]] = []
    advisories: list[str] = []

    # Union of selected monthly blocks across all validated files (sorted chronologically)
    union_blocks_map: dict[tuple[int, int], TCSMonthBlock] = {}
    for fr in ordered_results:
        assert fr.period_plan is not None
        for b in fr.period_plan.selected_blocks:
            union_blocks_map.setdefault((b.year, b.month_num), b)
    union_blocks = [union_blocks_map[k] for k in sorted(union_blocks_map)]

    # Cross-SR seen map: ccc_number -> set of (dob, sr_name)
    global_seen: dict[str, dict[str, str]] = {}

    for fr in ordered_results:
        fpath = file_map[fr.file_name]
        assert fr.header_map is not None and fr.period_plan is not None
        advisories.extend(fr.advisories)
        sr_label = ", ".join(fr.sr_names_detected) if fr.sr_names_detected else fr.file_name

        if fr.extracted_df is not None:
            df = fr.extracted_df.copy()
            if ctx.region:
                df["region"] = str(ctx.region).strip().upper()
            raw_rows = fr.raw_rows
            blank_excl = fr.blank_ccc_rows_excluded
        else:
            df, raw_rows, blank_excl = extract_canonical_tcs_frame(
                fpath,
                fr.header_map,
                fr.period_plan,
                region_override=ctx.region,
            )
        valid_ccc_rows = len(df)
        latest_blk, _cnt, _m_adv = _resolve_latest_populated_month(df, fr.period_plan.selected_blocks)

        local_seen: dict[str, set[str]] = {}
        keep_mask: list[bool] = []
        within_dup = 0
        cross_dup = 0
        conflicts = 0

        for idx in range(len(df)):
            ccc = _norm_str(df.at[idx, "ccc_number"]).upper()
            dob = _norm_str(df.at[idx, "date_of_birth"])
            reg = _norm_str(df.at[idx, "region"])

            if ccc in local_seen:
                if dob in local_seen[ccc]:
                    within_dup += 1
                    keep_mask.append(False)
                    dqa_gaps.append(
                        {
                            "Region": reg,
                            "SR Name": sr_label,
                            "CCC Number": ccc,
                            "Message": f"Within-SR duplicate (matching CCC + DOB) dropped in '{sr_label}'.",
                        }
                    )
                else:
                    conflicts += 1
                    local_seen[ccc].add(dob)
                    keep_mask.append(True)
                    dqa_gaps.append(
                        {
                            "Region": reg,
                            "SR Name": sr_label,
                            "CCC Number": ccc,
                            "Message": f"Within-SR CCC conflict with different DOB in '{sr_label}'.",
                        }
                    )
            elif ccc in global_seen:
                if dob in global_seen[ccc]:
                    prev_sr = global_seen[ccc][dob]
                    cross_dup += 1
                    keep_mask.append(False)
                    dqa_gaps.append(
                        {
                            "Region": reg,
                            "SR Name": sr_label,
                            "CCC Number": ccc,
                            "Message": f"Cross-SR duplicate (matching CCC + DOB) already present in '{prev_sr}'; dropped from '{sr_label}'.",
                        }
                    )
                else:
                    conflicts += 1
                    global_seen[ccc][dob] = sr_label
                    local_seen[ccc] = {dob}
                    keep_mask.append(True)
                    dqa_gaps.append(
                        {
                            "Region": reg,
                            "SR Name": sr_label,
                            "CCC Number": ccc,
                            "Message": f"Cross-SR CCC conflict with different DOB between existing SR and '{sr_label}'.",
                        }
                    )
            else:
                local_seen[ccc] = {dob}
                global_seen[ccc] = {dob: sr_label}
                keep_mask.append(True)

        dedup_df = df.loc[keep_mask].reset_index(drop=True)
        frames.append(dedup_df)

        recon_rows.append(
            TCSReconciliationRow(
                file_name=fr.file_name,
                file_sha256=fr.file_sha256,
                sr_name=sr_label,
                raw_rows=raw_rows,
                blank_ccc_excluded=blank_excl,
                valid_ccc_rows=valid_ccc_rows,
                within_sr_dup_dropped=within_dup,
                cross_sr_dup_dropped=cross_dup,
                ccc_dob_conflicts=conflicts,
                final_rows=len(dedup_df),
                latest_populated_month=latest_blk.label if latest_blk else None,
            )
        )
        del df
        gc.collect()

    consolidated_df = (
        pd.concat(frames, ignore_index=True).fillna("")
        if frames
        else pd.DataFrame()
    )

    expected_total = sum(r.final_rows for r in recon_rows)
    if len(consolidated_df) != expected_total:
        raise RuntimeError(
            f"TCS reconciliation mismatch: sum(SR final rows)={expected_total} != {len(consolidated_df)}"
        )

    dqa_df = (
        pd.DataFrame(dqa_gaps)[["Region", "SR Name", "CCC Number", "Message"]]
        if dqa_gaps
        else pd.DataFrame(columns=["Region", "SR Name", "CCC Number", "Message"])
    )

    return TCSConsolidationResult(
        context=ctx,
        batch_id=f"TCS_REG_{uuid.uuid4().hex[:10].upper()}",
        timestamp_utc=datetime.now(UTC).isoformat(),
        consolidated_df=consolidated_df,
        selected_blocks=union_blocks,
        reconciliation_rows=recon_rows,
        dqa_gap_rows=dqa_df,
        advisories=advisories,
    )
