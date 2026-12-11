# RDQA Phase 5 — UAT Execution Register

Execution types: `AUTOMATED_REGRESSION`, `DEVELOPER_MANUAL`,
`INDEPENDENT_DATA_RECONCILIATION`, `OPERATIONAL_RECOVERY_TEST`,
`PROGRAMME_USER_UAT` (none yet — no M&E officer has participated).

Dataset used for all developer-side executions: `KVP_Register.csv`
(186,480 rows) — **developer evidence only, not a custodian-authorized
pilot dataset.** Tester: developer (role: `DEVELOPER`).

| UAT ID | Scenario | Pop | Dataset | Type | Tester | Date | Expected | Actual | Status | Defect |
|---|---|---|---|---|---|---|---|---|---|---|
| UAT-01 | Upload & validation | all | KVP_Register.csv | INDEPENDENT_DATA_RECONCILIATION | DEVELOPER | 2025-12-11 | counts/profile correct | 186,480 rows; 2 missing UIC excluded; 0 unresolved dup groups; population column `key_vulnerable_population_type` resolved | **PASSED (dev)** | — |
| UAT-02 | Sample-size calc | all 6 | KVP_Register.csv | INDEPENDENT_DATA_RECONCILIATION | DEVELOPER | 2025-12-11 | n=min(N,max(⌈10%N⌉,384)); census <384; PWID regional | FSW 88,865→8,887; MSM 36,640→3,664; PWID 19,431→2,554 (COR 11,807→1,181 pct_min; LER 6,946→695 pct_min; OTHER 678→678 census); TG 3,124→384 (10%=312<384→floor); FFX 21,215→2,122; TRUCKERS 17,203→1,721; AGYW blocked n=0 | **PASSED (dev)** — PWID regional approval still pending D-04 | D-04 (programme) |
| UAT-03 | Educator allocation & generation | all 6 | KVP_Register.csv | INDEPENDENT_DATA_RECONCILIATION | DEVELOPER | 2025-12-11 | proportional, capacity-ok, sums to n, reproducible | alloc_sum_ok + alloc_cap_ok all pops; unique IDs; same-seed reproducible=True all pops; TG different-seed diverges=True; educators represented 87–1,079 | **PASSED (dev)** | — |
| UAT-04 | Manual selection & draft recovery | — | — | AUTOMATED_REGRESSION | DEVELOPER | prior phases | draft survives restart, IDs validated, unconfirmed | 7 persistence tests + UI tests pass; draft recovery verified Phase 3D | **PASSED (automated)**; interactive usability = PENDING_USER_EXECUTION | — |
| UAT-05 | Quarterly indicators | TG, PWID | KVP_Register.csv | INDEPENDENT_DATA_RECONCILIATION | DEVELOPER | 2025-12-11 | rep/ver per approved scope; rate=ver/rep; GT aggregated | TG: 1,056 rows, 12 independent checks, 0 mismatches; PWID: 5,908 rows, 14 checks, 0 mismatches; verified≤reported per educator row (0 violations); Q1+Q2 both computed | **PASSED (dev, TG+PWID)**; other populations' programme reconciliation PENDING | — |
| UAT-06 | Excel export | TG | KVP_Register.csv | DEVELOPER_MANUAL | DEVELOPER | 2025-12-11 | 4 sheets, rows reconcile, rates correct, opens in Excel | Sheets: Sampled Records (384 rows = sample), Sampling Summary, Quarterly Indicator Results (1,056 rows = computed), Audit Metadata; 12 GRAND TOTAL rows; all rates recalc-ok; reopen_ok; sample_rows_match=True | **PASSED (dev)**; programme-user usability PENDING | — |
| UAT-07 | Recovery & integrity | — | — | OPERATIONAL_RECOVERY_TEST | DEVELOPER | Phase 3F + Phase 5 | restore→re-export identical; tamper detected | Restore drill: byte-identical workbook signature; tamper detection verified; snapshot/draft integrity tests pass | **PASSED (existing evidence + regression)** | — |
| UAT-08 | Privacy & access controls | — | — | SECURITY_VALIDATION | DEVELOPER | Phase 5 | localhost-only, no authZ, documented restrictions | Streamlit localhost binding confirmed; no identity model (documented); runtime dirs local; exports contain client rows → custodian-controlled; audit log present | **PASSED for declared single-operator scope**; shared deployment = BLOCKED | — |

## Scenario-level status summary

| Scenario | Dev/automated status | Programme-user status |
|---|---|---|
| UAT-01 | PASSED | PENDING_USER_EXECUTION |
| UAT-02 | PASSED (PWID regional conditional on D-04) | PENDING_USER_EXECUTION |
| UAT-03 | PASSED | PENDING_USER_EXECUTION |
| UAT-04 | PASSED (automated) | PENDING_USER_EXECUTION (usability) |
| UAT-05 | PASSED (TG, PWID dev-side) | PENDING_USER_EXECUTION + programme reconciliation |
| UAT-06 | PASSED | PENDING_USER_EXECUTION |
| UAT-07 | PASSED | PENDING_USER_EXECUTION (optional re-run) |
| UAT-08 | PASSED (single-operator scope) | Deployment decision PENDING |
