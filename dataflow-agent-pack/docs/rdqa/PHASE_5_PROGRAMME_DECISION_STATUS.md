# RDQA Phase 5 — Programme Decision Status

Source of truth remains `PHASE_3_PROGRAMME_DECISION_REGISTER.md` (updated,
history preserved). This file is the Phase 5 status snapshot — not a
competing register.

## Priority decisions

| ID | Decision | Phase 5 evidence | Status | Release impact |
|---|---|---|---|---|
| D-04 | "Nairobi" vs LER region mapping | Register has only LER/NRR/WKR/COR/NER; PWID split = COR 11,807 / LER 6,946 / OTHER 678 | **BLOCKED_PENDING_PROGRAMME_DECISION** | PWID pilot results provisional; do not rely on regional verification split |
| D-01 | AGYW master-sample sizing | AGYW confirmed blocked (n=0) in live run | Pending | AGYW stays excluded — acceptable |
| D-03 | PrEP 3rd/5th-month note | Not operationalized | Pending | Possible over-verification |
| D-05 | HTS dual template rows | Export shows consolidated row | Pending | Template conformance question |
| D-06 | "verify ≥15 from MOH362" | Not separately enforced | Pending | Possible under-verification |
| — | Deployment/access model | No authZ confirmed; localhost-only dev env | **PENDING organizational decision** | Shared/network deployment = blocker |
| D-02, D-07…D-14 | (per Phase 3 register) | No new evidence | Pending | Per register |

## Evidence requested from programme (consolidated ask)

1. Written confirmation: does template "Nairobi" = region code **LER**?
   (Or provide official region-code list.)
2. AGYW: approve master-sample rule or confirm continued exclusion.
3. PrEP: does "3rd and 5th Month" restrict quarterly verification?
4. HTS: must export reproduce both template rows, or is consolidated row OK?
5. MOH362: meaning of "verify ≥15" — min sample, source-doc check, or
   separate indicator?
6. Deployment: single authorized workstation vs shared — name custodian(s).

## Rules

- No decision marked approved without documentary evidence.
- No code/rule change until approval.
- D-04 does not block FSW/MSM/TG/FFX/Truckers UAT — only PWID regional
  interpretation.
