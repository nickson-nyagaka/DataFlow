# Phase 7 — Programme Decision Closure Register

Authoritative history: `PHASE_3_PROGRAMME_DECISION_REGISTER.md`.
Tracker continuity: `phase-6/PHASE_6_PROGRAMME_DECISION_TRACKER.md`.
This register tracks closure actions only — no forking.

## D-04 — Nairobi vs LER (highest priority)

| Field | Value |
|---|---|
| Question | Does template "Nairobi and COR" = register LER + COR? |
| Evidence held | Register regions {LER, NRR, WKR, COR, NER}; no "Nairobi"; PWID split COR 11,807 / LER 6,946 / OTHER 678 |
| Decision-maker | NOT_YET_ASSIGNED (GB-03) |
| Clarification request | **REQUEST_PREPARED** — final one-pager in communication pack (Comm 2); not yet sent |
| Response | — |
| Status | CLARIFICATION_REQUESTED (prepared) |
| If approved as LER=Nairobi | No recalculation needed; PWID Gate 2 unblocks |
| If rejected/different | Recalculate PWID sizing + census pool; re-run regional UAT |
| Affected | PWID only — FSW/MSM/TG/FFX/Truckers unaffected |

## Priority decisions — closure actions

| ID | Question (short) | Status | Action | Blocks |
|---|---|---|---|---|
| D-01 | AGYW master-sample sizing | PENDING | Include in Comm 2; AGYW stays blocked meanwhile | AGYW only |
| D-03 | PrEP 3rd/5th-month restriction? | PENDING | Include in Comm 2 | PrEP interpretation |
| D-05 | HTS dual rows vs consolidated? | PENDING | Include in Comm 2 | Template conformance |
| D-06 | "verify ≥15 from MOH362" meaning? | PENDING | Include in Comm 2 | HTS facility scope |

## Remaining D-02, D-07…D-14

All PENDING; none currently demonstrated to block Wave 1 FSW/MSM. Review
when decision-maker is named; escalate only if Wave-1 reconciliation
surfaces a related discrepancy.

## Per-population blocking summary

| Population | Decisions that block acceptance |
|---|---|
| FSW, MSM | None identified — clear to proceed once dataset+tester ready |
| PWID | D-04 (regional gate only); D-03 if PrEP in scope |
| TG, FFX, Truckers | Wave 2 — reassess at Wave 1 gate |
| AGYW | D-01 |
