# KP Multi-Typology Consolidation — Implementation Report

## 1. Architecture & Strict Mode Separation
The Multi-Typology KP Dataset Consolidation feature is implemented as an **additive, isolated processing mode (`CONSOLIDATED`)** alongside the protected single-dataset KP workflow (`INDIVIDUAL`).

- **Individual Mode (`INDIVIDUAL`)**: Continues to execute `core.runner.run_full_pipeline` → `analytics.engine.run_analytics` → `analytics/defined_package.py` / `hts.py` / `prep.py` / `viral_load.py` with zero changes to calculations, templates, or reporting outputs.
- **Consolidated Mode (`CONSOLIDATED`)**: Routes through dedicated modules `core/consolidation.py` and `analytics/consolidated.py` via `core.runner.run_consolidated_pipeline`, strictly reproducing `reference/OPTMIZED_MERGING.ipynb`.

---

## 2. New & Updated Files

### Core Validation, Consolidation & Pipeline Execution
- **`core/consolidation.py`** *(New)*:
  - Enforces upload of all five typologies (`FSW`, `MSM`, `PWID`, `TG`, `VP`).
  - Validates worksheet presence (`Register` or typology alias e.g. `MSM`; `KPLHIV`), exact column counts (`337` Register / `72` KPLHIV), non-empty data rows, zero blank/`Unnamed:` headers, intra-block duplicate detection across demographic (`0..18`) and 6×53 monthly encounter blocks, positional alignment against `CANONICAL_REGISTER_HEADERS` & `KPLHIV_HEADERS` (allowing parameterized KPLHIV cycle/quarter columns), and cross-workbook structural compatibility.
  - Combines all 5 Register sheets and 5 KPLHIV sheets using `pyjanitor.clean_names()` and positional column alignment (`OPTMIZED_MERGING.ipynb` Cell 5 & 9), preserving `_source_typology` and `_source_file` provenance without altering granular `key_vulnerable_population_type` values (`FFX`, `TRU`, etc.).
  - Produces `ConsolidationAudit` detailing per-typology raw rows, blank rows excluded, retained rows, duplicate UIC flags, and source-to-consolidated reconciliation.
- **`core/runner.py`** *(Updated)*:
  - Added optional `processing_mode` and `consolidation_audit` fields on `PipelineResult` (backward-compatible defaults).
  - Added `run_consolidated_pipeline(...)` executing all 5 progress-tracked stages (Validation/Consolidation → Preparation → 19-Rule DQA → Notebook Consolidated Analytics → Consolidated Excel/ZIP Reporting).

### Analytical Engine & Presentation Layer
- **`analytics/consolidated.py`** *(New)*:
  - Faithfully implements `OPTMIZED_MERGING.ipynb` Cells 11, 12, 14, 16, 18, 19, 22, 23, 26, and 29 (`CONSOLIDATED_SR_NAME_MAP`, `CONSOLIDATED_COUNTY_MAP`, `get_cols`, `month_cols`, `any_in`, `any_gt0`, `row_sum`, PWID NSP gating, exact `'Known positive'` PLHIV pathway, `<1000 cp/ml` KPLHIV suppression, 4-key `final_summary`, and `typology_summary`).
- **`analytics/display_summary.py`** *(Updated)*:
  - Includes PWID-only `Needles & Syringes` in `CONSOLIDATED` commodities, includes `Typology` in `geography_summary`, and computes `typology_breakdown` without placing any `.groupby()`/`.agg()` logic inside `ui/`.

### Reporting & Excel Exports
- **`config/reporting/excel_templates.yaml`** *(Updated)*:
  - Added `TYPOLOGY` group color and `semester_consolidated`, `q1_consolidated`, and `q2_consolidated` 4-key (`county`, `sr_name`, `region`, `key_vulnerable_population_type`) layouts including the `NSP` block.
- **`reporting/template_manager.py`** *(Updated)*:
  - Routes `population == "CONSOLIDATED"` to `q1_consolidated` / `q2_consolidated` / `semester_consolidated` and worksheet name `"CONSOLIDATED_Summary"`.
- **`reporting/summary_builder.py`** *(Updated)*:
  - Routes `CONSOLIDATED` summary generation to `analytics.consolidated.run_consolidated_analytics`, ensuring Dashboard, Analytics, and Excel Exports share the exact same calculations.
- **`reporting/excel_exporter.py` & `reporting/workbook_validator.py`** *(Updated)*:
  - Dynamically support 4 key columns (`county`, `sr_name`, `region`, `key_vulnerable_population_type`) for consolidated workbooks (`TOTAL` merge and dynamic `=SUM()` formulas start at column 5) while keeping 3 key columns for all individual workbooks.
- **`reporting/package_builder.py`** *(Updated)*:
  - Exports clearly-named `DATAFLOW_Master_CONSOLIDATED_{period}.xlsx`, `01_Summary_CONSOLIDATED_{period}.xlsx`, `05_Consolidation_Audit_CONSOLIDATED_{period}.xlsx`, and `DATAFLOW_Package_CONSOLIDATED_{period}.zip` with `Typology_Summary` and `Consolidation_Audit` tabs.

### User Interface & Session Isolation
- **`launcher.py` & `ui/upload.py`** *(Updated)*:
  - Presents two explicit KP options: **1. Process Individual Dataset** (existing single-file interface untouched) and **2. Consolidate Multiple KP Datasets** (five-typology upload cards, strict 5-dataset validation table with expected vs detected structure & corrective action, and locked `Proceed to Data Processing` gate).
- **`ui/processing.py`, `ui/dashboard.py`, `ui/analytics.py`, `ui/exports.py`** *(Updated)*:
  - Seamlessly run `run_consolidated_pipeline`, render Dashboard multi-typology breakdown and reconciliation audit, add Typology filter on Analytics, and label Consolidated export packages.
- **`ui/session.py`** *(Updated)*:
  - Clears all consolidation-specific state (`kp_processing_mode`, `consolidated_uploads`, `consolidated_validation_report`, `consolidation_audit`) and temporary files on `reset_session()` (`New Session`).

