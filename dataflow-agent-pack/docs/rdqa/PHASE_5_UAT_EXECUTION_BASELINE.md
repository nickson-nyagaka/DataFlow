# RDQA Phase 5 — UAT Execution Baseline

**Recorded:** 2025-12-11 (session date)
**Baseline commit:** `a6c0e8d` (Phase 4) — verified present in history.
**Working tree at baseline:** clean.
**Python:** 3.14.7 (`.venv`)
**Release classification carried forward:** Outcome A — conditional controlled pilot.

## Environment

| Item | Value |
|---|---|
| App | `D:\DataFlow\dataflow-agent-pack`, Streamlit (`app.py`) |
| Startup | `.venv\Scripts\streamlit run app.py` (localhost) |
| RDQA page | in-app RDQA section (`ui/rdqa_sampling.py`) |
| Persistence | `runtime/rdqa/<file_hash>/` (snapshots, drafts, indicator rows) |
| Audit log | `runtime/audit/` (hardened logger, rotated) |
| Temp uploads | `runtime/temporary/` (sanitized names via `safe_upload_name`) |
| Backups | per `RDQA_ADMINISTRATOR_GUIDE.md` |
| Test dataset | `runtime/exports/PowerBI/Latest/KVP_Register.csv` — 186,480 rows × 418 cols (project's analyzed register; treated as developer-side evidence, **not** a programme-authorized pilot dataset) |

## Automated test baseline

- RDQA + property suite: **99 passed, 0 failed** (re-verified Phase 5).
- Known unrelated baseline failures (unchanged): 2 ingestion alias, 5
  powerbi_kvp, 1 phase1_compliance.

## Execution types used this phase

- `AUTOMATED_REGRESSION` — pytest suite.
- `INDEPENDENT_DATA_RECONCILIATION` / `DEVELOPER_MANUAL` — headless
  `runtime/rdqa_verify.py` against the real register.
- `OPERATIONAL_RECOVERY_TEST` — Phase 3F restore drill (existing evidence).
- `PROGRAMME_USER_UAT` — **none executed; no M&E officer has participated.**

## Known limitations carried in

- No per-user identity/authZ → single-operator deployment only.
- D-04 (Nairobi↔LER) unresolved → PWID regional results not programme-approved.
- AGYW blocked; TCS/HRG/Commodities excluded.
- Dataset used is the project register, not a custodian-authorized pilot set.
