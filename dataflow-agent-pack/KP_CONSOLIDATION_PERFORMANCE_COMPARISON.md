# KP Consolidation Performance Comparison (Before vs. After)

## 1. End-to-End & Stage-Level Comparison (Median of 3 Iterations)

| Metric | Original Implementation | Optimised Implementation | Improvement |
|---|---|---|---|
| **Total execution time (Median E2E)** | `62.695s` | **`32.576s`** | **-48.0% (1.92× faster)** |
| **Excel ingestion & consolidation time (Stage 1)** | `25.533s` | **`2.746s`** | **-89.2% (9.30× faster)** |
| **UI Pre-flight Validation (5 workbooks, cold)** | `22.242s` | **`1.686s`** | **-92.4% (13.2× faster)** |
| **UI Pre-flight Validation (5 workbooks, cached rerun)** | `22.242s` | **`0.011s`** | **-99.95% (1,986× faster)** |
| **Standalone Load + Consolidation (`02_consolidate`)** | `16.595s` | **`2.881s`** | **-82.6% (5.76× faster)** |
| **Cleaning stage time (Stage 2)** | `0.046s` | **`0.000s`** | **-100.0% (zero-copy)** |
| **DQA execution time (Stage 3)** | `0.779s` | `1.270s` | Within variance (`~1s`) |
| **Analytical processing time (`run_consolidated_analytics`)** | `0.874s` (×3 = `2.62s`) | **`0.886s`** (×1) | **Single-pass reuse (eliminated 2× redundant runs)** |
| **Reporting preparation time (Stage 5 median)** | `28.479s` | **`24.696s`** | **-13.3% (`-33.4%` cold: `39.671s` → `26.409s`)** |
| **Standalone Peak RSS Memory** | `1,576.68 MB` | `1,740.80 MB` | `+10.4%` (`+164 MB` during concurrent 2-thread DEFLATE) |
| **Register records** | `29,288` | `29,288` | **100% preserved** |
| **KPLHIV records** | `977` | `977` | **100% preserved** |

---

## 2. Key Takeaways & Remaining Architectural Bounds
1. **Ingestion Bottleneck Eliminated:** Eliminating 3–5× redundant workbook opens and switching to single-pass parallel `calamine` ingestion cut Stage 1 from `25.53s` to **`2.75s`**, and UI pre-flight validation from `22.24s` to **`1.69s` cold / `0.01s` cached**.
2. **Analytics Redundancy Eliminated:** `run_consolidated_analytics()` now executes **once** per pipeline run instead of 3 times (`precomputed_analytics` / `precomputed_summary` reuse).
3. **Remaining Time Distribution:** **76% of the remaining 32.58s** (`24.70s`) is spent inside `build_reporting_package()` generating and DEFLATE-compressing the **291.96 MB** `Cleaned Register` XML twice (`DATAFLOW_Master_CONSOLIDATED_SEM.xlsx` and `02_Cleaned_Data_CONSOLIDATED.xlsx`, plus zipping them into `DATAFLOW_Package_CONSOLIDATED_SEM.zip`). Further reduction below ~25s would require changing the Excel export artifact specification (e.g., omitting duplicate `Cleaned Register` tabs across Master and Modular ZIP), which was intentionally avoided to preserve existing reporting structure.
