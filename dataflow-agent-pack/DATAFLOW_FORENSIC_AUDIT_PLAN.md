# DataFlow Forensic Audit — Worksheet Detection & Blank-Row Inclusion

Read-only forensic audit findings and corrective plan for the two confirmed defects: hidden worksheets being counted as detected worksheets, and Excel formula/used-range artifact rows being retained as client records.

## Gate note

`scripts/gate_check.py` still fails because `docs/gates/PHASE_APPROVALS.md` is missing. Per the Owner’s earlier instruction for this audit, I treated that gate as non-blocking and kept this strictly read-only: no application code, config, docs, or reference files were modified.

## A. Worksheet detection investigation — findings

### Independent workbook facts

| Workbook | Worksheet objects | Visible | Hidden | DataFlow `detected_sheets` | UI metric | Processed data sheets | Difference explained |
|---|---:|---:|---:|---:|---:|---:|---|
| `reference/NER_PWID_Consolidated November 2026..xlsx` | 8 | 4 | 4 | 8 | `8 Sheets` | `Register`, `KPLHIV` only | +4 hidden worksheet objects counted |
| `reference/TOP KVP_Cohort Register_GC7_Updated_Nov 2026 .xlsx` | 8 | 4 | 4 | 8 | `8 Sheets` | `Register`, `KPLHIV` only | +4 hidden worksheet objects counted |

Visible worksheets in both files: `Register`, `KPLHIV`, `Defaulters`, `Summary`.
Hidden worksheets in both files: `Sheet2`, `List`, `Sheet3`, `SRname`.

Independent inspection used `openpyxl` for `sheet_state`, `python_calamine` for `sheet_names`, and ZIP/XML inspection for tables/names:

- `openpyxl` and `python_calamine` agree: 8 worksheet objects per workbook.
- Defined names contain only `pedtb`; there are no `xl/tables/*` parts, so Excel tables/named ranges are **not** being counted as worksheets.
- No evidence of duplicate file discovery, repeated ingestion, temporary-file scanning, or cross-workbook sheet accumulation.

### Exact code path

- `core/ingestion.py::get_workbook_sheet_names` lines 111-150 returns `CalamineWorkbook.sheet_names` first, then openpyxl/xlrd fallbacks. It never reads worksheet visibility.
- `core/template_validator.py::validate_kp_template_concordance` line 379 sets `available_sheets = get_workbook_sheet_names(p)` and line 685 stores `detected_sheets=available_sheets`.
- `ui/upload.py` lines 631-637 computes `sheets_count = len(template_report.detected_sheets)` and labels it “Detected Worksheets” with help text “Worksheets detected conforming to KP reporting template specifications.” That label is misleading: `detected_sheets` is **all worksheet objects**, not sheets conforming to the KP template.
- Actual processing selects only alias-matched sheets: `detect_sheet_name` (`core/ingestion.py` lines 153-176) for individual mode and `_find_sheet_for_typology` (`core/consolidation.py` lines 295-309) for consolidated mode.

### Conclusion

The four “extra” worksheets are real hidden worksheet objects (`Sheet2`, `List`, `Sheet3`, `SRname`), not application-generated duplicates. DataFlow reports 8 because it counts every worksheet object including hidden ones, while only `Register` and `KPLHIV` are used for processing. If the business expectation is “4 visible worksheets,” the UI must distinguish worksheet objects vs visible worksheets vs processed data sheets instead of showing a single ambiguous count.

## B. Blank-row / formula-artifact investigation — findings

### Independent record facts

| Workbook / sheet | Rows read below header | Valid client records | Non-record/artifact rows | Evidence |
|---|---:|---:|---:|---|
| NER_PWID `Register` | 21,040 | 678 unique UIC | 20,362 rows with only `Age` populated | Every artifact row has exactly one non-blank column, the `Age` column, value `126.0`; XML shows `DATEDIF(K...,TODAY(),"Y")` formulas in column `L` for rows 682-21043. |
| NER_PWID `KPLHIV` | 603 | 15 unique PROGRAM UIC | 588 rows with only `S/N` + `Duration on ART` populated | XML shows `DATEDIF(O...,TODAY(),"M")` in duration column `Q` for rows 19-606; lookup formulas in `C:J` return empty when PROGRAM UIC is blank. |
| TOP KVP `Register` | 3,544 | 3,544 unique UIC | 0 | All rows have UIC and demographics; Age formulas are legitimate because DOB is populated. |
| TOP KVP `KPLHIV` | 603 | 121 unique PROGRAM UIC | 482 rows with only `Duration on ART` populated | XML shows `DATEDIF(N...,TODAY(),"M")` in duration column `P` for all rows; lookup formulas `B:I` return empty for blank PROGRAM UIC rows 125-606. |

### How the rows enter DataFlow

- `core/ingestion.py::load_sheet_frame` lines 346-391 reads with `engine="calamine"`/`dtype=str`, then drops only rows where **every** cell is empty (`non_empty_mask`). A cached formula value such as `Age=126` or `Duration on ART=0` makes the row “non-empty.”
- `core/consolidation.py::_rows_to_dataframe` lines 312-338 and `_is_row_non_empty` lines 286-292 do the same for consolidated mode: any technically non-empty cell retains the row.
- `core/audit.py::SheetAudit.reconcile` lines 30-38 only checks `rows_in == rows_out + dropped`; it has no record-validity check, so artifact rows reconcile cleanly.
- `core/cleaning.py::clean_register_frame` lines 112-186 and `clean_kplhiv_frame` lines 205-224 normalize values but never drop non-record rows. `clean_register_frame` also fills missing `sr_name` with `"Unknown"`, which is still flagged by `missing_sr_name` because `check_missing_demographic_field(..., treat_unknown_as_missing=True)` (`core/validation.py` lines 782-789).

### Observed DataFlow outputs on the reference files

Read-only runs of DataFlow ingestion/cleaning/DQA produced:

| File / mode | Register rows ingested | KPLHIV rows ingested | DQA exceptions | Interpretation |
|---|---:|---:|---:|---|
| NER_PWID as PWID | 21,040 (`rows_out=21,040`, `dropped_empty=0`) | 603 (`rows_out=603`, `dropped_empty=0`) | 142,534 total: 61,086 Critical + 81,448 Major | 20,362 artifact rows generate ~20,362 exceptions for each of `missing_uic`, `missing_county`, `missing_sr_name`, `missing_sex`, `missing_dob`, `missing_enrolment_date`, `missing_pe_code`. |
| TOP KVP as VP | 3,544 | 603 | 13 Major `hiv_pos_no_art` | Register has no artifact rows; the 13 exceptions are genuine clinical linkage findings. KPLHIV artifact rows do not create Register DQA exceptions but still inflate row-count metrics. |

Independent summary checks on cleaned frames:

- NER_PWID KPLHIV: `compute_kplhiv_summary` gives `Total_KPLHIV` sum = **15**, `Suppressed` = **15** across 2 geography groups.
- TOP KVP KPLHIV: `Total_KPLHIV` sum = **121**, `Suppressed` = **99**.
- Register `TotalCohort` mimic using `nunique(UIC)` per geography gives NER_PWID = **678**, TOP KVP = **3,544**.

### Why cohort / KPLHIV / DQA are wrong

- Individual cohort headline uses row counts, not unique valid clients: `core/runner.py` line 322 `total_cohort = len(reg_clean)`; dashboard uses `res.total_cohort` or `len(filtered_reg)` (`ui/dashboard.py` lines 212, 364-369). For NER_PWID this yields 21,040 instead of 678 unique clients.
- Individual active KPLHIV uses row counts: `core/runner.py` line 267 `active_kplhiv = len(kp_processed)`; dashboard unfiltered uses `res.active_kplhiv` and filtered uses `len(filtered_kp)` (`ui/dashboard.py` lines 213, 367-369, 420-424). For both reference files this yields 603 instead of 15/121 unique KPLHIV clients.
- Summary tables are less wrong for these files because they use `nunique` UIC: `analytics/summaries.py` line 28 `TotalCohort`, `analytics/kplhiv.py` line 59 `Total_KPLHIV`. However `compute_display_analytics`/`extract_art_cascade` (`analytics/display_summary.py` lines 296-298, 655-659) can still fall back to `len(kp_df)`, and the dashboard metric does not consistently use the summary-derived unique count.
- Consolidated mode is worse if artifact rows are present: `core/runner.py` lines 588-601 sets `reg_clean = reg_raw` and runs DQA before analytics; `analytics/consolidated.py` lines 253-257 and 618-626 fabricate `ROW_i`/`KPL_i` identifiers when UIC is absent, which would make blank-UIC artifact rows count as unique clients in `TotalCohort`/`Total_KPLHIV`.
- DQA has no record-validity boundary: `core/validation.py::run_dqa` lines 755-879 evaluates every retained row, so artifact rows produce massive false-positive missing-field exceptions.

## C. Root-cause register

| Issue | Root cause | Evidence | Affected modules | Severity | Proposed fix |
|---|---|---|---|---|---|
| Worksheet count shows 8 vs expected 4 visible | Worksheet enumeration includes hidden sheets and UI counts all worksheet objects under a misleading “conforming sheets” label. | Both workbooks have 8 sheet objects, 4 hidden (`Sheet2`, `List`, `Sheet3`, `SRname`); no tables; only defined name `pedtb`. | `core/ingestion.py`, `core/template_validator.py`, `ui/upload.py`, `core/consolidation.py` | High | Add sheet inventory with visibility; report total/visible/hidden/data sheets separately; prefer visible sheets for processing and warn/block hidden data-sheet matches. |
| Formula-extended blank rows become client records | “Non-empty row” is defined as any non-empty cell; Excel used-range formulas produce cached values (`Age=126`, duration values, `S/N`). | NER Register 20,362 artifact rows; NER KPLHIV 588; TOP KVP KPLHIV 482. DataFlow `dropped_empty=0`. | `core/ingestion.py`, `core/consolidation.py`, `core/audit.py`, `core/cleaning.py` | Critical | Add centralized record-validity filter before alias mapping/cleaning/DQA; exclude only rows with no meaningful content or only serial/derived artifact columns; retain partial records for DQA. |
| Cohort clients inflated | Headline cohort uses `len(rows)`; summary uses per-group `nunique` but dashboard mixes row counts and summary sums. | NER `res.total_cohort` path = 21,040 vs unique UIC = 678; TOP = 3,544 both ways. | `core/runner.py`, `ui/dashboard.py`, `ui/period_cache.py`, `analytics/display_summary.py`, `analytics/summaries.py`, `analytics/consolidated.py` | Critical | Define one authoritative cohort metric: unique non-missing client identifiers on validated records; use it consistently for headline, filters, rates, exports, and Power BI validation. |
| Active KPLHIV inflated/inconsistent | `active_kplhiv=len(kp_processed)` counts rows; dashboard uses row counts when filtered; summary uses `nunique` per group. | NER/TOP KPLHIV rows=603 vs unique UIC=15/121; summary sums=15/121. | `core/runner.py`, `analytics/kplhiv.py`, `analytics/display_summary.py`, `ui/dashboard.py`, `analytics/consolidated.py` | Critical | Compute active KPLHIV once as unique valid KPLHIV clients (pending business confirmation of “active” definition) and reuse for dashboard/exports. |
| DQA exceptions flooded by non-records | DQA runs on unvalidated retained rows; no blank/formula-only exclusion before rules. | NER_PWID = 142,534 exceptions driven by ~20,362 artifact rows × 7 missing-field rules. | `core/validation.py`, `core/runner.py`, `core/consolidation.py` | Critical | Run record validation at ingestion/consolidation boundary so DQA sees only genuine/partial client records; keep partial records eligible for missing-field exceptions. |
| Consolidated mode skips cleaning before DQA and fabricates IDs | `reg_clean = reg_raw`; consolidated analytics assigns `ROW_i`/`KPL_i` when UIC missing. | `core/runner.py` lines 588-601; `analytics/consolidated.py` lines 253-257, 618-626. | `core/runner.py`, `analytics/consolidated.py`, `core/consolidation.py` | High | Apply the same record validation before consolidated DQA/analytics; remove ID fabrication for aggregation or replace with nullable-UIC unique counting plus explicit missing-UIC reporting. |
| Audit trail cannot detect non-record retention | `SheetAudit.reconcile` only checks row arithmetic. | `rows_in=21,040`, `rows_out=21,040`, `dropped_empty=0`, `reconciled=True` for NER Register. | `core/audit.py`, `core/consolidation.py` | Medium | Extend audit metrics with `valid_records`, `blank_rows_excluded`, `formula_only_rows_excluded`, `partial_records`, `duplicate_records` while preserving reconciliation arithmetic. |

## D. Corrective implementation plan

### Phase 1 — Worksheet inventory and truthful reporting

1. Add `core/workbook_inventory.py` with `SheetInfo(name, state, visibility)` and `get_workbook_sheet_inventory(...)`:
   - `.xlsx/.xlsm`: `openpyxl.load_workbook(..., read_only=True)` → `ws.sheet_state` (`visible`/`hidden`/`veryHidden`).
   - `.xlsb/.xls`: best-effort visibility; mark `unknown` if the engine does not expose it.
   - `.csv`: single visible sheet.
2. Keep `get_workbook_sheet_names` API for compatibility, but have `template_validator` and UI use inventory metadata.
3. Update `TemplateValidationReport` with `sheet_inventory`, `visible_sheets`, `hidden_sheets`, `data_sheets_used` while keeping `detected_sheets` as all worksheet objects for backward compatibility.
4. Update `ui/upload.py` metric to show e.g. `8 worksheet objects (4 visible, 4 hidden); data sheets used: Register, KPLHIV` and correct the help text.
5. Update `detect_sheet_name` / `_find_sheet_for_typology` to prefer visible sheets; if the only Register/KPLHIV match is hidden, emit a validation warning or block per Owner-approved policy.

### Phase 2 — Centralized record-validity boundary

1. Add `core/record_validation.py`:
   - `filter_client_records(df, kind="register"|"kplhiv") -> (valid_df, RecordValidationStats)`.
   - Treat `""`, `"nan"`, `"none"`, whitespace as missing without coercing identifiers or stripping leading zeros.
   - Exclude a row only when it has **no populated cells** or when **all populated columns are non-record artifact columns** (serial numbers and derived/volatile fields such as `S/N`, `Age`, `Current AGE`, `Age Group`, `Duration on ART`, `TCA Months`, month-count fields). Encounter/clinical/demographic content remains qualifying so partial genuine records are retained for DQA.
   - Return counts: `rows_in`, `valid_records`, `blank_rows_excluded`, `formula_only_rows_excluded`, `partial_records`, `duplicate_records` (duplicates remain a separate DQA/audit measure).
2. Integrate in `core/ingestion.py::ingest_workbook` immediately after `load_sheet_frame` and before alias mapping/cleaning/DQA; update `SheetAudit.dropped_records` so `rows_in = rows_out + dropped_empty + non_record_excluded` still reconciles.
3. Integrate in `core/consolidation.py::_validate_single_workbook_core` after `_rows_to_dataframe`; extend `WorksheetValidationResult`, `TypologyConsolidationStats`, and `ConsolidationAudit.to_dataframe` with non-record/formula-only/partial counts separate from “blank excluded.”
4. Ensure consolidated mode runs the same validation before `run_dqa` and before `run_consolidated_analytics`.

### Phase 3 — Cohort and active KPLHIV semantics

1. Replace row-count headline metrics with unique-client metrics on validated records:
   - `total_cohort` = unique non-missing `kp_vp_unique_identifier_code` in validated Register.
   - `active_kplhiv` = unique non-missing KPLHIV client identifier, pending Owner confirmation of whether “active” means KPLHIV-sheet membership or an on-ART/status criterion.
2. Update `core/runner.py`, `ui/dashboard.py`, `ui/period_cache.py`, and `analytics/display_summary.py` so unfiltered and filtered views use the same unique-client grain.
3. In `analytics/consolidated.py`, stop fabricating `ROW_i`/`KPL_i` IDs for aggregation; count only non-missing identifiers for `TotalCohort`/`Total_KPLHIV` and report missing-identifier partials separately. Confirm whether per-group `nunique` sums are an approved business rule because the same client in two typologies/geographies can be counted twice when summed.

### Phase 4 — DQA boundary

1. Keep `run_dqa` rules unchanged, but guarantee it receives only validated records.
2. Add explicit tests that:
   - formula-only/blank rows produce zero DQA exceptions;
   - a retained partial record missing UIC still produces `missing_uic`;
   - genuine clinical inconsistencies such as `hiv_pos_no_art` are still detected.

### Phase 5 — Regression and acceptance tests

Add synthetic fixtures only; do not commit reference workbooks or row-level data:

- Workbook inventory: 4 visible + 4 hidden sheets; hidden `Register`/`KPLHIV` warning path; CSV/xlsb fallbacks.
- Record validation: formula-only `Age` row excluded; `S/N`+duration-only KPLHIV row excluded; partial record missing UIC retained; leading-zero UIC preserved; completely empty sheet still errors clearly.
- Ingestion: NER-like synthetic Register with valid rows + formula-Age artifact rows → `rows_out` equals valid records and `dropped_records` reconciles.
- DQA: artifact rows produce no exceptions; partial missing-UIC row produces Critical `missing_uic`; `hiv_pos_no_art` still detected.
- Cohort/KPLHIV: unique-client counts reconcile to independently computed fixture expectations; filtered dashboard counts use unique clients.
- Consolidation: per-typology audit shows non-record exclusions and no `ROW_i`/`KPL_i` inflation.

Verification commands after implementation:

- `./.venv/Scripts/python.exe -m pytest tests/unit/test_ingestion.py tests/unit/test_dqa.py tests/integration/test_kp_consolidation.py tests/unit/test_regional_partial_consolidation.py`
- New record-validation/workbook-inventory test modules.
- `./.venv/Scripts/python.exe -m ruff check core analytics ui reporting`
- Manual reference verification script printing only aggregate counts/hashes, no identifiers.

## E. Impact assessment

- Any previously processed workbook with Excel used-range/formula artifacts is suspect: cohort headline, active KPLHIV, DQA exception counts, cleaned-data exports, and any published Power BI datasets derived from them should be regenerated after the fix.
- NER_PWID-like files are severely affected (cohort 21,040 vs 678; KPLHIV 603 vs 15; DQA 142,534 vs expected 0 after excluding non-records). TOP KVP-like files are less affected for Register/DQA but still have KPLHIV row-count inflation (603 vs 121) and should be regenerated for consistent active-KPLHIV reporting.
- Golden/oracle stability: current synthetic fixtures may not contain formula-artifact rows, so many released numbers may remain unchanged; any changed synthetic number must be logged per `AGENTS.md` number-stability contract.

## Open business-rule questions for Owner approval

1. Confirm the record-validity rule: exclude only rows with no meaningful content or only serial/derived artifact columns; retain encounter/clinical-only and demographic-partial rows for DQA. Should any additional columns be treated as non-qualifying?
2. Confirm cohort grain: unique non-missing UIC vs validated record rows. Current proposal uses unique non-missing UIC for headline cohort while retaining partial records for DQA.
3. Confirm “active KPLHIV” definition: unique clients present in KPLHIV sheet vs clients meeting an on-ART/status criterion.
4. Confirm hidden-sheet policy: count/report hidden sheets but prefer visible sheets; should a hidden sheet named `Register`/`KPLHIV` be blocked or only warned?
5. Confirm consolidated-mode rule for missing UIC: never fabricate `ROW_i`/`KPL_i`; count only non-missing identifiers and report partials separately.
