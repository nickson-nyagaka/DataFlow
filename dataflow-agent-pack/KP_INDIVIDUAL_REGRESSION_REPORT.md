# KP Individual Mode Regression Report

## 1. Purpose
This report verifies that introducing the optional **Consolidated Multi-Typology KP** workflow caused **zero mathematical, structural, UI, or reporting regressions** to the existing **Individual KP** workflow across all five typologies (`FSW`, `MSM`, `PWID`, `TG`, `VP`).

---

## 2. Pre-Change Baseline vs. Post-Change Verification

A deterministic baseline snapshot (`scratch/individual_baseline.json`) was captured **prior to any code modifications** across:
- **5 Synthetic Typology Cohorts** (`FSW`, `MSM`, `PWID`, `TG`, `VP`; 60 clients each, seeds `2027..2031`) across `Q1`, `Q2`, and `SEM` (15 runs).
- **2 Real Reference Workbooks** (`reference/TG Register.xlsb`, 2,856 rows; `reference/PWID Register_September 2026.xlsb`, 19,432 rows) across `Q1`, `Q2`, and `SEM` (6 runs).

After completing all implementation changes, `verify_individual_regression.py` re-executed all **21 dataset-period runs** through `run_full_pipeline`, `build_export_summary`, `compute_kpi_demographic_summary`, and `compute_display_analytics`:

> **Result:** `Compared 21 dataset-period runs. Mismatches: 0` — **100.00% exact field-for-field match.**

---

## 3. Verified Individual-Mode Metrics (Baseline == Post-Change)

### 3.1 Real Reference Datasets

| Dataset | Period | Cohort | Defined Package | HTS Tested | PrEP Active | Active KPLHIV | Suppressed | Export DP Sum | KPI Total | Diff |
|---|---|---|---|---|---|---|---|---|---|---|
| `TG Register.xlsb` | `Q1` | 2,856 | 2,775 | 2,697 | 1,124 | 94 | 55 | 2,775 | 15 | **0** |
| `TG Register.xlsb` | `Q2` | 2,856 | 2,759 | 2,702 | 976 | 94 | 55 | 2,759 | 15 | **0** |
| `TG Register.xlsb` | `SEM` | 2,856 | 2,817 | 2,756 | 1,330 | 94 | 55 | 2,817 | 15 | **0** |
| `PWID Register_September 2026.xlsb` | `Q1` | 19,432 | 18,259 | 18,369 | 3,760 | 533 | 463 | 18,259 | 15 | **0** |
| `PWID Register_September 2026.xlsb` | `Q2` | 19,432 | 0 | 0 | 0 | 533 | 463 | 0 | 15 | **0** |
| `PWID Register_September 2026.xlsb` | `SEM` | 19,432 | 18,259 | 18,369 | 3,760 | 533 | 463 | 18,259 | 15 | **0** |

### 3.2 Synthetic All-Five-Typology Matrix (`Q1`, `Q2`, `SEM` — 15 Runs)

- `SYNTH_FSW` (`Q1` / `Q2` / `SEM`): Cohort `60`, Defined Package `25 / 25 / 25`, HTS Tested `24 / 20 / 24`, PrEP `8 / 6 / 8`, Export DP `25 / 25 / 25`, KPI Total `16` — **0 diffs**.
- `SYNTH_MSM` (`Q1` / `Q2` / `SEM`): Cohort `60`, Defined Package `25 / 25 / 25`, HTS Tested `24 / 20 / 24`, PrEP `8 / 6 / 8`, Export DP `25 / 25 / 25`, KPI Total `16` — **0 diffs**.
- `SYNTH_PWID` (`Q1` / `Q2` / `SEM`): Cohort `60`, Defined Package `25 / 25 / 25`, HTS Tested `24 / 20 / 24`, PrEP `8 / 6 / 8`, Needles & Syringes `1,518 / 1,507 / 3,025`, Export DP `25 / 25 / 25`, KPI Total `17` — **0 diffs**.
- `SYNTH_TG` (`Q1` / `Q2` / `SEM`): Cohort `60`, Defined Package `25 / 25 / 25`, HTS Tested `24 / 20 / 24`, PrEP `8 / 6 / 8`, Export DP `25 / 25 / 25`, KPI Total `16` — **0 diffs**.
- `SYNTH_VP` (`Q1` / `Q2` / `SEM`): Cohort `60`, Defined Package `25 / 25 / 25`, HTS Tested `24 / 20 / 24`, PrEP `8 / 6 / 8`, Export DP `25 / 25 / 25`, KPI Total `16` — **0 diffs**.

---

## 4. Automated Pytest Regression Suites (Post-Change)

Executed via `.venv\Scripts\python.exe -m pytest`:
- `tests/integration/test_real_tg_pwid_validation.py`
- `tests/integration/test_population_period_matrix.py`
- `tests/integration/test_kp_template_concordance.py`
- `tests/integration/test_kp_consolidation.py`
- `tests/unit/test_ui.py` (including AST check verifying zero analytical `.groupby`/`.agg` logic in `ui/` and AppTest renders for all pages)
- `tests/unit/test_reporting.py`
- `tests/unit/test_analytics.py`

**Outcome:** **104 passed, 0 failed**.

