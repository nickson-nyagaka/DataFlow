# KP Consolidation Accuracy & Regression Report

## 1. Exact Output Parity Verification (Baseline vs. Optimised)
Every indicator, record count, DQA exception count, and Excel export value produced by the optimised implementation was compared against the pre-optimisation baseline (`perf_baseline.json`) on the identical 5-workbook suite (`FSW`, `MSM`, `PWID`, `TG`, `VP` — 29,288 Register rows, 977 KPLHIV rows):

| Metric / Indicator | Original Baseline | Optimised Implementation | Difference |
|---|---|---|---|
| **Consolidated Register Records** | `29,288` | `29,288` | **0 (Exact)** |
| **Consolidated KPLHIV Records** | `977` | `977` | **0 (Exact)** |
| **Total Cohort (`TotalCohort`)** | `29,281` | `29,281` | **0 (Exact)** |
| **Defined Package (`DefinedPackage_SEM`)** | `27,498` | `27,498` | **0 (Exact)** |
| **HTS Tested (`HTS_SEM_ANY`)** | `27,775` | `27,775` | **0 (Exact)** |
| **PrEP Active (`PREP_SEM`)** | `11,814` | `11,814` | **0 (Exact)** |
| **Active KPLHIV (`Total_KPLHIV`)** | `976` | `976` | **0 (Exact)** |
| **Virally Suppressed (`<1000 cp/ml` / `LDL`)** | `786` | `786` | **0 (Exact)** |
| **DQA Exceptions (19-Rule Engine)** | `2,559` | `2,559` | **0 (Exact)** |

---

## 2. Notebook Parity & Automated Test Suite Results (Post-Optimisation)

Executed via `.venv\Scripts\python.exe -m pytest`:
- `tests/integration/test_kp_consolidation.py` (**10 passed**):
  - Valid 5-dataset upload gate (`337` Register / `72` KPLHIV)
  - Rejection of bad Register column count (`336/337`), bad KPLHIV column count (`71/72`), duplicate/swapped headers at `337` columns, and missing worksheets
  - Provenance preservation (`_source_typology`, `FFX`, `TRU`) and count reconciliation
  - PWID NSP gating (`nsp_met_q1/q2`) vs non-PWID exemption
  - Exact `OPTMIZED_MERGING.ipynb` parity on real `PWID Register_September 2026.xlsb` (`DefinedPackage_Q1 = 17,770`, `Total_KPLHIV = 533`) and `TG Register.xlsb` (`DefinedPackage_Q1 = 2,697`, `DefinedPackage_Q2 = 2,674`)
  - Q1, Q2, and SEM Analytics ↔ Excel export parity & `validate_summary_workbook` formula checks
  - `reset_session()` consolidation state & cache cleanup
- `tests/integration/test_real_tg_pwid_validation.py` (**2 passed** — Individual mode real TG & PWID unaffected)
- `tests/integration/test_population_period_matrix.py` (**15 passed** — Individual FSW/MSM/PWID/TG/VP × Q1/Q2/SEM unaffected)
- `tests/integration/test_kp_template_concordance.py` (**9 passed**)
- `tests/unit/test_ui.py` (**24 passed** — includes zero-analytics-in-UI AST scan and AppTest renders)
- `tests/unit/test_reporting.py` (**21 passed**)
- `tests/unit/test_analytics.py` (**23 passed**)

**Total Post-Optimisation Result:** **104 passed, 0 failed**.
