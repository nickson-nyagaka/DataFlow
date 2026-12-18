"""All-or-nothing SR workbook validation gate for Regional Review consolidation.

Enforces every approved validation rule before allowing consolidation:
1. Supported typology guard (AGYW & TCS visibly disabled for future release).
2. Readable supported Excel format (.xlsx, .xlsm, .xlsb, .xls).
3. Mandatory Register AND KPLHIV worksheets present.
4. Valid 12-month / 6-month selected-period structure (exact 53-col blocks, 18 fixed cols).
5. Valid 72-column KPLHIV structure.
6. Zero broken Excel formulas (#REF!, #N/A, #VALUE!, #NAME?) — hard-reject with Paste-Values guidance.
7. Non-empty valid client records on Register.
8. Strict typology consistency on Key/Vulnerable population Type (hard-reject blanks, mismatches, mixed).
9. Region consistency if source file already contains a Region column.
10. Batch-level duplicate file detection (identical SHA-256).
11. Batch-level one-dataset-per-SR-per-typology hard block.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from core.ingestion import load_sheet_frame, normalize_token
from core.record_validation import filter_client_records
from core.sr_consolidation.inspector import inspect_sr_workbook_headers
from core.sr_consolidation.models import (
    EXCEL_FORMULA_ERRORS,
    EXPECTED_KPLHIV_COLS,
    REGION_ALIASES,
    SRBatchValidationReport,
    SRConsolidationContext,
    SRFileValidationResult,
    ValidationIssue,
)
from core.sr_consolidation.period_resolver import (
    resolve_kplhiv_columns,
    resolve_period_selection,
)
from core.sr_consolidation.transformer import normalize_typology_label

SUPPORTED_SR_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xlsb", ".xls"})


def _sha256_file(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _find_formula_errors(df: pd.DataFrame, col_indices: list[int], sheet_label: str) -> list[str]:
    """Scan critical columns for broken Excel formula error tokens (#REF!, #N/A, #VALUE!, etc.)."""
    found: list[str] = []
    for c_idx in col_indices:
        if c_idx < 0 or c_idx >= df.shape[1]:
            continue
        col_name = str(df.columns[c_idx])
        s = df.iloc[:, c_idx].dropna().astype(str).str.strip().str.upper()
        bad = s[s.isin(EXCEL_FORMULA_ERRORS)]
        if not bad.empty:
            uniq_errs = sorted(bad.unique().tolist())
            found.append(f"{sheet_label} col '{col_name}': {len(bad):,} cell(s) with {', '.join(uniq_errs)}")
    return found


def _scan_raw_formula_errors(
    file_path: Path,
    sheet_name: str,
    col_indices: list[int],
    sheet_label: str,
) -> list[str]:
    """Scan critical columns for Excel error cells (t='e' like #REF!, #N/A, #VALUE!).

    Note: pandas.read_excel (both calamine and openpyxl engines) silently coerces
    Excel error cells (t='e') to empty/NaN. Scanning the worksheet XML directly
    for .xlsx/.xlsm preserves 100% of broken-formula error cells with minimal RAM.
    """
    ext = file_path.suffix.lower()
    target_1based = {c + 1 for c in col_indices if c >= 0}
    if not target_1based:
        return []

    if ext in {".xlsx", ".xlsm"}:
        import xml.etree.ElementTree as ET
        import zipfile

        from core.sr_consolidation.inspector import (
            _CELL_REF_RE,
            _NS_MAIN,
            _NS_REL,
            _col_letters_to_idx,
        )

        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
                rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_xml}
                target = ""
                sheets_node = wb_xml.find(f"{{{_NS_MAIN}}}sheets")
                if sheets_node is not None:
                    for sh in sheets_node:
                        if sh.attrib.get("name") == sheet_name:
                            rid = sh.attrib.get(f"{{{_NS_REL}}}id", "")
                            t = rel_map.get(rid, "").lstrip("/")
                            target = t if t.startswith("xl/") else f"xl/{t}"
                            break
                if not target or target not in zf.namelist():
                    return []

                col_errs: dict[int, set[str]] = {}
                col_counts: dict[int, int] = {}
                with zf.open(target) as fh:
                    for _ev, elem in ET.iterparse(fh, events=("end",)):
                        if elem.tag == f"{{{_NS_MAIN}}}row":
                            r_num = int(elem.attrib.get("r", "0") or 0)
                            if r_num >= 4:
                                for c_el in elem.findall(f"{{{_NS_MAIN}}}c"):
                                    ref = c_el.attrib.get("r", "")
                                    m = _CELL_REF_RE.match(ref)
                                    if not m:
                                        continue
                                    c_idx = _col_letters_to_idx(m.group(1))
                                    if c_idx not in target_1based:
                                        continue
                                    c_type = c_el.attrib.get("t", "")
                                    v_el = c_el.find(f"{{{_NS_MAIN}}}v")
                                    raw_v = (v_el.text or "").strip().upper() if v_el is not None else ""
                                    if c_type == "e" or raw_v in EXCEL_FORMULA_ERRORS:
                                        tok = raw_v or "#ERROR"
                                        col_errs.setdefault(c_idx, set()).add(tok)
                                        col_counts[c_idx] = col_counts.get(c_idx, 0) + 1
                            elem.clear()

                return [
                    f"{sheet_label} col #{c_i}: {col_counts[c_i]:,} cell(s) with {', '.join(sorted(errs))}"
                    for c_i, errs in sorted(col_errs.items())
                ]
        except Exception:
            return []

    # Fallback for .xlsb/.xls
    try:
        df = pd.read_excel(
            file_path,
            sheet_name=sheet_name,
            skiprows=2,
            engine="calamine",
            dtype=str,
            keep_default_na=False,
        )
    except Exception:
        return []
    return _find_formula_errors(df, col_indices, sheet_label)
def _region_matches(raw_val: str, target_region: str) -> bool:
    norm = " ".join(str(raw_val).strip().upper().split())
    if not norm or norm in {"NAN", "NONE", "<NA>"}:
        return True
    allowed = REGION_ALIASES.get(target_region.upper(), {target_region.upper()})
    return norm in allowed


def validate_sr_workbook(
    file_path: str | Path,
    ctx: SRConsolidationContext,
    *,
    display_name: str | None = None,
) -> SRFileValidationResult:
    """Independently validate a single SR workbook against ``ctx``."""
    p = Path(file_path)
    fname = display_name or p.name
    issues: list[ValidationIssue] = []
    advisories: list[str] = []

    if not p.is_file():
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="File Readability",
                expected="Readable Excel workbook",
                actual="File not found on disk",
                corrective_action="Re-upload the SR workbook.",
            )
        )
        return SRFileValidationResult(
            file_name=fname, file_sha256="", file_size_bytes=0, passed=False, issues=issues
        )

    fsize = p.stat().st_size
    fhash = _sha256_file(p)

    # Check 0: Supported typology
    if not ctx.is_supported:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Typology Support",
                expected="Supported KP typology (FSW, MSM, TG, PWID, FFX, TRUCKERS)",
                actual=ctx.typology,
                corrective_action=f"{ctx.typology} consolidation is deferred for a future release.",
            )
        )
        return SRFileValidationResult(
            file_name=fname, file_sha256=fhash, file_size_bytes=fsize, passed=False, issues=issues
        )

    # Check 1: Extension
    if p.suffix.lower() not in SUPPORTED_SR_EXTENSIONS:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="File Format",
                expected="Excel workbook (.xlsx, .xlsb, .xlsm, .xls)",
                actual=p.suffix or "(no extension)",
                corrective_action="Save the SR submission as .xlsx or .xlsb and re-upload.",
            )
        )
        return SRFileValidationResult(
            file_name=fname, file_sha256=fhash, file_size_bytes=fsize, passed=False, issues=issues
        )

    # Check 2: Inspect headers & worksheets
    try:
        hmap = inspect_sr_workbook_headers(p)
        hmap.file_name = fname
    except Exception as exc:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Workbook Readability",
                expected="Valid, uncorrupted Excel workbook",
                actual=f"Failed to read workbook: {exc}",
                corrective_action="Open the workbook in Excel, verify it is not password-protected or corrupted, re-save, and upload again.",
            )
        )
        return SRFileValidationResult(
            file_name=fname, file_sha256=fhash, file_size_bytes=fsize, passed=False, issues=issues
        )

    if not hmap.register_sheet:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Required Worksheet (Register)",
                expected="Worksheet named 'Register'",
                actual=f"Available sheets: {hmap.sheet_names}",
                corrective_action="Ensure the workbook contains the 'Register' worksheet using the approved KP SR template.",
            )
        )
    if not hmap.kplhiv_sheet:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Required Worksheet (KPLHIV)",
                expected="Mandatory worksheet named 'KPLHIV'",
                actual=f"Available sheets: {hmap.sheet_names}",
                corrective_action="KPLHIV is mandatory in every SR submission. Restore the 'KPLHIV' worksheet (0 data rows allowed if no PLHIV clients) and re-upload.",
            )
        )

    if issues:
        return SRFileValidationResult(
            file_name=fname,
            file_sha256=fhash,
            file_size_bytes=fsize,
            passed=False,
            source_register_cols=hmap.register_max_col,
            source_kplhiv_cols=hmap.kplhiv_max_col,
            issues=issues,
            header_map=hmap,
        )

    # Check 3: KPLHIV 72-column structure (drops unnamed/non-template alien columns)
    kplhiv_plan = resolve_kplhiv_columns(hmap)
    advisories.extend(kplhiv_plan.advisories)
    for err in kplhiv_plan.errors:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="KPLHIV Column Structure",
                expected=f"{EXPECTED_KPLHIV_COLS} canonical columns on KPLHIV Row 3",
                actual=err,
                corrective_action="Verify the KPLHIV sheet contains all required template columns without deleting or reordering them.",
            )
        )

    # Check 4: Period & month-block resolution on Register (drops unnamed/non-template alien columns)
    period_plan = resolve_period_selection(hmap, ctx.reporting_period)
    advisories.extend(period_plan.advisories)
    for err in period_plan.errors:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Register Structure & Reporting Period",
                expected=f"18 fixed fields + 6 valid 53-col monthly blocks for {ctx.reporting_period}",
                actual=err,
                corrective_action="Ensure Row 1/Row 2 month headers and Row 3 encounter columns match the official KP SR template.",
            )
        )

    if issues:
        return SRFileValidationResult(
            file_name=fname,
            file_sha256=fhash,
            file_size_bytes=fsize,
            passed=False,
            source_register_cols=hmap.register_max_col,
            source_kplhiv_cols=hmap.kplhiv_max_col,
            period_plan=period_plan,
            kplhiv_plan=kplhiv_plan,
            issues=issues,
            advisories=advisories,
            header_map=hmap,
        )

    # Check 5: Load Register & KPLHIV data rows for record, typology, region, and formula checks
    try:
        reg_raw, reg_rows_in, reg_dropped_empty = load_sheet_frame(p, hmap.register_sheet, skiprows=2)
        kp_raw, _kp_rows_in, _kp_dropped_empty = load_sheet_frame(p, hmap.kplhiv_sheet, skiprows=2)
    except Exception as exc:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Worksheet Data Loading",
                expected="Readable Register and KPLHIV data rows",
                actual=str(exc),
                corrective_action="Re-save the workbook in Excel and re-upload.",
            )
        )
        return SRFileValidationResult(
            file_name=fname,
            file_sha256=fhash,
            file_size_bytes=fsize,
            passed=False,
            source_register_cols=hmap.register_max_col,
            source_kplhiv_cols=hmap.kplhiv_max_col,
            period_plan=period_plan,
            kplhiv_plan=kplhiv_plan,
            issues=issues,
            advisories=advisories,
            header_map=hmap,
        )

    # Filter genuine client records
    reg_valid, reg_stats = filter_client_records(reg_raw, kind="register")
    kp_valid, _kp_stats = filter_client_records(kp_raw, kind="kplhiv")
    excluded_reg = int(
        reg_dropped_empty + reg_stats.blank_rows_excluded + reg_stats.non_record_rows_excluded
    )

    if reg_valid.empty:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Non-Empty Register",
                expected="At least 1 valid client record in Register",
                actual=f"0 valid records (raw rows={reg_rows_in}, excluded={excluded_reg})",
                corrective_action="Populate valid client encounter records starting on Row 4 of Register.",
            )
        )

    # Check 6: Broken Excel formula scan on Register (fixed cols) and KPLHIV (cols 0..10)
    # Uses keep_default_na=False so Excel '#N/A' and '#REF!' error values are never hidden as NaN.
    reg_formula_errs = _scan_raw_formula_errors(
        p, hmap.register_sheet, period_plan.fixed_col_indices_0based, "Register"
    )
    kp_formula_errs = _scan_raw_formula_errors(
        p, hmap.kplhiv_sheet, kplhiv_plan.col_indices_0based[:10], "KPLHIV"
    )
    all_formula_errs = reg_formula_errs + kp_formula_errs
    if all_formula_errs:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="Broken Excel Formulas",
                expected="Actual readable values (no #REF!, #N/A, #VALUE!, #NAME?)",
                actual="; ".join(all_formula_errs[:5]),
                corrective_action=(
                    "Open the workbook in Excel, select the affected sheet data, copy it, "
                    "and use Paste Special → Values to remove broken external links/formulas, "
                    "then save and re-upload."
                ),
            )
        )

    # Check 7: SR Name extraction (fixed slot 0 = 'SR Name')
    sr_col_idx = period_plan.fixed_col_indices_0based[0]
    sr_names: list[str] = []
    if not reg_valid.empty and sr_col_idx < reg_valid.shape[1]:
        sr_s = reg_valid.iloc[:, sr_col_idx].dropna().astype(str).str.strip()
        sr_s = sr_s[(sr_s != "") & (~sr_s.str.upper().isin({"NAN", "NONE", "<NA>"}))]
        sr_names = sorted(sr_s.str.upper().unique().tolist())

    if not sr_names and not reg_valid.empty:
        issues.append(
            ValidationIssue(
                file_name=fname,
                check_name="SR Name Identity",
                expected="Populated 'SR Name' column identifying the submitting SR",
                actual="All SR Name values are blank",
                corrective_action="Populate the 'SR Name' column (Column B) for all client records.",
            )
        )

    # Check 8: Typology consistency (fixed slot 8 = 'Key/Vulnerable population Type ')
    # Note: fixed_col_indices_0based starts at SR Name (0), County (1), Sub-County (2),
    # Ward (3), Hotspot (4), Name (5), Phone (6), UIC (7), Typology (8)
    typ_col_idx = period_plan.fixed_col_indices_0based[8]
    detected_typs: list[str] = []
    if not reg_valid.empty and typ_col_idx < reg_valid.shape[1]:
        raw_typ_s = reg_valid.iloc[:, typ_col_idx]
        norm_typs = raw_typ_s.map(normalize_typology_label)
        blank_count = int((norm_typs == "").sum())
        if blank_count > 0:
            issues.append(
                ValidationIssue(
                    file_name=fname,
                    check_name="Typology Completeness",
                    expected=f"Every client row populated with '{ctx.typology}' (0 blank rows)",
                    actual=f"{blank_count:,} client row(s) have a blank 'Key/Vulnerable population Type'",
                    corrective_action=(
                        f"Fill in 'Key/Vulnerable population Type' as '{ctx.typology}' for all "
                        f"{blank_count:,} blank row(s) in Excel and re-upload."
                    ),
                )
            )

        non_blank = norm_typs[norm_typs != ""]
        detected_typs = sorted(non_blank.unique().tolist())
        expected_typ = ctx.typology.upper()
        unexpected = [t for t in detected_typs if t != expected_typ]
        if unexpected:
            counts_summary = ", ".join(
                f"{t} ({int((non_blank == t).sum()):,} rows)" for t in detected_typs
            )
            issues.append(
                ValidationIssue(
                    file_name=fname,
                    check_name="Typology Consistency",
                    expected=f"Only '{expected_typ}' records",
                    actual=f"Detected unexpected typology value(s): {counts_summary}",
                    corrective_action=(
                        f"Remove this file from the '{expected_typ}' batch or upload the correct "
                        f"'{expected_typ}' SR workbook (mixed/wrong typologies are never consolidated)."
                    ),
                )
            )

    # Check 9: Source Region consistency (if workbook already has a Region column)
    if (
        period_plan.source_has_region_col
        and period_plan.source_region_col_0based is not None
        and not reg_valid.empty
    ):
        r_idx = period_plan.source_region_col_0based
        if r_idx < reg_valid.shape[1]:
            reg_vals = reg_valid.iloc[:, r_idx].dropna().astype(str).str.strip()
            reg_vals = reg_vals[(reg_vals != "") & (~reg_vals.str.upper().isin({"NAN", "NONE"}))]
            bad_regions = sorted({v for v in reg_vals.unique() if not _region_matches(v, ctx.region)})
            if bad_regions:
                issues.append(
                    ValidationIssue(
                        file_name=fname,
                        check_name="Region Consistency",
                        expected=f"Region matching '{ctx.region}'",
                        actual=f"Conflicting Region value(s) in file: {', '.join(bad_regions[:5])}",
                        corrective_action=(
                            f"Verify this SR belongs to '{ctx.region}' and correct the Region column "
                            "or remove the file from this regional batch."
                        ),
                    )
                )

    return SRFileValidationResult(
        file_name=fname,
        file_sha256=fhash,
        file_size_bytes=fsize,
        passed=len(issues) == 0,
        sr_names_detected=sr_names,
        source_register_cols=hmap.register_max_col,
        source_kplhiv_cols=hmap.kplhiv_max_col,
        raw_register_rows=int(reg_rows_in),
        valid_register_rows=len(reg_valid),
        excluded_register_rows=excluded_reg,
        valid_kplhiv_rows=len(kp_valid),
        typologies_detected=detected_typs,
        period_plan=period_plan,
        kplhiv_plan=kplhiv_plan,
        issues=issues,
        advisories=advisories,
        header_map=hmap,
    )


def validate_sr_batch(
    files: list[tuple[str, Path]],
    ctx: SRConsolidationContext,
) -> SRBatchValidationReport:
    """Validate all uploaded SR workbooks under an all-or-nothing batch gate.

    ``files`` is a list of ``(display_file_name, local_path)``.
    """
    file_results: list[SRFileValidationResult] = []
    batch_issues: list[ValidationIssue] = []

    if not files:
        batch_issues.append(
            ValidationIssue(
                file_name="(Batch)",
                check_name="Uploaded Workbooks",
                expected="At least 1 SR workbook uploaded",
                actual="0 files uploaded",
                corrective_action="Upload one or more SR workbooks to begin validation.",
            )
        )
        return SRBatchValidationReport(
            context=ctx, all_passed=False, file_results=[], batch_issues=batch_issues
        )

    for display_name, fpath in files:
        file_results.append(validate_sr_workbook(fpath, ctx, display_name=display_name))

    # Batch Check 10: Duplicate identical files (same SHA-256)
    hash_to_files: dict[str, list[str]] = {}
    for fr in file_results:
        if fr.file_sha256:
            hash_to_files.setdefault(fr.file_sha256, []).append(fr.file_name)
    for _h, dup_names in hash_to_files.items():
        if len(dup_names) > 1:
            batch_issues.append(
                ValidationIssue(
                    file_name=", ".join(dup_names),
                    check_name="Duplicate File Upload",
                    expected="Each uploaded SR workbook must be unique",
                    actual=f"Identical file uploaded {len(dup_names)} times: {', '.join(dup_names)}",
                    corrective_action="Remove the duplicate file upload before consolidating.",
                )
            )

    # Batch Check 11: One dataset per SR per typology (hard-block duplicate SR submissions)
    sr_to_files: dict[str, list[str]] = {}
    for fr in file_results:
        for sr in fr.sr_names_detected:
            norm_sr = normalize_token(sr)
            if norm_sr:
                sr_to_files.setdefault(sr, []).append(fr.file_name)
    for sr_name, sr_files in sr_to_files.items():
        if len(sr_files) > 1:
            batch_issues.append(
                ValidationIssue(
                    file_name=", ".join(sr_files),
                    check_name="Duplicate SR Submission",
                    expected=f"Exactly 1 dataset per SR for typology '{ctx.typology}'",
                    actual=f"SR '{sr_name}' appears in {len(sr_files)} uploaded files: {', '.join(sr_files)}",
                    corrective_action=(
                        f"An SR is supposed to submit only one dataset per typology. Remove the duplicate "
                        f"or outdated file for '{sr_name}' (or merge them into one SR workbook) and re-validate."
                    ),
                )
            )

    all_passed = all(fr.passed for fr in file_results) and len(batch_issues) == 0
    return SRBatchValidationReport(
        context=ctx,
        all_passed=all_passed,
        file_results=file_results,
        batch_issues=batch_issues,
    )
