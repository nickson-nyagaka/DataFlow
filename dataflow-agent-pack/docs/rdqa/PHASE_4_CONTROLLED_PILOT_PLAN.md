# DataFlow RDQA — Phase 4B Controlled Pilot Plan

## 4.1 Objectives

Validate that M&E officers can operate RDQA and trust its outputs: correct
eligibility, correct sample sizes, understandable allocation, practical
manual selection, accurate quarterly indicators, and usable Excel exports —
inside the real deployment environment.

## 4.2 Pilot coverage

| Wave | Population(s) | Module | Purpose |
|---|---|---|---|
| **Pilot 1 (recommended first)** | FSW + MSM + **PWID** | KP | Standard sampling (FSW/MSM) + special regional sampling (PWID) |
| Pilot 2 | TG + FFX + Truckers | KP/VP | Population + module breadth |
| Deferred | AGYW | — | **Blocked** pending master-sample decision (D-01) |
| Excluded | TCS, HRG, Commodities | — | Outside approved scope |

Rationale: one wave proves the common path (FSW/MSM) plus the only
population with divergent sampling rules (PWID). Expand only after Pilot 1
shows stability.

## 4.3 Pilot dataset register

To be completed per dataset by the data custodian **before** upload.
Template (do not fabricate):

| Field | Entry |
|---|---|
| Dataset ID | e.g. RDQA-P1-FSW-2026Q3 |
| Population | FSW / MSM / PWID / TG / FFX / Truckers |
| Region(s) | |
| Reporting quarter | Q1 (Jul–Sep) or Q2 (Oct–Dec) |
| Source system / custodian | |
| File format / worksheet | .xlsx / .csv + sheet name |
| Total records | |
| Eligible records | (system-reported at upload) |
| Excluded records | (duplicate UIC groups, invalid flags) |
| Duplicate UIC groups | (system-reported) |
| Peer Educators | count |
| Data-quality observations | |
| Authorization status | owner sign-off ref |

**Rules:** authorized programme data only; de-identified preferred for early
waves; no identifiable client records in Git/docs/screenshots; synthetic
fixtures only for developer-side tests and clearly labelled as such.

## 4.4 Pilot execution sequence (per wave)

1. Custodian supplies dataset + completes 4.3 register.
2. M&E officer runs UAT-01…UAT-08 (`PHASE_3_UAT_TEST_PLAN.md`) on it,
   recording results in `PHASE_4_UAT_FEEDBACK_FORM.md`.
3. Developer reconciles outputs → `PHASE_4_PILOT_RECONCILIATION_REPORT.md`.
4. Defects → `PHASE_4_DEFECT_REGISTER.md`; fixes only if demonstrated and
   pilot-blocking.
5. Wave review → proceed / remediate / stop.

## 4.5 Exit criteria per wave

- All UAT-01…UAT-08 executed by a programme user (not developer).
- Zero unresolved Critical/High defects.
- Reconciliation differences explained and dispositioned.
- Decision register updated with any new programme answers.
