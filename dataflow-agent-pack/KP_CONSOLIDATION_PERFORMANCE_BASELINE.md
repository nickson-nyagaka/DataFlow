# KP Consolidation Performance Baseline

## 1. Benchmark Environment & Dataset Specification
- **Platform:** Windows (`127.0.0.1:8501` offline DATAFLOW stack), Python 3.14.7, `pandas`, `numpy`, `python-calamine`, `openpyxl`.
- **Benchmark Suite (5-Workbook Multi-Typology Bundle, ~14.0 MB total):**
  - `FSW`: `FSW_Bench.xlsx` (`0.40 MB`, 3,000 Register rows, 150 KPLHIV rows)
  - `MSM`: `MSM_Bench.xlsx` (`0.27 MB`, 2,000 Register rows, 100 KPLHIV rows, sheet `'MSM'`)
  - `PWID`: `PWID Register_September 2026.xlsb` (`4.32 MB`, 19,432 Register rows, 533 KPLHIV rows)
  - `TG`: `TG Register.xlsb` (`8.74 MB`, 2,856 Register rows, 94 KPLHIV rows)
  - `VP`: `VP_Bench.xlsx` (`0.27 MB`, 2,000 Register rows, 100 KPLHIV rows)
- **Combined Consolidated Dimensions:** **29,288 Register rows × 337 raw columns** (418 columns post-analytics) and **977 KPLHIV rows × 72 columns**.

---

## 2. Granular Operation Baseline (`profile_consolidation_baseline.py`)

| Operation | Baseline Time (s) | Throughput | Notes |
|---|---|---|---|
| **01. Schema & Header Validation (5 workbooks)** | `22.242s` | — | Opened each workbook 3–5× (`openpyxl` + `calamine` + `pd.read_excel`) |
| **02. Excel Load & Consolidation (Register + KPLHIV)** | `16.595s` | `1,764.9 rows/s` | Sequential `pd.read_excel(..., dtype=object)` for all 10 sheets |
| **03. Register Indicators & Defined Package (`Cell 19`)** | `0.562s` | `52,160.3 rows/s` | Contained row-wise Python `.apply()` on keys & age |
| **04. KPLHIV Viral Load & Suppression (`Cell 22`)** | `0.048s` | `20,568.4 rows/s` | Row-wise `.apply()` on viral load & keys |
| **05. Full Consolidated Analytics (`Cells 11–29`)** | `0.874s` | `33,495.0 rows/s` | Executed **3 times** per pipeline run |
| **06. DQA Execution (19-Rule Engine)** | `1.270s` | `23,052.3 rows/s` | 2,559 exceptions evaluated |
| **07. `build_export_summary` (4-Key Layout)** | `1.397s` | — | Re-ran `run_consolidated_analytics()` from scratch |
| **08. `compute_kpi_demographic_summary`** | `0.347s` | — | Age × Sex pivot matrix |
| **09. `build_reporting_package` (Cold)** | `39.671s` | — | Re-ran summary analytics + dual 292 MB XML ZIP injection |

---

## 3. End-to-End Pipeline Baseline (3 Iterations)

| Iteration | Total Time (s) | Ingestion (s) | Cleaning (s) | DQA (s) | Analytics (s) | Reporting (s) |
|---|---|---|---|---|---|---|
| Iteration 1 | `70.660s` | `38.476s` | `0.061s` | `1.134s` | `2.382s` | `28.479s` |
| Iteration 2 | `51.317s` | `24.667s` | `0.040s` | `0.770s` | `1.433s` | `24.294s` |
| Iteration 3 | `62.695s` | `25.533s` | `0.046s` | `0.779s` | `1.930s` | `34.223s` |
| **Median** | **`62.695s`** | **`25.533s`** | **`0.046s`** | **`0.779s`** | **`1.930s`** | **`28.479s`** |

- **Standalone Baseline Peak RSS Memory:** **`1,576.68 MB`** (`510.07 MB` post-run RSS).
- **Baseline Reference Outputs:** `reg_rows=29,288`, `kpl_rows=977`, `total_cohort=29,281`, `defined_package_sem=27,498`, `hts_tested_sem=27,775`, `prep_active_sem=11,814`, `active_kplhiv=976`, `suppressed=786`, `dqa_exceptions=2,559`.
