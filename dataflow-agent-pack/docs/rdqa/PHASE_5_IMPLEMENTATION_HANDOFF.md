# RDQA Phase 5 — Implementation Handoff

## What this phase actually did

Executed every UAT scenario that can legitimately run without programme
users or authorized datasets — against the real 186,480-row register — and
produced the auditable record. **One code fix:** a bug in the Phase 1
verification script (`rdqa_verify.py`), not the application.

## Executed evidence (all developer-side, real data)

- **UAT-01:** 186,480 rows; 2 missing-UIC exclusions; 0 dup groups; columns resolved.
- **UAT-02:** all 6 populations — required=actual n; PWID split COR/LER/OTHER;
  AGYW blocked. PWID regional approval still pending D-04.
- **UAT-03:** allocation sums + capacity OK everywhere; reproducible same-seed;
  different-seed diverges.
- **UAT-05:** TG + PWID indicators — 26 independent checks, **0 mismatches**;
  rates and GRAND TOTALs reconcile.
- **UAT-06:** TG workbook — 4 sheets, 384 sample rows, 1,056 indicator rows,
  rates recalc, reopens clean.
- **UAT-07:** restore drill (Phase 3F) + regression — byte-identical re-export.
- **UAT-08:** localhost-only env; no authZ documented; single-operator scope.

## New defect

- **DF-05-01 (Low, CLOSED):** verification script off-by-one/type-guard —
  fixed; not an application defect.

## What remains — all people/process, not code

| # | Action | Owner role | Evidence needed |
|---|---|---|---|
| 1 | Authorize pilot dataset(s) | Data custodian | §4.3 register completed |
| 2 | Execute UAT-01…08 as programme user | M&E officer | Completed feedback forms |
| 3 | Answer D-04 (Nairobi↔LER) | Programme authority | Written confirmation |
| 4 | Answer D-01/03/05/06 (+ others) | Programme authority | Decision register updates |
| 5 | Declare deployment + custodian | Programme management | Signed deployment decision |
| 6 | Programme sign-off | Authorized signatory | Recorded approval |

## Release status

**Outcome A — controlled pilot (conditional). Outcome B not recommended:**
0/8 programme-user UAT, decisions pending, no authorized dataset, no sign-off.
Technical readiness is strong; acceptance evidence is absent by design —
it requires real people.
