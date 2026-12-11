# Phase 6 — Programme Reconciliation Report

**Status: no authorized pilot datasets → no programme reconciliation
possible. Developer-side reconciliation exists (Phase 5) and is technical
evidence only.**

## Three evidence types — status

| Type | Status | Evidence |
|---|---|---|
| 1. Technical calculation reconciliation | ✅ DONE (dev) | Phase 5: 26 independent checks, 0 mismatches (TG, PWID); sampling/allocation/export reconciled on real register |
| 2. Independent source-data reconciliation | ⏳ PENDING | Needs authorized dataset + custodian source records |
| 3. Programme methodology acceptance | ❌ NOT STARTED | Needs D-01…D-14 answers + programme reviewer |

## Per-dataset reconciliation table (awaiting datasets)

| Dataset ID | Pop | Period | Source N | Eligible N | Excluded | Dup-UIC | Expected n | Actual n | PE alloc | Ind rep/ver | Rates | GT | Workbook | Reviewer | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| _pending_ | | | | | | | | | | | | | | | BLOCKED_PENDING_AUTHORIZED_DATASET |

## Rules carried forward

- Independent method required (not just re-running the adapter).
- Never alter source data or expected values to force agreement.
- Distinguish sampling-expected differences from defects.
- Programme acceptance is a separate signature, not implied by math.
