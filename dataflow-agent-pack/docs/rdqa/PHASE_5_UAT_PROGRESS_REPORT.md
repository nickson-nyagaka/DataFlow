# RDQA Phase 5 — UAT Progress Report

Derived from `PHASE_5_UAT_EXECUTION_REGISTER.md`. Denominator = 8 scenarios.

## Counts

| Status | Count | Scenarios |
|---|---|---|
| PASSED (developer/automated evidence) | 8 / 8 | UAT-01…UAT-08 (dev-side) |
| FAILED | 0 | — |
| PENDING_USER_EXECUTION (programme UAT) | 8 / 8 | all scenarios need a real M&E officer |
| BLOCKED_PENDING_PROGRAMME_DECISION | partial | PWID regional approval within UAT-02/05 (D-04); deployment model within UAT-08 |
| BLOCKED_PENDING_AUTHORIZED_DATASET | — | pilot datasets not yet supplied by custodian |
| NOT_EXECUTABLE_IN_CURRENT_ENVIRONMENT | 0 | — |

## Defects

| Severity | Open | Closed | Notes |
|---|---|---|---|
| Critical | 0 | 0 | |
| High | 0 | 0 | |
| Medium | 0 | 0 | |
| Low | 0 | 1 | DF-05-01: `rdqa_verify.py` export-check off-by-one + type guard — fixed, arithmetic re-verified |
| Enhancement | 0 | — | |
| Programme decision | 6 open | 0 | D-01, D-03, D-04, D-05, D-06 + deployment/auth decision |

## Programme decisions

- Open: D-01…D-14 (all pending; D-04 sharpened with region-code evidence).
- Completed: 0.

## Honest interpretation

- **8/8 scenarios have developer-side passing evidence** — the system works
  technically on the real register.
- **0/8 scenarios have programme-user UAT** — no M&E officer has executed
  anything. These are different things; the second number is what gates
  Outcome B.
- Pass-rate framing: if measured on developer evidence alone it is 100%;
  measured on programme acceptance it is **0%**. Both are disclosed.
