# Phase 7 — Release Gate & Risk Tracker

Continuity with `phase-6/PHASE_6_RISK_AND_BLOCKER_REGISTER.md` and
`phase-6/PHASE_6_RELEASE_GATE_ASSESSMENT.md`. Statuses change only on new
evidence.

## Gates

| Gate | Requirement | Status | Evidence / blocker |
|---|---|---|---|
| 1 — Technical | Stable app, tests, sampling, indicators, export, recovery | **PASS** | Phase 5 evidence; code unchanged since `fb20d6a` |
| 2 — Dataset authorization | Authorized pilot dataset + custodian | **BLOCKED** | GB-01/GB-06 — no custodian, no submission |
| 3 — Programme methodology | Applicable decisions resolved | **PENDING** | D-04 CLARIFICATION_REQUESTED (prepared, unsent); D-01/03/05/06 pending; FSW/MSM unaffected |
| 4 — Programme-user acceptance | Real M&E UAT + feedback + defects | **BLOCKED** | GB-02 + dataset — 0/8 executed |
| 5 — Deployment readiness | Declared model + custodian + restrictions | **BLOCKED** | GB-04/GB-08 — declaration unsigned |
| 6 — Programme sign-off | Authorized approver + evidence | **BLOCKED** | GB-05/GB-09 — no approver |

## Population-level gate view

| Population | Gate 2 | Gate 3 | Gate 4 | Overall |
|---|---|---|---|---|
| FSW, MSM | BLOCKED (dataset) | PASS-able (no open decisions) | BLOCKED (tester) | Awaiting people+data |
| PWID Gate 1 | BLOCKED (dataset) | PENDING | BLOCKED | Awaiting people+data |
| PWID Gate 2 | — | **BLOCKED on D-04** | — | Hard-blocked on decision |
| TG, FFX, Truckers | — | — | — | Wave 2 deferred |
| AGYW | — | BLOCKED on D-01 | — | Excluded |

## Risk register delta (Phase 6 → 7)

No new risks; all Phase 6 risks (R-01…R-10) remain open with same owners
needed. Phase 7 added the mobilization layer: every blocker now maps to a
named action (A-01…A-14) and a ready-to-send communication draft.

## Outcome

**Outcome A maintained.** No gate evidence changed; no upgrade justified.
