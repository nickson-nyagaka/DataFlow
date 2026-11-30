# DataFlow–Power BI Implementation Roadmap & Test Strategy

**Status:** Finalised Plan — **Awaiting Product Owner Approval for Phase 1**

---

## 1. Phase Plan & Acceptance Criteria

### Phase 1 — Publication Foundation
- **Scope:** `core/powerbi/{config,locking,metadata,publisher}.py`, `SettingsConfig` extension (`config/settings.yaml` / `core/config_models.py`), `PowerBI/` directory bootstrap, unit tests.
- **Acceptance Criteria:**
  1. Independent `KVP` and `AGYW` OS file locks with stale-lock recovery.
  2. Staged writes in `Staging/<DATASET>/<publication_id>/` — no `Latest/` overwrite before validation.
  3. Independent `KVP_manifest.json` / `AGYW_manifest.json` with SHA-256 file checksums.
  4. Append-only journal supporting startup crash recovery and automatic rollback on simulated failure or `PermissionError` file lock.
  5. Existing `pytest` suite and `ruff` checks remain green.

### Phase 2 — KVP Publication
- **Scope:** `core/powerbi/validator.py` (KVP rules), KVP publisher wiring (`CONSOLIDATED` + `SEM` only), **Publish to Power BI** section in `ui/exports.py`.
- **Acceptance Criteria:** Single-typology and Q1/Q2 runs rejected; `KVP_Register.csv` and `KVP_Summary.xlsx` reuse existing outputs/schemas; `Historical/KVP/<publication_id>/` archived.

### Phase 3 — AGYW Publication
- **Scope:** AGYW validator (`cleaned_int_tracker` + `Summary_AGYW.xlsx`), AGYW publisher wiring, **Publish to Power BI** section in `AYP/ui/exports.py`.
- **Acceptance Criteria:** Existing AGYW semester processing unchanged; KVP and AGYW publish concurrently without interference.

### Phase 4 — Targets Management
- **Scope:** `core/powerbi/targets.py` for independent `KVP_Targets.xlsx` (`kvp_tag`) and `AGYW_Targets.xlsx` (`AGYW TAG`) + **Power BI Targets** UI under `ui/configuration.py` & `AYP/ui/configuration.py`.
- **Acceptance Criteria:** Approved template downloads work; invalid uploads rejected preserving active targets; valid uploads replace active workbook immediately with no historical backups.

### Phase 5 — OneDrive Synchronisation
- **Scope:** `core/powerbi/onedrive.py` + **Power BI Integration** UI under Configuration pages.
- **Acceptance Criteria:** Auto-detects `C:\Users\admin\OneDrive` with manual override; offline local publish succeeds; `Pending`/`Synced`/`Failed`/`Unknown` tracked via Windows Shell Property Store + retry policy.

### Phase 6 — Publication History & Recovery
- **Scope:** `core/powerbi/history.py` + History & Restoration UI.
- **Acceptance Criteria:** Configurable retention; corrupted history excluded; confirmed restoration archives `Latest/` and rolls back on failure; missing/corrupted `Latest/` triggers complete-version recovery.

### Phase 7 — Final Integration & Acceptance
- **Scope:** Full regression suite (`tests/` + `AYP/tests/`), Power BI Desktop refresh verification against `KPI DASHBOARD.pbix` (including M-query & DAX verification), file-lock/crash simulations, operational guide (`POWERBI_OPERATIONAL_GUIDE.md`, `POWERBI_TEST_STRATEGY.md`).

---

## 2. Test Strategy Summary
- **Unit Tests:** Schema validators, SHA-256 manifests, independent KVP/AGYW locks, stale-lock recovery, journal state transitions, rollback, targets validation, mocked OneDrive Shell Property Store states.
- **Integration Tests:** Concurrent KVP + AGYW publication, duplicate-click blocking, simulated `PermissionError` file lock, simulated mid-replacement crash + startup recovery, corrupted `Latest/` & corrupted historical version recovery, offline OneDrive.
- **Regression:** Full `pytest` suite + `ruff check` (with `requirements-dev.txt` installed in `.venv`).
