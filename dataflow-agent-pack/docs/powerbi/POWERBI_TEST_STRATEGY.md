# DataFlow–Power BI Test Strategy

## 1. Test Suites

| Suite | File | Scope |
|---|---|---|
| Phase 1 Foundation | `tests/unit/test_powerbi_foundation.py` | Config resolution, independent KVP/AGYW locks, stale-lock recovery, manifests, SHA-256 verification, pre-commit abort, `PermissionError` rollback, mid-replace crash recovery. |
| Phase 2 KVP | `tests/unit/test_powerbi_kvp.py` | Single-typology & Q1/Q2 rejection, `CONSOLIDATED` + `SEM` readiness, `KVP_Register.csv` & `CONSOLIDATED_Summary` validation, cross-file cohort reconciliation. |
| Phase 3 AGYW | `tests/unit/test_powerbi_agyw.py` | Non-SEM rejection, `AGYW_Register.csv` & `Summary_AGYW.xlsx` (`Sheet1`) validation, concurrent KVP + AGYW publication. |
| Phase 4 Targets | `tests/unit/test_powerbi_targets.py` | Reference `TARGETS KVP.xlsx` & `TARGETS AGYW.xlsx` validation, template generation, immediate replacement with zero historical backups, active-file preservation on invalid upload. |
| Phase 5 OneDrive | `tests/unit/test_powerbi_onedrive.py` | Manual override resolution, `synced`/`pending`/`failed`/`unknown` state machine (never inferring sync from file existence), offline local-first publish & sync recheck. |
| Phase 6 History | `tests/unit/test_powerbi_history.py` | Corrupted historical exclusion, manual restoration + lock rollback, missing/corrupted `Latest` recovery skipping corrupted history, retention pruning. |
| Phase 7 E2E | `tests/integration/test_powerbi_e2e.py` | Layer separation AST check (no `streamlit` in `core/powerbi/`), full lifecycle across publish, targets, crash recovery, and missing-Latest recovery. |

## 2. Execution Command

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_powerbi_*.py tests/integration/test_powerbi_e2e.py -v
```
