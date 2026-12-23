"""Single-file and all-or-nothing multi-SR validation gate for the TCS module."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from core.ingestion import normalize_token
from core.tcs.inspector import inspect_tcs_workbook
from core.tcs.models import (
    TCS_REGION_ALIASES,
    TCSBatchValidationReport,
    TCSContext,
    TCSFileValidationResult,
    TCSValidationIssue,
)
from core.tcs.period_resolver import resolve_tcs_period_plan
from core.tcs.processor import (
    _resolve_latest_populated_month,
    deduplicate_tcs_ccc_dob,
    extract_canonical_tcs_frame,
)

SUPPORTED_TCS_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xlsb", ".xls"})


def _sha256_file(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _region_matches(raw_val: str, target_region: str) -> bool:
    norm = " ".join(str(raw_val).strip().upper().split())
    if not norm or norm in {"NAN", "NONE", "<NA>"}:
        return True
    allowed = TCS_REGION_ALIASES.get(target_region.upper(), {target_region.upper()})
    return norm in allowed


def validate_tcs_workbook(
    file_path: str | Path,
    ctx: TCSContext,
    *,
    display_name: str | None = None,
    precomputed_header_map: Any = None,
) -> TCSFileValidationResult:
    """Independently validate a single TCS workbook against ``ctx``."""
    p = Path(file_path)
    fname = display_name or p.name
    issues: list[TCSValidationIssue] = []
    advisories: list[str] = []

    if not p.is_file():
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="File Readability",
                expected="Readable Excel workbook",
                actual="File not found on disk",
                corrective_action="Re-upload the TCS workbook.",
            )
        )
        return TCSFileValidationResult(
            file_name=fname, file_sha256="", file_size_bytes=0, passed=False, issues=issues
        )

    fsize = p.stat().st_size
    fhash = _sha256_file(p)

    if p.suffix.lower() not in SUPPORTED_TCS_EXTENSIONS:
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="File Format",
                expected="Excel workbook (.xlsb, .xlsx, .xlsm, .xls)",
                actual=p.suffix or "(no extension)",
                corrective_action="Save the TCS tracker as .xlsb or .xlsx and re-upload.",
            )
        )
        return TCSFileValidationResult(
            file_name=fname, file_sha256=fhash, file_size_bytes=fsize, passed=False, issues=issues
        )

    try:
        if precomputed_header_map is not None:
            hmap = precomputed_header_map
        else:
            hmap = inspect_tcs_workbook(p)
        hmap.file_name = fname
    except Exception as exc:
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="Workbook Readability",
                expected="Valid, uncorrupted TCS Excel workbook",
                actual=f"Failed to read workbook: {exc}",
                corrective_action="Open the workbook in Excel, ensure it is not password-protected or corrupted, re-save, and upload again.",
            )
        )
        return TCSFileValidationResult(
            file_name=fname, file_sha256=fhash, file_size_bytes=fsize, passed=False, issues=issues
        )

    if not hmap.register_sheet:
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="Required Worksheet (Register)",
                expected="Worksheet named 'Register'",
                actual=f"Available sheets: {hmap.sheet_names}",
                corrective_action="Ensure the TCS workbook contains the 'Register' sheet.",
            )
        )
        return TCSFileValidationResult(
            file_name=fname,
            file_sha256=fhash,
            file_size_bytes=fsize,
            passed=False,
            issues=issues,
            header_map=hmap,
        )

    plan = resolve_tcs_period_plan(hmap, ctx.reporting_period, ctx.reporting_year)
    advisories.extend(plan.advisories)
    for err in plan.errors:
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="TCS Structure & Reporting Period",
                expected=f"Valid TCS fixed columns + '{ctx.period_label}' monthly Retention Tracker blocks",
                actual=err,
                corrective_action="Verify Row 5 month date headers and Row 6 column headers match the TCS tracker template.",
            )
        )

    if issues:
        return TCSFileValidationResult(
            file_name=fname,
            file_sha256=fhash,
            file_size_bytes=fsize,
            passed=False,
            source_cols=hmap.max_col,
            header_map=hmap,
            period_plan=plan,
            issues=issues,
            advisories=advisories,
        )

    # Load canonical frame to verify client rows, SR Name, Region consistency, duplicates, and latest month
    try:
        df, raw_rows, blank_excl = extract_canonical_tcs_frame(
            p, hmap, plan, region_override=None
        )
    except Exception as exc:
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="Worksheet Data Loading",
                expected="Readable TCS Register rows",
                actual=str(exc),
                corrective_action="Re-save the workbook in Excel and re-upload.",
            )
        )
        return TCSFileValidationResult(
            file_name=fname,
            file_sha256=fhash,
            file_size_bytes=fsize,
            passed=False,
            source_cols=hmap.max_col,
            header_map=hmap,
            period_plan=plan,
            issues=issues,
            advisories=advisories,
        )

    if df.empty:
        issues.append(
            TCSValidationIssue(
                file_name=fname,
                check_name="Non-Empty Client Register",
                expected="At least 1 client row with a populated CCC Number",
                actual=f"0 valid CCC rows (raw rows={raw_rows}, blank CCC excluded={blank_excl})",
                corrective_action="Populate valid client records with CCC numbers on the Register sheet.",
            )
        )

    sr_names = sorted({v for v in df["sr_name"].tolist() if v})
    regions_detected = sorted({v for v in df["region"].tolist() if v})

    # If Regional Review specifies a Region and source workbook ALREADY contains a populated Region col, check consistency
    if ctx.region and plan.source_has_region_col and regions_detected:
        bad_regs = [r for r in regions_detected if not _region_matches(r, ctx.region)]
        if bad_regs:
            issues.append(
                TCSValidationIssue(
                    file_name=fname,
                    check_name="Region Consistency",
                    expected=f"Region matching '{ctx.region}'",
                    actual=f"Conflicting Region value(s): {', '.join(bad_regs[:5])}",
                    corrective_action=f"Verify this SR belongs to '{ctx.region}' or remove the file from this regional batch.",
                )
            )

    _dedup_df, dup_count, conf_count, _dqa = deduplicate_tcs_ccc_dob(df, source_file=fname)
    latest_blk, _cnt, _m_adv = _resolve_latest_populated_month(df, plan.selected_blocks)

    return TCSFileValidationResult(
        file_name=fname,
        file_sha256=fhash,
        file_size_bytes=fsize,
        passed=len(issues) == 0,
        sr_names_detected=sr_names,
        regions_detected=regions_detected,
        source_cols=hmap.max_col,
        raw_rows=raw_rows,
        valid_ccc_rows=len(df),
        blank_ccc_rows_excluded=blank_excl,
        duplicate_ccc_dob_rows=dup_count,
        ccc_dob_conflict_rows=conf_count,
        latest_populated_month=latest_blk.label if latest_blk else None,
        header_map=hmap,
        period_plan=plan,
        extracted_df=df if len(issues) == 0 else None,
        issues=issues,
        advisories=advisories,
    )


def validate_tcs_batch(
    files: list[tuple[str, Path]],
    ctx: TCSContext,
    *,
    precomputed_header_maps: dict[str, Any] | None = None,
) -> TCSBatchValidationReport:
    """Validate one or more TCS workbooks under an all-or-nothing batch gate."""
    file_results: list[TCSFileValidationResult] = []
    batch_issues: list[TCSValidationIssue] = []

    if not files:
        batch_issues.append(
            TCSValidationIssue(
                file_name="(Batch)",
                check_name="Uploaded Workbooks",
                expected="At least 1 TCS workbook uploaded",
                actual="0 files uploaded",
                corrective_action="Upload one or more TCS workbooks to begin validation.",
            )
        )
        return TCSBatchValidationReport(
            context=ctx, all_passed=False, file_results=[], batch_issues=batch_issues
        )

    hm_lookup = precomputed_header_maps or {}
    for display_name, fpath in files:
        file_results.append(
            validate_tcs_workbook(
                fpath,
                ctx,
                display_name=display_name,
                precomputed_header_map=hm_lookup.get(display_name),
            )
        )

    # Duplicate identical file check (same SHA-256)
    hash_map: dict[str, list[str]] = {}
    for fr in file_results:
        if fr.file_sha256:
            hash_map.setdefault(fr.file_sha256, []).append(fr.file_name)
    for _h, dup_names in hash_map.items():
        if len(dup_names) > 1:
            batch_issues.append(
                TCSValidationIssue(
                    file_name=", ".join(dup_names),
                    check_name="Duplicate File Upload",
                    expected="Each uploaded SR workbook must be unique",
                    actual=f"Identical file uploaded {len(dup_names)} times: {', '.join(dup_names)}",
                    corrective_action="Remove the duplicate file upload before consolidating.",
                )
            )

    # Duplicate SR submission check (only when >1 file uploaded)
    if len(file_results) > 1:
        sr_to_files: dict[str, list[str]] = {}
        for fr in file_results:
            for sr in fr.sr_names_detected:
                if normalize_token(sr):
                    sr_to_files.setdefault(sr, []).append(fr.file_name)
        for sr_name, sr_files in sr_to_files.items():
            if len(sr_files) > 1:
                batch_issues.append(
                    TCSValidationIssue(
                        file_name=", ".join(sr_files),
                        check_name="Duplicate SR Submission",
                        expected="1 TCS workbook per SR in a regional batch",
                        actual=f"SR '{sr_name}' appears in {len(sr_files)} files: {', '.join(sr_files)}",
                        corrective_action=f"Remove the duplicate or outdated TCS file for '{sr_name}' and re-validate.",
                    )
                )

    all_passed = all(fr.passed for fr in file_results) and len(batch_issues) == 0
    return TCSBatchValidationReport(
        context=ctx,
        all_passed=all_passed,
        file_results=file_results,
        batch_issues=batch_issues,
    )
