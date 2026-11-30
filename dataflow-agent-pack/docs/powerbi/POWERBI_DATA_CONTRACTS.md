# DataFlow–Power BI Data Contracts

**Status:** Drafted from Stage Zero Inspection (PBIX M-queries & DAX pending final verification)

---

## 1. Publication Eligibility Scope

| Dataset | Eligible Source | Period | Register Output | Summary Output |
|---|---|---|---|---|
| **KVP** | `CONSOLIDATED` only (FSW+MSM+PWID+TG+VP) | `SEM` only | `Latest/KVP_Register.csv` | `Latest/KVP_Summary.xlsx` |
| **AGYW** | AYP/AGYW pipeline (`AYPPipelineResult`) | `SEM` only | `Latest/AGYW_Register.csv` | `Latest/AGYW_Summary.xlsx` |

Individual KP typologies (FSW, MSM, PWID, TG, VP), Q1/Q2 KVP runs, and age/sex disaggregation workbooks are **not eligible** for Power BI publication.

---

## 2. Register CSV Contracts

- **Encoding & Format:** UTF-8 (with BOM `utf-8-sig` or standard UTF-8 verified against Power Query), comma-delimited, header row on line 1, non-empty.
- **KVP (`KVP_Register.csv`):** Reuses `PipelineResult.cleaned_register` from `run_consolidated_pipeline()`.
  - **PBIX Visual-Verified Required Columns:** `age_sex_group`, `county`, `key_vulnerable_population_type`, `peer_educator_code`, `region`.
- **AGYW (`AGYW_Register.csv`):** Reuses `AYPPipelineResult.cleaned_int_tracker` from `run_ayp_pipeline()`.
  - **PBIX Visual-Verified Required Columns:** `county`, `name_of_peer_ayp`, `pe_name`, `region`, `sr_name`.
- **Identifier Masking Note:** Because `KPI DASHBOARD.pbix` visuals directly reference `peer_educator_code`, `pe_name`, and `name_of_peer_ayp`, publications must record `mask_identifiers` in the manifest and warn/block if masking alters required join/display keys (final policy subject to PBIX M-query verification).

---

## 3. Summary Excel Contracts

- **KVP (`KVP_Summary.xlsx`):**
  - Reuses the exact `CONSOLIDATED_Summary` worksheet structure from `reporting/excel_exporter.py` (`semester_consolidated` in `config/reporting/excel_templates.yaml`).
  - **PBIX Visual-Verified Columns:** `county`, `sr_name`, `region`, `key_vulnerable_population_type`, `TotalCohort`, `Total_KPLHIV`, `Suppressed`, plus all existing Q1/Q2/SEM indicator columns.
- **AGYW (`AGYW_Summary.xlsx`):**
  - Reuses the exact `Summary_AGYW` flat summary workbook (`Sheet1`, Row 1 group headers `DEMOGRAPHICS` / `INT_TRACKER SUMMARY` / `PLHIV SUMMARY`, Row 2 column headers `County`, `SR Name`, `Region`, `TotalCohort`, `TotalPE`, age brackets, indicators, PLHIV columns).
  - **PBIX Visual-Verified Columns:** `sr_name` (mapped from `SR Name` in Power Query), `TotalCohort`, `TotalPE`, `Total_PLHIV`, `Suppressed`, `Contacted`, `Visited`, `STI_Screened`, `TB_Screened`, `Received_condom`.

---

## 4. Targets Workbook Contracts (Verified from `reference/`)

Both `KVP_Targets.xlsx` and `AGYW_Targets.xlsx` share the exact 7-column schema:

| Column | Expected Type | Nullable | Notes |
|---|---|---|---|
| `region` | `str` | No | Uppercase region code (e.g., `LER`, `NRR`, `WKR`, `COR`, `NER`) |
| `county` | `str` | No | Uppercase county name |
| `sr_name` | `str` | No | Sub-Recipient name |
| `key_vulnerable_population_type_` | `str` | No | Note trailing underscore; e.g., `FSW`/`MSM`/`PWID`/`TG`/`VP` (KVP) or `AGYW` (AGYW) |
| `DP_Target` | `int` (>= 0) | No | Defined Package target |
| `HTS_Target` | `int` (>= 0) | No | HIV Testing Services target |
| `PrEP_Target` | `int` (>= 0) | No | PrEP target |

- **KVP Workbook (`KVP_Targets.xlsx`):** Required worksheet `kvp_tag`.
- **AGYW Workbook (`AGYW_Targets.xlsx`):** Required worksheet `AGYW TAG`.
  - **Outstanding Finding (`TARGETS AGYW.xlsx` → `Sheet1`):** `Sheet1` contains 1 headerless row `('WKR', 'SIAYA', 'MIK', 'AGYW', 8823, 8382, 1765)`. This is a distinct county (`SIAYA`), not a duplicate of `BUSIA` in `AGYW TAG`. It is preserved in `reference/` and awaits Product Owner confirmation on whether `SIAYA` should be included in `AGYW TAG` in the approved template.

---

## 5. Independent Publication Manifest Contract (`<DATASET>_manifest.json`)

Each dataset writes its own manifest (`KVP_manifest.json` or `AGYW_manifest.json`):

```json
{
  "schema_version": "1.0",
  "dataset": "KVP",
  "population": "Consolidated KVP",
  "reporting_period": "SEM",
  "reporting_year": 2026,
  "publication_id": "uuid4",
  "publication_timestamp": "ISO-8601 UTC",
  "source_processing_session_id": "input_file_hash / session_id",
  "validation_status": "passed",
  "application_version": "DATAFLOW v1.0.5",
  "register_row_count": 0,
  "summary_dimensions": {"rows": 0, "columns": 0},
  "indicator_count": 0,
  "files": {
    "register": {"filename": "KVP_Register.csv", "sha256": "...", "size_bytes": 0},
    "summary": {"filename": "KVP_Summary.xlsx", "sha256": "...", "size_bytes": 0}
  },
  "onedrive_sync": {
    "status": "pending",
    "last_checked": "ISO-8601 UTC",
    "diagnostic": ""
  }
}
```
