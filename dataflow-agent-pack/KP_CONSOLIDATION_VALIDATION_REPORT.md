# KP Consolidation Validation Report

## 1. Executive Summary
The Consolidated Multi-Typology KP workflow (`analytics/consolidated.py` + `core/consolidation.py` + `core/runner.py`) was validated against `reference/OPTMIZED_MERGING.ipynb` across:
1. Real reference workbooks (`reference/PWID Register_September 2026.xlsb` and `reference/TG Register.xlsb`).
2. Full 5-typology (FSW, MSM, PWID, TG, VP + FFX/TRU sub-typologies) 337-column Register / 72-column KPLHIV integration bundles (`tests/integration/test_kp_consolidation.py`).

All **10 tests in `tests/integration/test_kp_consolidation.py` passed (41.09s)** and all **104 tests** across the combined regression + consolidation pytest run passed with zero failures.

---

## 2. Notebook-vs-DATAFLOW Validation Results

### 2.1 Real Reference Datasets (`OPTMIZED_MERGING.ipynb` Parity)

| Dataset | Indicator / Metric | Period | Notebook Output (`OPTMIZED_MERGING.ipynb`) | DATAFLOW Consolidated Output | Match Status |
|---|---|---|---|---|---|
| `PWID Register_September 2026.xlsb` | Defined Package (`DefinedPackage_Q1`) | Q1 | **17,770** | **17,770** | EXACT MATCH |
| `PWID Register_September 2026.xlsb` | Total KPLHIV (`Total_KPLHIV`) | ALL | **533** | **533** | EXACT MATCH |
| `PWID Register_September 2026.xlsb` | Virally Suppressed (`<1000 cp/ml` or `LDL`) | ALL | **484** | **484** | EXACT MATCH |
| `TG Register.xlsb` | Defined Package (`DefinedPackage_Q1`) | Q1 | **2,697** | **2,697** | EXACT MATCH |
| `TG Register.xlsb` | Defined Package (`DefinedPackage_Q2`) | Q2 | **2,674** | **2,674** | EXACT MATCH |

### 2.2 Multi-Typology & Period-Level Validation (`test_kp_consolidation.py`)

| Check | Scope | Observed Result | Status |
|---|---|---|---|
| **5-Dataset Valid Upload Gate** | FSW, MSM (`MSM` sheet), PWID, TG (`GC7`/`Q5-Q8` KPLHIV), VP | 337 Register / 72 KPLHIV validated across all 5 workbooks; `all_passed=True` | PASS |
| **Bad Register Col Count** | 336-column TG Register | Rejected (`TG / Register`, `336/337`, processing locked) | PASS |
| **Bad KPLHIV Col Count** | 71-column VP KPLHIV | Rejected (`VP / KPLHIV`, `71/72`, processing locked) | PASS |
| **Header Mismatch / Duplicate (337 Cols)** | Duplicated header inside Month 1 block | Rejected despite exact 337 column count | PASS |
| **Missing Worksheet** | PWID missing `KPLHIV` sheet | Rejected (`(Missing)`, processing locked) | PASS |
| **Provenance & Reconciliation** | 4 raw FSW rows (1 embedded blank) + MSM + PWID + TG + VP | `register_reconciled=True` (`10 == 10`), `kplhiv_reconciled=True` (`6 == 6`), `_source_typology` & `FFX`/`TRU` preserved | PASS |
| **PWID NSP Gating** | PWID with NSP=15 vs PWID with NSP=0 | NSP=15 → `definedpackage_q1=1`; NSP=0 → `definedpackage_q1=0` | PASS |
| **Non-PWID NSP Exemption** | TG row with NSP=99; FSW/MSM/FFX/VP/TRU without NSP | Non-PWID `nsp_q*=0` & `total_nsp_*=0`; `nsp_met_*=1`; Defined Package unaffected | PASS |
| **PLHIV Exact Case Rule** | `'Known positive'` (FFX) vs `'Known Positive'` (MSM) | FFX counted (`plhivservice_q1=1`); MSM capital `'P'` gives `plhiv=0` matching Cell 19 | PASS |
| **Q1 / Q2 / SEM & Analytics–Export Parity** | `Q1`, `Q2`, `SEM` full `run_consolidated_pipeline` | `executive_metrics['defined_package'] == exp_sum[f'DefinedPackage_{per}'].sum()`, `PREP_*` identical, `validate_summary_workbook` valid | PASS |
| **Session Reset Cleanup** | `reset_session()` | Clears `kp_processing_mode`, `consolidated_uploads`, `consolidated_validation_report`, `consolidation_audit` | PASS |

---

## 3. Documented Discrepancies & Resolutions During Validation
1. **Real `TG Register.xlsb` Header Spacing (`# Months Prep Dipensed(For...)`)**:
   - *Finding*: `TG Register.xlsb` omitted the space/newline before `(` compared to `KP_TEMPLATE.xlsx`.
   - *Correction*: Updated `_normalize_header_text()` in `core/consolidation.py` to normalize spacing before `(` (`re.sub(r"\s*\(", " (", s)`), enabling valid real registers to pass while preserving strict swap/duplicate detection.
2. **Real `TG` / `PWID` KPLHIV Cycle & Quarter Columns**:
   - *Finding*: KPLHIV Col 29 (`GC7 (June2026 ART STATUS)` vs `NFM3 (June2024 ART STATUS)`) and Cols 67–70 (`Q1..Q4` vs `Q5..Q8`) vary across reporting cycles.
   - *Correction*: Implemented `_is_kplhiv_slot_compatible()` in `core/consolidation.py` and positional 72-column alignment (`OPTMIZED_MERGING.ipynb` Cell 9) so valid cycle variations pass and stack cleanly.
3. **PrEP Cascade Fallback Guard in `display_summary.py`**:
   - *Finding*: `extract_prep_cascade` falls back to Individual `compute_prep_indicators` if `prep_restart_q1` is missing.
   - *Correction*: Added Cell 19 `prep_restart_q1` / `prep_restart_q2` in `analytics/consolidated.py` so PrEP counts strictly retain Cell 19 values across Dashboard, Analytics, and Exports.

