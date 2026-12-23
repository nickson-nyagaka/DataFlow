"""Multi-SR consolidation engine with duplicate-UIC exclusion, date DQA, and Register<->KPLHIV reconciliation."""

from __future__ import annotations

import gc
import hashlib
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.sr_consolidation.models import (
    SRBatchValidationReport,
    SRConsolidationResult,
    SRReconciliationRow,
)
from core.sr_consolidation.transformer import (
    CANONICAL_337_REGISTER_HEADERS,
    transform_sr_kplhiv,
    transform_sr_register,
)
from core.template_schema import KPLHIV_HEADERS, REGISTER_DEMOGRAPHIC_HEADERS
from reporting.template_exporter import format_date_ddmmyyyy_value, is_date_column

_DMY_VALID_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")

_NAME_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[6]  # 'KP’s/VP’s Name (Three names and Nickname) '
_PHONE_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[7]  # 'KP/VP Phone No/Block No. '
_UIC_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[8]  # 'KP/VP unique identifier code '
_SR_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[1]  # 'SR Name'
_COUNTY_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[2]  # 'County'
_DOB_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[10]  # 'Date of Birth (DD/MM/YYYY)'
_SEX_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[12]  # 'Sex (M/F) '
_HIV_BASE_REG_COL = REGISTER_DEMOGRAPHIC_HEADERS[15]  # 'HIV status at enrollment'

_UIC_KP_COL = KPLHIV_HEADERS[1]  # 'PROGRAM UIC'
_SR_KP_COL = KPLHIV_HEADERS[2]  # 'SR Name'
_COUNTY_KP_COL = KPLHIV_HEADERS[3]  # 'County'


def _norm_uic(val: Any) -> str:
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip().upper()
    if s in {"", "NAN", "NONE", "<NA>"}:
        return ""
    return s


def _norm_kp_name(val: Any) -> str:
    if val is None or pd.isna(val):
        return ""
    s = " ".join(str(val).strip().upper().split())
    return "" if s in {"", "NAN", "NONE", "<NA>"} else s


def _norm_kp_phone(val: Any) -> str:
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip().upper()
    if s in {"", "NAN", "NONE", "<NA>"}:
        return ""
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(" ", "")


def _mask_uic_for_audit(uic: str) -> str:
    """Deterministic anonymized UIC token for audit/DQA logs (zero raw PII)."""
    if not uic:
        return "(MISSING)"
    h = hashlib.sha256(f"DATAFLOW_SR_AUDIT_{uic}".encode()).hexdigest()[:8].upper()
    return f"UIC-{h}"


def _audit_unparseable_dates(
    df: pd.DataFrame,
    sr_name: str,
    file_name: str,
    sheet_label: str,
    uic_col: str,
) -> tuple[int, list[dict[str, Any]]]:
    """Identify date cells that cannot be normalized to DD/MM/YYYY and build DQA gap records."""
    if df.empty:
        return 0, []
    gaps: list[dict[str, Any]] = []
    total_bad = 0
    date_cols = [c for c in df.columns if is_date_column(str(c))]
    for col in date_cols:
        s = df[col]
        non_null = s.dropna()
        if non_null.empty:
            continue
        for idx, raw_v in non_null.items():
            raw_s = str(raw_v).strip()
            if not raw_s or raw_s.lower() in {"nan", "none", "nat", "n/a", "na", "<na>"}:
                continue
            formatted = format_date_ddmmyyyy_value(raw_v)
            if not formatted or not _DMY_VALID_RE.match(formatted):
                total_bad += 1
                if len(gaps) < 500:  # Cap per-SR verbose rows while preserving exact total
                    uic_val = _norm_uic(df.at[idx, uic_col]) if uic_col in df.columns else ""
                    gaps.append(
                        {
                            "rule_id": "SR_UNPARSEABLE_DATE",
                            "severity": "Major",
                            "sheet": sheet_label,
                            "sr_name": sr_name,
                            "source_file": file_name,
                            "client_uic": _mask_uic_for_audit(uic_val),
                            "field": str(col).strip(),
                            "message": f"Date value '{raw_s[:30]}' in '{str(col).strip()}' could not be normalized to DD/MM/YYYY.",
                        }
                    )
    return total_bad, gaps


def consolidate_sr_batch(
    files: list[tuple[str, Path]],
    validation_report: SRBatchValidationReport,
) -> SRConsolidationResult:
    """Consolidate all validated SR workbooks into canonical 337-col Register + 72-col KPLHIV.

    Enforces approved governance rules:
    - All-or-nothing gate: raises ValueError if validation_report.all_passed is False.
    - Drops within-SR and cross-SR duplicated UIC rows (does NOT consolidate duplicates)
      and records every dropped duplicate & demographic conflict in ``dqa_gap_rows``.
    - Scans date columns and reports unparseable dates in ``dqa_gap_rows``.
    - Reconciles Register UICs against KPLHIV PROGRAM UICs and flags absent UICs in ``dqa_gap_rows``.
    - Zero internal helper columns in canonical Register (337 cols) or KPLHIV (72 cols).
    """
    if not validation_report.all_passed:
        raise ValueError("Cannot consolidate batch: one or more SR workbooks failed validation.")

    ctx = validation_report.context
    file_map = dict(files)

    # Sort deterministically by primary SR name then filename
    ordered_results = sorted(
        validation_report.file_results,
        key=lambda fr: (
            fr.sr_names_detected[0] if fr.sr_names_detected else "",
            fr.file_name,
        ),
    )

    reg_frames: list[pd.DataFrame] = []
    kp_frames: list[pd.DataFrame] = []
    recon_rows: list[SRReconciliationRow] = []
    dqa_gaps: list[dict[str, Any]] = []
    advisories: list[str] = []

    # Track seen UICs across SRs: norm_uic -> list of (sr_name, norm_name, norm_phone, sex, dob)
    seen_reg_uics: dict[str, list[tuple[str, str, str, str, str]]] = {}
    seen_kp_uics: dict[str, str] = {}

    for fr in ordered_results:
        fpath = file_map[fr.file_name]
        assert fr.header_map is not None and fr.period_plan is not None
        advisories.extend(fr.advisories)
        sr_label = ", ".join(fr.sr_names_detected) if fr.sr_names_detected else fr.file_name

        reg_df, raw_reg_rows, excl_reg_rows = transform_sr_register(
            fpath, fr.header_map, fr.period_plan, ctx
        )
        kp_df, _raw_kp_rows, _excl_kp_rows = transform_sr_kplhiv(
            fpath, fr.header_map, ctx, kplhiv_plan=fr.kplhiv_plan
        )

        valid_reg_count = len(reg_df)
        valid_kp_count = len(kp_df)

        # 1. Audit unparseable dates on Register & KPLHIV
        bad_reg_dates, reg_date_gaps = _audit_unparseable_dates(
            reg_df, sr_label, fr.file_name, "Register", _UIC_REG_COL
        )
        bad_kp_dates, kp_date_gaps = _audit_unparseable_dates(
            kp_df, sr_label, fr.file_name, "KPLHIV", _UIC_KP_COL
        )
        dqa_gaps.extend(reg_date_gaps)
        dqa_gaps.extend(kp_date_gaps)

        # 2. Drop true duplicates ONLY when UIC + Name + Phone all match;
        #    if only UIC matches (different Name or Phone), retain the row and flag in DQA Exceptions.
        within_dup = 0
        cross_dup = 0
        demo_conflicts = 0
        local_seen: dict[str, set[tuple[str, str]]] = {}
        keep_mask: list[bool] = []

        for idx in range(len(reg_df)):
            uic = _norm_uic(reg_df.at[idx, _UIC_REG_COL])
            name_v = _norm_kp_name(reg_df.at[idx, _NAME_REG_COL]) if _NAME_REG_COL in reg_df.columns else ""
            phone_v = _norm_kp_phone(reg_df.at[idx, _PHONE_REG_COL]) if _PHONE_REG_COL in reg_df.columns else ""
            sex_v = str(reg_df.at[idx, _SEX_REG_COL] or "").strip().upper()
            dob_v = format_date_ddmmyyyy_value(reg_df.at[idx, _DOB_REG_COL]) or ""
            if not uic:
                # Preserve genuine record with missing UIC (existing DQA handles MISSING_UIC)
                keep_mask.append(True)
                continue

            np_key = (name_v, phone_v)
            if uic in local_seen:
                if np_key in local_seen[uic]:
                    # True duplicate (UIC + Name + Phone match) -> drop
                    within_dup += 1
                    keep_mask.append(False)
                    dqa_gaps.append(
                        {
                            "rule_id": "SR_DUPLICATE_UIC_WITHIN_SR",
                            "severity": "Critical",
                            "sheet": "Register",
                            "sr_name": sr_label,
                            "source_file": fr.file_name,
                            "client_uic": _mask_uic_for_audit(uic),
                            "field": "KP/VP unique identifier code",
                            "message": (
                                f"True duplicate (matching UIC, Name & Phone) dropped within SR "
                                f"'{sr_label}' ({fr.file_name})."
                            ),
                        }
                    )
                else:
                    # Only UIC matches (Name or Phone differs) -> DO NOT drop; flag in DQA Exceptions
                    local_seen[uic].add(np_key)
                    seen_reg_uics.setdefault(uic, []).append((sr_label, name_v, phone_v, sex_v, dob_v))
                    keep_mask.append(True)
                    dqa_gaps.append(
                        {
                            "rule_id": "SR_DUPLICATE_UIC_ONLY_RETAINED",
                            "severity": "Critical",
                            "sheet": "Register",
                            "sr_name": sr_label,
                            "source_file": fr.file_name,
                            "client_uic": _mask_uic_for_audit(uic),
                            "field": "KP/VP unique identifier code",
                            "message": (
                                f"Duplicate UIC with different Name/Phone retained within SR "
                                f"'{sr_label}' ({fr.file_name}); verify client identity."
                            ),
                        }
                    )
            elif uic in seen_reg_uics:
                prior_entries = seen_reg_uics[uic]
                exact_match = next(
                    (e for e in prior_entries if (e[1], e[2]) == np_key),
                    None,
                )
                if exact_match is not None:
                    # True duplicate across SRs (UIC + Name + Phone match) -> drop
                    prev_sr, _pn, _pp, prev_sex, prev_dob = exact_match
                    cross_dup += 1
                    keep_mask.append(False)
                    conflict_parts = []
                    if prev_sex and sex_v and prev_sex != sex_v:
                        conflict_parts.append(f"Sex ({prev_sex} vs {sex_v})")
                    if prev_dob and dob_v and prev_dob != dob_v:
                        conflict_parts.append(f"DOB ({prev_dob} vs {dob_v})")
                    if conflict_parts:
                        demo_conflicts += 1
                        dqa_gaps.append(
                            {
                                "rule_id": "SR_DEMOGRAPHIC_CONFLICT_CROSS_SR",
                                "severity": "Critical",
                                "sheet": "Register",
                                "sr_name": sr_label,
                                "source_file": fr.file_name,
                                "client_uic": _mask_uic_for_audit(uic),
                                "field": "KP/VP unique identifier code",
                                "message": (
                                    f"Cross-SR true duplicate (matching UIC, Name & Phone) with demographic conflict "
                                    f"({', '.join(conflict_parts)}) between '{prev_sr}' and '{sr_label}'; "
                                    "duplicate row excluded from consolidation."
                                ),
                            }
                        )
                    else:
                        dqa_gaps.append(
                            {
                                "rule_id": "SR_DUPLICATE_UIC_CROSS_SR",
                                "severity": "Critical",
                                "sheet": "Register",
                                "sr_name": sr_label,
                                "source_file": fr.file_name,
                                "client_uic": _mask_uic_for_audit(uic),
                                "field": "KP/VP unique identifier code",
                                "message": (
                                    f"Cross-SR true duplicate (matching UIC, Name & Phone) found in "
                                    f"'{prev_sr}' and '{sr_label}'; duplicate row excluded from consolidation."
                                ),
                            }
                        )
                else:
                    # Only UIC matches across SRs (Name or Phone differs) -> DO NOT drop; flag in DQA Exceptions
                    prev_sr = prior_entries[0][0]
                    local_seen.setdefault(uic, set()).add(np_key)
                    seen_reg_uics[uic].append((sr_label, name_v, phone_v, sex_v, dob_v))
                    keep_mask.append(True)
                    dqa_gaps.append(
                        {
                            "rule_id": "SR_DUPLICATE_UIC_ONLY_RETAINED",
                            "severity": "Critical",
                            "sheet": "Register",
                            "sr_name": sr_label,
                            "source_file": fr.file_name,
                            "client_uic": _mask_uic_for_audit(uic),
                            "field": "KP/VP unique identifier code",
                            "message": (
                                f"Cross-SR duplicate UIC with different Name/Phone between '{prev_sr}' and "
                                f"'{sr_label}' retained in Register; verify client identity."
                            ),
                        }
                    )
            else:
                local_seen[uic] = {np_key}
                seen_reg_uics[uic] = [(sr_label, name_v, phone_v, sex_v, dob_v)]
                keep_mask.append(True)

        reg_dedup = reg_df.loc[keep_mask].reset_index(drop=True)

        # 3. Drop duplicate PROGRAM UICs on KPLHIV (within-SR & cross-SR)
        kp_keep_mask: list[bool] = []
        kp_local_seen: set[str] = set()
        for idx in range(len(kp_df)):
            k_uic = _norm_uic(kp_df.at[idx, _UIC_KP_COL])
            if not k_uic:
                kp_keep_mask.append(True)
                continue
            if k_uic in kp_local_seen or k_uic in seen_kp_uics:
                kp_keep_mask.append(False)
                prev_kp_sr = sr_label if k_uic in kp_local_seen else seen_kp_uics[k_uic]
                dqa_gaps.append(
                    {
                        "rule_id": "SR_DUPLICATE_KPLHIV_UIC",
                        "severity": "Critical",
                        "sheet": "KPLHIV",
                        "sr_name": sr_label,
                        "source_file": fr.file_name,
                        "client_uic": _mask_uic_for_audit(k_uic),
                        "field": "PROGRAM UIC",
                        "message": f"Duplicate KPLHIV PROGRAM UIC excluded (already present in '{prev_kp_sr}').",
                    }
                )
            else:
                kp_local_seen.add(k_uic)
                seen_kp_uics[k_uic] = sr_label
                kp_keep_mask.append(True)

        kp_dedup = kp_df.loc[kp_keep_mask].reset_index(drop=True)

        # 4. Per-SR Register <-> KPLHIV UIC reconciliation check
        sr_reg_uics = set(local_seen.keys())
        sr_kp_uics = kp_local_seen
        missing_in_reg = sorted(sr_kp_uics - sr_reg_uics)
        for orphan_uic in missing_in_reg:
            dqa_gaps.append(
                {
                    "rule_id": "SR_KPLHIV_UIC_ABSENT_IN_REGISTER",
                    "severity": "Critical",
                    "sheet": "KPLHIV",
                    "sr_name": sr_label,
                    "source_file": fr.file_name,
                    "client_uic": _mask_uic_for_audit(orphan_uic),
                    "field": "PROGRAM UIC",
                    "message": (
                        f"KPLHIV PROGRAM UIC is absent from the Register sheet in '{fr.file_name}'. "
                        "Every KPLHIV client must exist in Register."
                    ),
                }
            )

        # Check Known Positive clients in Register absent from KPLHIV
        missing_in_kp_count = 0
        if not reg_dedup.empty and _HIV_BASE_REG_COL in reg_dedup.columns:
            hiv_base = reg_dedup[_HIV_BASE_REG_COL].fillna("").astype(str).str.strip().str.lower()
            kp_pos_rows = reg_dedup.loc[hiv_base.str.contains("known pos|positive", regex=True)]
            for pos_uic in kp_pos_rows[_UIC_REG_COL].map(_norm_uic).unique():
                if pos_uic and pos_uic not in sr_kp_uics:
                    missing_in_kp_count += 1
                    dqa_gaps.append(
                        {
                            "rule_id": "SR_REGISTER_POS_UIC_ABSENT_IN_KPLHIV",
                            "severity": "Major",
                            "sheet": "Register",
                            "sr_name": sr_label,
                            "source_file": fr.file_name,
                            "client_uic": _mask_uic_for_audit(pos_uic),
                            "field": "KP/VP unique identifier code",
                            "message": (
                                f"Register client with positive HIV status at enrollment is absent "
                                f"from the KPLHIV sheet in '{fr.file_name}'."
                            ),
                        }
                    )

        reg_frames.append(reg_dedup)
        kp_frames.append(kp_dedup)

        recon_rows.append(
            SRReconciliationRow(
                file_name=fr.file_name,
                file_sha256=fr.file_sha256,
                sr_name=sr_label,
                raw_register_rows=raw_reg_rows,
                valid_register_rows=valid_reg_count,
                excluded_register_rows=excl_reg_rows,
                within_sr_duplicate_uics_dropped=within_dup,
                cross_sr_duplicate_uics_dropped=cross_dup,
                demographic_conflicts=demo_conflicts,
                final_register_rows=len(reg_dedup),
                valid_kplhiv_rows=valid_kp_count,
                final_kplhiv_rows=len(kp_dedup),
                register_kplhiv_uic_gaps=len(missing_in_reg) + missing_in_kp_count,
                unparseable_date_cells=bad_reg_dates + bad_kp_dates,
            )
        )

        del reg_df, kp_df
        gc.collect()

    consolidated_reg = (
        pd.concat(reg_frames, ignore_index=True)
        if reg_frames
        else pd.DataFrame(columns=list(CANONICAL_337_REGISTER_HEADERS))
    )
    consolidated_kp = (
        pd.concat(kp_frames, ignore_index=True)
        if kp_frames
        else pd.DataFrame(columns=list(KPLHIV_HEADERS))
    )

    # Reconciliation invariant: sum(final_register_rows) == len(consolidated_reg)
    expected_total = sum(r.final_register_rows for r in recon_rows)
    if len(consolidated_reg) != expected_total:
        raise RuntimeError(
            f"Consolidation reconciliation mismatch: sum(SR rows)={expected_total} != {len(consolidated_reg)}"
        )

    dqa_gap_df = (
        pd.DataFrame(dqa_gaps)
        if dqa_gaps
        else pd.DataFrame(
            columns=["rule_id", "severity", "sheet", "sr_name", "source_file", "client_uic", "field", "message"]
        )
    )

    return SRConsolidationResult(
        context=ctx,
        batch_id=f"REGREV_{uuid.uuid4().hex[:10].upper()}",
        timestamp_utc=datetime.now(UTC).isoformat(),
        consolidated_register=consolidated_reg,
        consolidated_kplhiv=consolidated_kp,
        reconciliation_rows=recon_rows,
        dqa_gap_rows=dqa_gap_df,
        advisories=advisories,
    )
