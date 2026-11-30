# KP Consolidation Optimisation Log

All optimisations preserve **100% mathematical, structural, DQA, and reporting parity** with `OPTMIZED_MERGING.ipynb` and the baseline implementation.

---

## 1. Ingestion & Validation (`core/consolidation.py`)
- **Single-Open `calamine` Ingestion & Validation:** Replaced the 3–5× workbook re-opens (`openpyxl` + `calamine` + `pd.read_excel`) with a single `python_calamine.CalamineWorkbook.from_filelike()` open per workbook across `.xlsx`, `.xlsb`, `.xls`, and `.xlsm`.
- **In-Memory Single-Pass Row Conversion (`_rows_to_dataframe`):** Converts the already-loaded `calamine` row matrix directly into a `clean_names()` DataFrame using `_pandas_dedup_headers()`, eliminating redundant `pd.read_excel()` parses while preserving exact pandas duplicate-column suffixing (`.1`..`.5`) and EOF blank-row trimming.
- **Content-Addressed Validation Cache (`_VALIDATION_CACHE`):** Caches `DatasetValidationResult` by `(typology, sha256(file_bytes))` (bounded to 32 entries and cleared on `reset_session()`), reducing UI upload re-validation from `22.24s` to `0.011s`.
- **Bounded Parallel Workbook Processing:** Uses `ThreadPoolExecutor(max_workers=min(5, os.cpu_count() or 2))` across the 5 independent typologies (`FSW`, `MSM`, `PWID`, `TG`, `VP`), assembling results in deterministic typology order.

## 2. Analytical Pipeline (`analytics/consolidated.py`)
- **Vectorized Standardization:** Replaced row-wise Python `.apply()` lambdas for `region`, `sr_name`, `county`, `age_group`, and demographic identifiers with vectorized `.astype("string").str.strip().str.upper().replace(...)` and `np.select(...)`.
- **Unique-Value Mapping for Viral Load:** Replaced row-by-row `standardize_consolidated_viral_load()` / `is_consolidated_suppressed()` `.apply()` calls with unique-value map lookup (`ckp[vl_col].map(vl_map)`).
- **Shallow Frame Entry (`copy(deep=False)`):** Avoids unnecessary deep copies of the 337-column raw matrix when building derived indicator columns via `pd.concat`.

## 3. Pipeline Orchestration & Summary Reuse (`core/runner.py`, `reporting/summary_builder.py`, `reporting/package_builder.py`)
- **Eliminated Double Validation in `run_consolidated_pipeline()`:** `consolidate_kp_workbooks()` validates and loads all 5 workbooks in one unified parallel pass.
- **Single-Run Analytics Reuse:** Added optional `precomputed_analytics` to `build_export_summary()` and `precomputed_summary` to `build_reporting_package()`, eliminating the 2nd and 3rd redundant executions of `run_consolidated_analytics()`.
- **Zero-Copy Stage 2 Pass:** Avoided redundant `reg_raw.copy()` / `kp_raw.copy()` in `run_consolidated_pipeline()` Stage 2.

## 4. Reporting & Memory Management (`reporting/cleaned_data_exporter.py`, `reporting/package_builder.py`, `ui/session.py`)
- **Zero-Copy `header_only` Path:** `export_dataframe_sheet(..., header_only=True)` no longer copies or masks the full DataFrame.
- **Fast-Path `generate_sheet_xml_rows()`:** Added `type(val) is str` / `int` / `float` fast-path checks and fast ASCII-safe `xml_escape()` guard (skipping regex/replace when `& < > " '` and control characters are absent).
- **Streaming Disk-Backed `inject_sheet_xml_bytes()`:** Streams `orig_sheet_xml[:pos]`, `xml_rows_bytes`, and `orig_sheet_xml[pos:]` directly into `ZipFile(..., ".tmp")` via `zout.open(..., "w")` and `os.replace()`, eliminating the ~300 MB string concatenation and `io.BytesIO` ZIP copy.
- **Concurrent XML Injection:** Injects `Cleaned Register` XML into `DATAFLOW_Master_CONSOLIDATED_*.xlsx` and `02_Cleaned_Data_CONSOLIDATED.xlsx` concurrently on 2 threads (leveraging `zlib` GIL release) and explicitly frees `register_xml_bytes` immediately afterward.
- **Session Cache Cleanup:** `reset_session()` in `ui/session.py` now also invokes `clear_consolidation_validation_cache()`.
