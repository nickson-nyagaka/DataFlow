# KP Consolidation Profiling Report

## 1. Executive Profiling Findings
Empirical profiling of the 5-workbook consolidation workflow (29,288 Register rows, 977 KPLHIV rows) revealed that **merging (`pd.concat`) itself was NOT the primary bottleneck**. Instead, **91% of total end-to-end execution time** (`54.0s` out of `62.7s` median) came from two areas:

1. **Redundant Multi-Pass Excel Parsing & Sequential Workbook I/O (`25.53s` Stage 1 + `22.24s` UI Pre-Flight Validation)**
2. **Repeated Analytics Execution & Synchronous In-Memory XML Concatenation in Reporting (`28.48s` Stage 5 median, `39.67s` cold)**

---

## 2. Detailed Bottleneck Analysis

### Bottleneck A: Multiple Re-Opens & Redundant `pd.read_excel` Calls (`core/consolidation.py`)
- `validate_single_consolidation_workbook()` opened each workbook **3–5 times**:
  1. `_get_sheet_names_from_bytes()` opened the workbook solely to read sheet names.
  2. `_read_raw_header_row()` opened the workbook again (for `.xlsb`, calling `to_python(skip_empty_area=False)` across all rows).
  3. `_inspect_sheet_shape_and_headers()` called `pd.read_excel(..., dtype=object)` on **every sheet** just to count columns and non-empty rows.
- `run_consolidated_pipeline()` then ran `validate_consolidation_workbooks()` **again**, followed by `consolidate_kp_workbooks()` calling `pd.read_excel()` **again** for all 10 worksheets sequentially.
- Streamlit UI reruns during file upload re-ran `validate_consolidation_workbooks()` from scratch without content-hash caching.

### Bottleneck B: Duplicate Execution of `run_consolidated_analytics()` (`core/runner.py`, `reporting/summary_builder.py`, `reporting/package_builder.py`)
- Within a single `run_consolidated_pipeline()` call, `run_consolidated_analytics()` (418 columns across 29,288 rows) executed **3 separate times**:
  1. Explicitly in `run_consolidated_pipeline()` Stage 4.
  2. Inside `build_export_summary()` immediately afterward.
  3. Inside `build_reporting_package()` → `build_export_summary()` during Stage 5.

### Bottleneck C: Python `.apply()` Row Loops (`analytics/consolidated.py`)
- Demographic key uppercasing, `clean_sr()`, `clean_county()`, `age_group` binning, and `standardize_consolidated_viral_load()` used row-by-row Python `.apply()` lambdas instead of vectorized Pandas/NumPy operations or unique-value dictionary mapping.

### Bottleneck D: Large-Sheet XML Generation & Dual `inject_sheet_xml_bytes()` (`reporting/cleaned_data_exporter.py`, `reporting/package_builder.py`)
- `generate_sheet_xml_rows()` generated a **291.96 MB** XML payload across 12.2 million cells (`29,288 × 418`) using repeated `isinstance()` chains and multi-pass `xml_escape()` calls (`6.68s`).
- `export_dataframe_sheet(..., header_only=True)` unnecessarily called `df.copy()` on the full 29,288 × 418 DataFrame just to write headers.
- `inject_sheet_xml_bytes()` concatenated `orig_sheet_xml[:pos] + xml_rows_bytes + orig_sheet_xml[pos:]` in RAM and buffered the entire compressed ZIP in `io.BytesIO()` twice sequentially (`master_path` and `cleaned_data_path`), causing both `~20s` of sequential DEFLATE work and the **`1,576.68 MB` peak RSS** spike.
