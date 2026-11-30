# DataFlow–Power BI Integration Architecture

**Status:** Finalised Architecture (Awaiting Phase 1 Implementation Authorisation)  
**Target Environment:** Windows 10/11, Python 3.14.7 (`.venv`), Streamlit `1.67.0`, Power BI Desktop + Personal OneDrive.

---

## 1. Architectural Principles

1. **Local-First & Offline-Capable:** DataFlow remains a locally operated application (`127.0.0.1`). No web APIs, databases, or cloud auth flows are introduced.
2. **Strict Layer Separation (`AGENTS.md`):** All Power BI publication, validation, locking, history, targets, and OneDrive logic resides in a pure-Python package `core/powerbi/` with **zero Streamlit imports**. `ui/` and `AYP/ui/` remain thin presentation wrappers.
3. **Preserve Existing DataFlow Logic:** Existing KP consolidation (`core/consolidation.py`, `analytics/consolidated.py`), AGYW processing (`AYP/core/runner.py`), DQA gates, and Excel/ZIP exports remain untouched.
4. **Independent Dataset Lifecycles:** KVP and AGYW publish, lock, manifest, archive, and restore independently (`KVP` and `AGYW` may publish concurrently; two publications of the same dataset cannot overlap).

---

## 2. Package & Directory Layout

### 2.1 Backend Service Layer (`core/powerbi/`)

```text
core/powerbi/
├── __init__.py
├── config.py        # Pydantic PowerBIConfig (paths, retention, OneDrive override, sync timeouts)
├── locking.py       # Dataset-specific OS file locks + stale-lock detection & recovery
├── metadata.py      # Independent KVP_manifest.json / AGYW_manifest.json + append-only journal
├── validator.py     # Register CSV, Summary Excel, and cross-file session/schema validation
├── publisher.py     # Staged publication, journaled replacement, verification, and rollback
├── history.py       # Historical listing, checksum/completeness audit, restoration & Latest recovery
├── targets.py       # Independent KVP_Targets.xlsx & AGYW_Targets.xlsx template & upload validation
└── onedrive.py      # OneDrive sync root detection, local-first mirror, Shell/cldapi status monitor
```

### 2.2 Output Directory Structure (`<export_dir>/PowerBI/`, default `runtime/exports/PowerBI/`)

```text
PowerBI/
├── Latest/
│   ├── KVP_Register.csv
│   ├── KVP_Summary.xlsx
│   ├── KVP_manifest.json
│   ├── AGYW_Register.csv
│   ├── AGYW_Summary.xlsx
│   └── AGYW_manifest.json
├── Historical/
│   ├── KVP/
│   │   └── <publication_id>/
│   │       ├── KVP_Register.csv
│   │       ├── KVP_Summary.xlsx
│   │       └── KVP_manifest.json
│   └── AGYW/
│       └── <publication_id>/
│           ├── AGYW_Register.csv
│           ├── AGYW_Summary.xlsx
│           └── AGYW_manifest.json
├── Targets/
│   ├── KVP_Targets.xlsx
│   ├── AGYW_Targets.xlsx
│   └── Templates/
│       ├── KVP_Targets_Template.xlsx
│       └── AGYW_Targets_Template.xlsx
├── Staging/
│   ├── KVP/<publication_id>/
│   └── AGYW/<publication_id>/
└── Journal/
    ├── KVP_journal.jsonl
    ├── AGYW_journal.jsonl
    └── locks/
        ├── KVP.lock
        └── AGYW.lock
```

---

## 3. Verified Facts vs. Implementation Decisions vs. Outstanding Verification

- **Verified Facts:**
  - `run_launcher.bat` executes `.venv\Scripts\python.exe` (Python `3.14.7`); `requirements-dev.txt` packages `hypothesis` and `ruff` are not yet installed in `.venv`.
  - `KPI DASHBOARD.pbix` uses PBIR (`KVP` and `AGYW` pages) with 8 model tables (`KVP`, `KVP SUMMARY`, `KVP TARGETS`, `AGYW`, `AGYW SUMMARY`, `AGYW TARGETS`, `Reporting_Period`, `STI_Month_Map`).
  - `reference/` contains two separate targets workbooks: `TARGETS KVP.xlsx` (`kvp_tag`) and `TARGETS AGYW.xlsx` (`AGYW TAG` + `Sheet1`).
- **Implementation Decisions:**
  - Independent manifests (`KVP_manifest.json`, `AGYW_manifest.json`) replace a shared `publication_metadata.json` to eliminate concurrent write races.
  - Independent targets workbooks (`KVP_Targets.xlsx`, `AGYW_Targets.xlsx`) preserve existing PBIX table expectations without schema redesign.
- **Outstanding Verification Items:**
  - Exact Power Query M source paths, DAX measures, and relationships inside `KPI DASHBOARD.pbix` (`DataModel` is Xpress9-compressed; requires Power BI Desktop or `pbixray` inspection before Phase 7 acceptance).
  - Product Owner confirmation on `Sheet1` (`WKR / SIAYA / MIK / AGYW`) in `TARGETS AGYW.xlsx`.
