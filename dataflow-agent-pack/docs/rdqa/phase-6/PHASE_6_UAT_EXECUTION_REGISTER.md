# Phase 6 — UAT Execution Register (Programme-User)

**Programme-user UAT count: 0 / 8.** All rows `PENDING_USER_EXECUTION`
or blocked — no M&E officer has executed any scenario. Developer-side
results live in `PHASE_5_UAT_EXECUTION_REGISTER.md` and do NOT count here.

| UAT ID | Scenario | Population | Dataset ID | Tester | Date | Type | Expected | Actual | Feedback | Status | Defect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| UAT-01 | Dataset upload & validation | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | upload/profile correct | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-02 | Sample-size calculation | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | approved formula | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-03 | Educator allocation & generation | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | proportional, reproducible | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-04 | Manual selection & draft recovery | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | full eligibility, persistence | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-05 | Quarterly indicators | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | correct rep/ver/rates | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-06 | Excel export | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | 4 sheets, reconciles | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-07 | Recovery & integrity | FSW | _pending_ | — | — | PROGRAMME_USER_UAT | restore→identical export | — | — | BLOCKED_PENDING_DATASET | — |
| UAT-08 | Privacy & access controls | — | — | — | — | PROGRAMME_USER_UAT | declared-model controls hold | — | — | BLOCKED_PENDING_DEPLOYMENT_DECL | — |

## Wave 1 expansion rows (add when datasets/tests assigned)

MSM and PWID rows will be appended per dataset authorization. PWID splits
into Gate 1 (workflow — dataset-blocked) and Gate 2 (regional sampling —
additionally D-04-blocked).

## Protocol reminder

Testers operate the app themselves; developer demonstrates without
leading; feedback recorded in tester's own words; scenario passes only on
actual user execution evidence.
